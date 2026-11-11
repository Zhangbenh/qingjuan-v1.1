"""Explicit local maintenance. Never create accounts during service startup."""

import argparse
import json
import re
import sys
from getpass import getpass

import psycopg

from .config import Settings
from .db import Database
from .security import hash_password


def main():
    parser = argparse.ArgumentParser(description="青卷本地服务维护")
    parser.add_argument(
        "command",
        choices=["create-teacher", "cleanup-sessions", "revoke-restored-sessions", "check-media"],
    )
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
                    conn.execute(
                        """INSERT INTO public.users(name,login_name,password_hash,role)
                        VALUES(%s,%s,%s,'teacher')""",
                        (name, login_name, hash_password(password)),
                    )
                print("教师账号已创建。")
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
