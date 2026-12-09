"""Operator identity without a browser session or CSRF.

Services keep calling ``auth.authorized(...)`` and reading ``auth.settings``.
This object yields the same ``(connection, user, session)`` triple, but the
user is loaded by login name. It does not read or write ``auth.sessions`` and
it is not attached to any HTTP route.

``service_transaction(..., rollback=True)`` is the dry-run seam. Service
methods commit the transaction owned by ``authorized``; joining those calls
onto one outer transaction lets confirm, kp-add and import roll a whole plan back
without changing the services. Read-only commands do not use this module.
"""

import re
from contextlib import contextmanager

from ..errors import ApiError
from ..modules.auth import repository as accounts

_LOGIN_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{2,63}")


class _Rollback(Exception):
    """Internal signal. Not an application error and not a database failure."""


class JoinedDatabase:
    """Expose ``transaction()`` as a savepoint on a connection the caller owns."""

    def __init__(self, connection):
        self.connection = connection

    @contextmanager
    def transaction(self):
        # The outer transaction already set the isolation level. SET TRANSACTION
        # is illegal inside a savepoint, so this block only groups the writes.
        with self.connection.transaction():
            yield self.connection


@contextmanager
def service_transaction(database, *, rollback=False):
    """Hold one pooled connection around one or more service calls.

    ``rollback=True`` undoes every write those calls performed. ``rollback=False``
    commits them. Either way the connection is the application role already
    configured on ``database``.
    """
    with database.pool.connection() as connection:
        try:
            with connection.transaction():
                connection.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
                yield JoinedDatabase(connection)
                if rollback:
                    raise _Rollback()
        except _Rollback:
            if not rollback:
                raise


def _operator_session(user):
    # A marker, not an auth.sessions row. Callers must not print ``user``:
    # the row is the same shape services already receive, including the hash.
    return {
        "id": None,
        "user_id": user["id"],
        "policy": "operator",
        "csrf_token": None,
        "revoked_at": None,
        "authenticated_at": None,
        "last_seen_at": None,
        "idle_expires_at": None,
        "absolute_expires_at": None,
    }


class OperatorIdentity:
    """Stand-in for ``AuthService`` when a person runs a local operator command."""

    def __init__(self, db, settings, login_name):
        if not isinstance(login_name, str) or not _LOGIN_NAME.fullmatch(login_name):
            raise ValueError("运维身份需要有效登录名")
        self.db = db
        self.settings = settings
        self.login_name = login_name

    @contextmanager
    def authorized(
        self,
        raw,
        csrf=None,
        *,
        check_write=False,
        teacher=False,
        student=False,
        touch=True,
        management_write=False,
    ):
        # ``raw``, ``csrf``, ``check_write`` and ``touch`` stay in the signature
        # so service call sites do not change. None of them open or renew a session.
        del raw, csrf, check_write, touch
        pending = None
        with self.db.transaction() as conn:
            if management_write:
                conn.execute("SELECT pg_advisory_xact_lock(175034,1)")
            user = accounts.find_login_user(conn, self.login_name, lock=True)
            if user is None:
                pending = ApiError("SESSION_REQUIRED")
            elif user["status"] != "active":
                # Refuse the login and leave existing browser sessions untouched.
                pending = ApiError("ACCOUNT_DISABLED")
            else:
                if teacher and user["role"] != "teacher":
                    raise ApiError("FORBIDDEN")
                if student and user["role"] != "student":
                    raise ApiError("FORBIDDEN")
                yield conn, user, _operator_session(user)
        if pending:
            raise pending
