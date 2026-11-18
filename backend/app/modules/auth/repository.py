"""Parameterized account/session persistence; callers own transaction boundaries."""

import re
from uuid import uuid4

from ...security import token_hash
from .credentials import token_value


def find_session(conn, raw, *, lock=False):
    raw = token_value(raw)
    if not raw or not re.fullmatch(r"[A-Za-z0-9_-]{43}", raw):
        return None
    suffix = " FOR UPDATE" if lock else ""
    return conn.execute(
        "SELECT * FROM auth.sessions WHERE token_hash=%s" + suffix, (token_hash(raw),)
    ).fetchone()


def find_user(conn, user_id, *, lock=False):
    suffix = " FOR UPDATE" if lock else ""
    return conn.execute("SELECT * FROM public.users WHERE id=%s" + suffix, (user_id,)).fetchone()


def find_login_user(conn, login_name, *, lock=False):
    suffix = " FOR UPDATE" if lock else ""
    return conn.execute(
        "SELECT * FROM public.users WHERE lower(login_name)=lower(%s)" + suffix, (login_name,)
    ).fetchone()


def insert_session(conn, raw, csrf, user_id, now, idle_expires, absolute_expires, *, policy="web"):
    return conn.execute(
        """
        INSERT INTO auth.sessions(id,token_hash,user_id,csrf_token,created_at,authenticated_at,
          last_seen_at,idle_expires_at,absolute_expires_at,policy)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *
    """,
        (
            uuid4(),
            token_hash(raw),
            user_id,
            csrf,
            now,
            now if user_id else None,
            now,
            idle_expires,
            absolute_expires,
            policy,
        ),
    ).fetchone()


def renew_session(conn, session_id, now, idle_expires):
    return conn.execute(
        """UPDATE auth.sessions SET last_seen_at=%s,idle_expires_at=%s
        WHERE id=%s AND revoked_at IS NULL RETURNING *""",
        (now, idle_expires, session_id),
    ).fetchone()


def revoke_session(conn, session_id, reason, now):
    conn.execute(
        """UPDATE auth.sessions SET revoked_at=%s,revoked_reason=%s
        WHERE id=%s AND revoked_at IS NULL""",
        (now, reason, session_id),
    )


def revoke_user_sessions(conn, user_id, reason, now):
    # Lock deterministically after the user lock; never lock session then user.
    conn.execute(
        "SELECT id FROM auth.sessions WHERE user_id=%s ORDER BY id FOR UPDATE", (user_id,)
    ).fetchall()
    conn.execute(
        """UPDATE auth.sessions SET revoked_at=%s,revoked_reason=%s
        WHERE user_id=%s AND revoked_at IS NULL""",
        (now, reason, user_id),
    )


def update_password(conn, user_id, encoded):
    conn.execute("UPDATE public.users SET password_hash=%s WHERE id=%s", (encoded, user_id))


def current_class(conn, user_id):
    return conn.execute(
        """
        SELECT c.id,c.name,c.school_year,c.grade_level FROM public.class_members m
        JOIN public.classes c ON c.id=m.class_id
        WHERE m.user_id=%s AND m.joined_at<=clock_timestamp() AND m.left_at IS NULL
          AND c.status='active'
        ORDER BY m.joined_at DESC,m.id LIMIT 1
    """,
        (user_id,),
    ).fetchone()
