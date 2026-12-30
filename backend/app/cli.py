"""Explicit local maintenance. Never create accounts during service startup."""

import argparse
import json
import re
import sys
from getpass import getpass

import psycopg

from .config import Settings
from .db import Database
from .modules.admin_accounts.audit import write_audit
from .security import hash_password


def main():
    parser = argparse.ArgumentParser(description="青卷本地服务维护")
    parser.add_argument(
        "command",
        choices=[
            "create-teacher",
            "grant-admin",
            "cleanup-sessions",
            "revoke-restored-sessions",
            "check-media",
            "create-ai-import-key",
            "revoke-ai-import-key",
        ],
    )
    parser.add_argument("--admin", action="store_true", help="创建教师时同时设为管理员")
    parser.add_argument("--name", help="导题密钥名称")
    parser.add_argument("--admin-login", help="绑定的管理员登录名")
    parser.add_argument("--key-id", help="要作废的导题密钥编号")
    args = parser.parse_args()
    try:
        settings = Settings.from_env()
        db = Database(settings)
        db.pool.open(wait=False)
        try:
            if args.command == "create-teacher":
                name = input("教师姓名：").strip()
                login_name = input("登录名：")
                password = getpass("密码（15—128字符）：")
                confirmation = getpass("再次输入密码：")
                if (
                    not name
                    or len(name) > 80
                    or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{2,63}", login_name)
                ):
                    raise ValueError("姓名或登录名不符合规则")
                if not 15 <= len(password) <= 128 or password != confirmation:
                    raise ValueError("密码长度不符合要求或两次输入不一致")
                with db.transaction() as conn:
                    row = conn.execute(
                        """INSERT INTO public.users(name,login_name,password_hash,role,is_admin)
                        VALUES(%s,%s,%s,'teacher',%s) RETURNING id""",
                        (name, login_name, hash_password(password), args.admin),
                    ).fetchone()
                    if args.admin:
                        write_audit(
                            conn,
                            row["id"],
                            "teacher.create",
                            "teacher",
                            row["id"],
                            {"loginName": login_name, "isAdmin": True, "source": "cli"},
                        )
                print("教师账号已创建。")
            elif args.command == "grant-admin":
                login_name = input("登录名：").strip()
                if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{2,63}", login_name):
                    raise ValueError("登录名不符合规则")
                with db.transaction() as conn:
                    result = conn.execute(
                        """UPDATE public.users SET is_admin=true
                           WHERE lower(login_name)=lower(%s) AND role='teacher' AND status='active'""",
                        (login_name,),
                    )
                    if result.rowcount != 1:
                        raise ValueError("没有找到可授予的在职教师")
                    row = conn.execute(
                        "SELECT id FROM public.users WHERE lower(login_name)=lower(%s)",
                        (login_name,),
                    ).fetchone()
                    write_audit(
                        conn,
                        row["id"],
                        "teacher.grant_admin",
                        "teacher",
                        row["id"],
                        {"loginName": login_name, "source": "cli"},
                    )
                print("已授予管理员。")
            elif args.command == "cleanup-sessions":
                with db.transaction() as conn:
                    # Keep revoked/expired rows until absolute expiry so public errors remain stable.
                    result = conn.execute(
                        "DELETE FROM auth.sessions WHERE absolute_expires_at<=clock_timestamp()"
                    )
                print(f"已清理 {result.rowcount} 条过期会话。")
            elif args.command == "revoke-restored-sessions":
                with db.transaction() as conn:
                    result = conn.execute("""UPDATE auth.sessions SET revoked_at=clock_timestamp(),
                        revoked_reason='restored' WHERE revoked_at IS NULL""")
                print(f"已撤销 {result.rowcount} 条恢复出的会话。")
            elif args.command == "create-ai-import-key":
                from .modules.ai_import.keys import create_key

                name = (args.name or input("密钥名称：")).strip()
                login_name = (args.admin_login or input("管理员登录名：")).strip()
                with db.transaction() as conn:
                    owner = conn.execute(
                        """SELECT id FROM public.users
                           WHERE lower(login_name)=lower(%s) AND role='teacher'
                             AND status='active' AND is_admin""",
                        (login_name,),
                    ).fetchone()
                    if owner is None:
                        raise ValueError("没有找到可绑定的启用管理员")
                    row, raw = create_key(conn, name, owner["id"], owner["id"])
                print(f"密钥编号：{row['id']}")
                print("请立即保存下面的密钥原文，之后无法再次查看：")
                print(raw)
            elif args.command == "revoke-ai-import-key":
                from uuid import UUID

                from .modules.ai_import.keys import revoke_key

                key_id = UUID(args.key_id or input("密钥编号：").strip())
                login_name = (args.admin_login or input("操作管理员登录名：")).strip()
                with db.transaction() as conn:
                    actor = conn.execute(
                        """SELECT id FROM public.users
                           WHERE lower(login_name)=lower(%s) AND role='teacher'
                             AND status='active' AND is_admin""",
                        (login_name,),
                    ).fetchone()
                    if actor is None:
                        raise ValueError("没有找到可执行作废的启用管理员")
                    revoke_key(conn, key_id, actor["id"])
                print("密钥已作废。")
            else:
                from .modules.media.audit import audit_storage

                print(json.dumps(audit_storage(db, settings.media_root), ensure_ascii=False))
        finally:
            db.pool.close()
    except psycopg.errors.UniqueViolation:
        print("登录名已存在，未修改已有账号或密码。", file=sys.stderr)
        return 1
    except (ValueError, EOFError, KeyboardInterrupt):
        print("输入不符合规则或操作已取消，未创建账号。", file=sys.stderr)
        return 1
    except Exception:  # noqa: BLE001 -- never print database credentials from maintenance failures
        print("维护操作失败，请检查数据库状态和本机配置。", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
