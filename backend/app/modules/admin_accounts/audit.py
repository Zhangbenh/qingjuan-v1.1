"""Append-only administration history. Password material is never stored."""

from psycopg.types.json import Jsonb

_SECRET_KEYS = {
    "password",
    "passwordhash",
    "password_hash",
    "newpassword",
    "initialpassword",
    "currentpassword",
}


def _safe(detail):
    payload = {}
    for key, value in (detail or {}).items():
        folded = str(key).replace("_", "").lower()
        if folded in _SECRET_KEYS or "password" in str(key).lower():
            continue
        payload[key] = value
    return payload


def write_audit(conn, actor_id, action, target_type, target_id=None, detail=None):
    row = conn.execute(
        """INSERT INTO public.admin_audit_log(actor_id,action,target_type,target_id,detail)
           VALUES (%s,%s,%s,%s,%s) RETURNING id""",
        (actor_id, action, target_type, target_id, Jsonb(_safe(detail))),
    ).fetchone()
    return row["id"]
