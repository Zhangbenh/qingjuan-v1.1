"""Create, hash and revoke AI import keys. Plaintext is never stored."""

from hashlib import sha256
from secrets import token_urlsafe

from ..admin_accounts.audit import write_audit


def hash_key(raw):
    return sha256(raw.encode()).hexdigest()


def new_key():
    return token_urlsafe(32)


def create_key(conn, name, owner_admin_id, actor_id=None):
    name = (name or "").strip()
    if not name or len(name) > 100:
        raise ValueError("密钥名称须为1—100字")
    owner = conn.execute(
        """SELECT id FROM public.users
           WHERE id=%s AND role='teacher' AND status='active' AND is_admin""",
        (owner_admin_id,),
    ).fetchone()
    if owner is None:
        raise ValueError("只能绑定启用中的管理员")
    raw = new_key()
    row = conn.execute(
        """INSERT INTO public.ai_import_keys(name,key_hash,owner_admin_id)
           VALUES(%s,%s,%s) RETURNING id,name,owner_admin_id,created_at""",
        (name, hash_key(raw), owner_admin_id),
    ).fetchone()
    write_audit(
        conn,
        actor_id or owner_admin_id,
        "ai_import.key_create",
        "ai_import_key",
        row["id"],
        {"name": name, "ownerAdminId": str(owner_admin_id)},
    )
    return row, raw


def revoke_key(conn, key_id, actor_id):
    row = conn.execute(
        "SELECT * FROM public.ai_import_keys WHERE id=%s FOR UPDATE", (key_id,)
    ).fetchone()
    if row is None:
        raise ValueError("没有找到这把密钥")
    if row["revoked_at"] is not None:
        raise ValueError("这把密钥已经作废")
    conn.execute(
        """UPDATE public.ai_import_keys
           SET revoked_at=clock_timestamp(), revoked_by=%s WHERE id=%s""",
        (actor_id, key_id),
    )
    write_audit(
        conn,
        actor_id,
        "ai_import.key_revoke",
        "ai_import_key",
        key_id,
        {"name": row["name"]},
    )
    return row
