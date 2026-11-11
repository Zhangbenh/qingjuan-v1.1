from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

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

    @staticmethod
    def alive(session, now):
        return bool(
            session
            and session["revoked_at"] is None
            and now < session["idle_expires_at"]
            and now < session["absolute_expires_at"]
        )

    def _locked_identity(self, conn, raw):
        peek = repo.find_session(conn, raw)
        if not peek or not peek["user_id"]:
            return None, None, ApiError("SESSION_REQUIRED", clear_cookie=not bool(peek))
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
                if touch:
                    now = utcnow()
                    session = repo.renew_session(
                        conn,
                        session["id"],
                        now,
                        min(
                            now + timedelta(seconds=self.settings.idle_seconds),
                            session["absolute_expires_at"],
                        ),
                    )
                yield conn, user, session
        # Disabled-account revocation must commit before returning its public error.
        if pending:
            raise pending

    def precheck(self, raw, csrf=None, *, check_write=False, teacher=False):
        with self.authorized(raw, csrf, check_write=check_write, teacher=teacher, touch=False):
            pass

    @staticmethod
    def public_user(conn, user):
        current = repo.current_class(conn, user["id"]) if user["role"] == "student" else None
        return {
            "id": str(user["id"]),
            "name": user["name"],
            "loginName": user["login_name"],
            "role": user["role"],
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
            now = utcnow()
            if peek and peek["user_id"]:
                session, user, error = self._locked_identity(conn, raw)
                if error is None:
                    now = utcnow()
                    session = repo.renew_session(
                        conn,
                        session["id"],
                        now,
                        min(
                            now + timedelta(seconds=self.settings.idle_seconds),
                            session["absolute_expires_at"],
                        ),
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
            session = repo.insert_session(conn, raw, csrf, None, now, expires, expires)
            return AuthResult(self.anonymous_body(session), raw, self.settings.anon_seconds)

    def login(self, raw, csrf, model, ip):
        # Validate the anonymous capability before password work or enumeration checks.
        with self.db.transaction() as conn:
            peek = repo.find_session(conn, raw)
            if not self.alive(peek, utcnow()):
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
            user = repo.find_login_user(conn, account, lock=True)
            session = repo.find_session(conn, raw, lock=True)
            if not self.alive(session, utcnow()) or session["user_id"]:
                raise ApiError("CSRF_INVALID")
            check_csrf(session, csrf)
            correct = verify_password(user["password_hash"] if user else DUMMY_HASH, model.password)
            if not user or not correct or user["status"] != "active":
                return None
            else:
                now = utcnow()
                repo.revoke_session(conn, session["id"], "replaced", now)
                new_raw, new_csrf = new_token(), new_token()
                absolute = now + timedelta(seconds=self.settings.absolute_seconds)
                authenticated = repo.insert_session(
                    conn,
                    new_raw,
                    new_csrf,
                    user["id"],
                    now,
                    min(now + timedelta(seconds=self.settings.idle_seconds), absolute),
                    absolute,
                )
                return AuthResult(
                    self.authenticated_body(conn, user, authenticated),
                    new_raw,
                    self.settings.absolute_seconds,
                )

    def logout(self, raw, csrf):
        with self.db.transaction() as conn:
            peek = repo.find_session(conn, raw)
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
