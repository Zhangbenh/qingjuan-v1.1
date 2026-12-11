from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import BoundedSemaphore

from ...errors import ApiError
from ...security import (
    DUMMY_HASH,
    LoginLimiter,
    check_csrf,
    hash_password,
    new_token,
    verify_password,
)
from . import repository as repo
from .credentials import (
    PI_COOKIE_SECONDS,
    credential_channel,
    session_matches,
    token_value,
)


def utcnow():
    return datetime.now(UTC)


def timestamp(value):
    return value.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


@dataclass
class AuthResult:
    body: dict
    cookie: str | None = None
    max_age: int | None = None
    clear_cookie: bool = False


class AuthService:
    def __init__(self, db, settings):
        self.db = db
        self.settings = settings
        self.limiter = LoginLimiter(settings)
        self._password_checks = BoundedSemaphore(2)

    @staticmethod
    def alive(session, now):
        if not session or session["revoked_at"] is not None:
            return False
        if session.get("policy", "web") == "pi_remembered":
            # Both browser and server enforce the rolling 365-day idle limit.
            # Check before _renew so replaying an expired token cannot revive it.
            return bool(
                session["user_id"]
                and now < session["last_seen_at"] + timedelta(seconds=PI_COOKIE_SECONDS)
            )
        return bool(now < session["idle_expires_at"] and now < session["absolute_expires_at"])

    def _renew(self, conn, session, now):
        expires = (
            None
            if session.get("policy", "web") == "pi_remembered"
            else min(
                now + timedelta(seconds=self.settings.idle_seconds),
                session["absolute_expires_at"],
            )
        )
        return repo.renew_session(conn, session["id"], now, expires)

    def _locked_identity(self, conn, raw):
        peek = repo.find_session(conn, raw)
        if not session_matches(raw, peek):
            return None, None, ApiError("SESSION_REQUIRED", clear_cookie=True)
        if not peek["user_id"]:
            return None, None, ApiError("SESSION_REQUIRED")
        user = repo.find_user(conn, peek["user_id"], lock=True)
        session = repo.find_session(conn, raw, lock=True)
        now = utcnow()
        if not user or not session:
            return None, None, ApiError("SESSION_REQUIRED", clear_cookie=True)
        if user["status"] != "active":
            repo.revoke_user_sessions(conn, user["id"], "disabled", now)
            return session, user, ApiError("ACCOUNT_DISABLED", clear_cookie=True)
        if session["revoked_at"] is not None:
            return session, user, ApiError("SESSION_REVOKED", clear_cookie=True)
        if session.get("policy", "web") == "pi_remembered" and user["role"] != "student":
            repo.revoke_session(conn, session["id"], "replaced", now)
            return session, user, ApiError("SESSION_REVOKED", clear_cookie=True)
        if not self.alive(session, now):
            return session, user, ApiError("SESSION_EXPIRED", clear_cookie=True)
        return session, user, None

    @contextmanager
    def authorized(
        self,
        raw,
        csrf=None,
        *,
        check_write=False,
        teacher=False,
        student=False,
        admin=False,
        touch=True,
        management_write=False,
    ):
        pending = None
        with self.db.transaction() as conn:
            if management_write:
                # Before actor/user/session locks. The same connection owns the entire write.
                # Membership triggers also lock target users: serial management admission
                # prevents reciprocal teacher assignments from reversing those lock orders.
                conn.execute("SELECT pg_advisory_xact_lock(175034,1)")
            session, user, pending = self._locked_identity(conn, raw)
            if pending is None:
                if check_write:
                    check_csrf(session, csrf)
                if teacher and user["role"] != "teacher":
                    raise ApiError("FORBIDDEN")
                if student and user["role"] != "student":
                    raise ApiError("FORBIDDEN")
                # Read the row locked for this request, so a revoked administrator
                # loses the extra authority before the next request returns.
                if admin and not user.get("is_admin"):
                    raise ApiError("FORBIDDEN")
                if touch:
                    now = utcnow()
                    session = self._renew(conn, session, now)
                yield conn, user, session
        # Disabled-account revocation must commit before returning its public error.
        if pending:
            raise pending

    def precheck(
        self, raw, csrf=None, *, check_write=False, teacher=False, student=False, admin=False
    ):
        with self.authorized(
            raw,
            csrf,
            check_write=check_write,
            teacher=teacher,
            student=student,
            admin=admin,
            touch=False,
        ):
            pass

    @staticmethod
    def public_user(conn, user):
        current = repo.current_class(conn, user["id"]) if user["role"] == "student" else None
        return {
            "id": str(user["id"]),
            "name": user["name"],
            "loginName": user["login_name"],
            "role": user["role"],
            "isAdmin": bool(user.get("is_admin")),
            "identityNumber": user["identity_number"],
            "status": "active",
            "updatedAt": timestamp(user["updated_at"]),
            "currentClass": None
            if current is None
            else {
                "id": str(current["id"]),
                "name": current["name"],
                "schoolYear": current["school_year"],
                "gradeLevel": current["grade_level"],
            },
        }

    def authenticated_body(self, conn, user, session):
        return {
            "authenticated": True,
            "user": self.public_user(conn, user),
            "session": {
                "authenticatedAt": timestamp(session["authenticated_at"]),
                "lastSeenAt": timestamp(session["last_seen_at"]),
                "idleExpiresAt": timestamp(session["idle_expires_at"]),
                "absoluteExpiresAt": timestamp(session["absolute_expires_at"]),
            },
            "csrfToken": session["csrf_token"],
            "serverTime": timestamp(utcnow()),
        }

    def pi_authenticated_body(self, conn, user, session):
        # Kept separate: the existing web AuthState retains non-null string deadlines.
        return {
            "authenticated": True,
            "user": self.public_user(conn, user),
            "session": {
                "policy": "pi_remembered",
                "authenticatedAt": timestamp(session["authenticated_at"]),
                "lastSeenAt": timestamp(session["last_seen_at"]),
                "idleExpiresAt": None,
                "absoluteExpiresAt": None,
            },
            "csrfToken": session["csrf_token"],
            "serverTime": timestamp(utcnow()),
        }

    @staticmethod
    def anonymous_body(session):
        return {
            "authenticated": False,
            "user": None,
            "session": None,
            "csrfToken": session["csrf_token"],
            "serverTime": timestamp(utcnow()),
        }

    def me(self, raw):
        with self.db.transaction() as conn:
            peek = repo.find_session(conn, raw)
            if not session_matches(raw, peek):
                peek = None
            pi = credential_channel(raw) == "pi"
            now = utcnow()
            if peek and peek["user_id"]:
                session, user, error = self._locked_identity(conn, raw)
                if error is None:
                    now = utcnow()
                    session = self._renew(conn, session, now)
                    if pi:
                        return AuthResult(
                            self.pi_authenticated_body(conn, user, session),
                            token_value(raw),
                            PI_COOKIE_SECONDS,
                        )
                    return AuthResult(self.authenticated_body(conn, user, session))
                if session and session["revoked_at"] is None:
                    repo.revoke_session(conn, session["id"], "expired", now)
            elif peek:
                session = repo.find_session(conn, raw, lock=True)
                if self.alive(session, utcnow()):
                    return AuthResult(self.anonymous_body(session))
            raw, csrf = new_token(), new_token()
            now = utcnow()
            expires = now + timedelta(seconds=self.settings.anon_seconds)
            session = repo.insert_session(
                conn,
                raw,
                csrf,
                None,
                now,
                expires,
                expires,
                policy="pi_anonymous" if pi else "web",
            )
            return AuthResult(self.anonymous_body(session), raw, self.settings.anon_seconds)

    def login(self, raw, csrf, model, ip):
        # Validate the anonymous capability before password work or enumeration checks.
        with self.db.transaction() as conn:
            peek = repo.find_session(conn, raw)
            if not session_matches(raw, peek) or not self.alive(peek, utcnow()):
                raise ApiError("CSRF_INVALID")
            check_csrf(peek, csrf)
            if peek["user_id"]:
                _, _, error = self._locked_identity(conn, raw)
                if error is None:
                    raise ApiError("ALREADY_AUTHENTICATED")
                raise ApiError("CSRF_INVALID")
        account = model.loginName.lower()
        self.limiter.before(account, ip)
        try:
            result = self._password_login(raw, csrf, model, account)
        except Exception:
            self.limiter.cancelled(account)
            raise
        if result is None:
            self.limiter.failed(account)
            raise ApiError("INVALID_CREDENTIALS")
        self.limiter.succeeded(account)
        return result

    def _password_login(self, raw, csrf, model, account):
        with self.db.transaction() as conn:
            candidate = repo.find_login_user(conn, account)
        password_hash = candidate["password_hash"] if candidate else DUMMY_HASH
        # Bound Argon2 memory use while keeping its queue and computation off the pool.
        with self._password_checks:
            correct = verify_password(password_hash, model.password)
        with self.db.transaction() as conn:
            user = repo.find_login_user(conn, account, lock=True)
            session = repo.find_session(conn, raw, lock=True)
            if (
                not session_matches(raw, session)
                or not self.alive(session, utcnow())
                or session["user_id"]
            ):
                raise ApiError("CSRF_INVALID")
            check_csrf(session, csrf)
            pi = credential_channel(raw) == "pi"
            # Only the same account and hash that passed verification can receive a session.
            # A password reset while Argon2 was running invalidates this login attempt.
            if (
                not correct
                or not candidate
                or not user
                or user["id"] != candidate["id"]
                or user["password_hash"] != password_hash
                or user["status"] != "active"
                or (pi and user["role"] != "student")
            ):
                return None
            now = utcnow()
            repo.revoke_session(conn, session["id"], "replaced", now)
            new_raw, new_csrf = new_token(), new_token()
            absolute = None if pi else now + timedelta(seconds=self.settings.absolute_seconds)
            authenticated = repo.insert_session(
                conn,
                new_raw,
                new_csrf,
                user["id"],
                now,
                None
                if pi
                else min(now + timedelta(seconds=self.settings.idle_seconds), absolute),
                absolute,
                policy="pi_remembered" if pi else "web",
            )
            return AuthResult(
                self.pi_authenticated_body(conn, user, authenticated)
                if pi
                else self.authenticated_body(conn, user, authenticated),
                new_raw,
                PI_COOKIE_SECONDS if pi else self.settings.absolute_seconds,
            )

    def logout(self, raw, csrf):
        with self.db.transaction() as conn:
            peek = repo.find_session(conn, raw)
            if not session_matches(raw, peek):
                peek = None
            if peek and peek["user_id"]:
                session, _, error = self._locked_identity(conn, raw)
                if error is None:
                    check_csrf(session, csrf)
                    repo.revoke_session(conn, session["id"], "logout", utcnow())
            elif peek:
                session = repo.find_session(conn, raw, lock=True)
                if self.alive(session, utcnow()):
                    check_csrf(session, csrf)
                    repo.revoke_session(conn, session["id"], "logout", utcnow())
        return AuthResult({"authenticated": False}, clear_cookie=True)

    def change_password(self, raw, csrf, model):
        with self.authorized(raw, csrf, check_write=True) as (conn, user, _):
            if not verify_password(user["password_hash"], model.currentPassword):
                raise ApiError("CURRENT_PASSWORD_INVALID")
            if model.newPassword == model.currentPassword:
                raise ApiError(
                    "VALIDATION_ERROR",
                    fields=[
                        {
                            "field": "newPassword",
                            "code": "same_password",
                            "message": "新密码不能与当前密码相同",
                        }
                    ],
                )
            repo.update_password(conn, user["id"], hash_password(model.newPassword))
            repo.revoke_user_sessions(conn, user["id"], "password_changed", utcnow())
        return AuthResult({"authenticated": False, "requiresLogin": True}, clear_cookie=True)
