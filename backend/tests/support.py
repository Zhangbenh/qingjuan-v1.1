"""Create fictional fixtures in a randomly named verification database.

This module never seeds, truncates or drops the main qingjuan database.
Connection strings are kept out of object representations and output.
"""

from __future__ import annotations

import importlib.util
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
from argon2 import PasswordHasher
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
ORIGIN = "http://127.0.0.1:5173"
PASSWORD = "Test password 2026!"
NEW_PASSWORD = "Changed password 2026!"


@dataclass
class VerificationDatabase:
    name: str
    app_dsn: str = field(repr=False)
    admin_dsn: str = field(repr=False)

    def connect(self):
        self.require_disposable()
        return psycopg.connect(self.admin_dsn, row_factory=dict_row)

    def require_disposable(self):
        if not self.name.startswith("qingjuan_verify_"):
            raise RuntimeError("Fixtures are restricted to disposable verification databases")


def database_manager():
    spec = importlib.util.spec_from_file_location(
        "qingjuan_database_manager_for_tests", ROOT / "database/manage.py"
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("Database management tool is unavailable")
    manager = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(manager)
    return manager


@contextmanager
def verification_database(*, through=None) -> Iterator[VerificationDatabase]:
    manager = database_manager()
    config = manager.config()
    if not config.get("QINGJUAN_APP_PASSWORD") or not config.get("QINGJUAN_ADMIN_PASSWORD"):
        raise RuntimeError("Initialize the local database with database/manage.py up before tests")
    name = "qingjuan_verify_api_" + uuid4().hex[:12]
    port = config.get("QINGJUAN_DB_PORT", "15433")
    database = VerificationDatabase(
        name=name,
        app_dsn=make_conninfo(
            host="127.0.0.1",
            port=port,
            dbname=name,
            user="qingjuan_app",
            password=config["QINGJUAN_APP_PASSWORD"],
            connect_timeout=3,
        ),
        admin_dsn=make_conninfo(
            host="127.0.0.1",
            port=port,
            dbname=name,
            user="qingjuan_admin",
            password=config["QINGJUAN_ADMIN_PASSWORD"],
            connect_timeout=3,
        ),
    )
    database.require_disposable()
    manager.sql(f"CREATE DATABASE {name};", "postgres", capture=True)
    try:
        manager.migrate(name, through=through)
        yield database
    finally:
        database.require_disposable()
        manager.sql(f"DROP DATABASE {name} WITH (FORCE);", "postgres", capture=True)


def seed_records(database: VerificationDatabase, *, knowledge=True) -> dict[str, UUID]:
    """Reset this isolated database and seed teachers, classes and students."""
    database.require_disposable()
    ids = {
        name: uuid4()
        for name in (
            "teacher_a",
            "teacher_b",
            "teacher_empty",
            "student",
            "student_disabled",
            "student_b",
            "class_a",
            "class_b",
            "class_private",
            "class_archived",
        )
    }
    password_hash = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1).hash(PASSWORD)
    now = datetime.now(UTC)
    joined = now - timedelta(days=30)
    with database.connect() as connection:
        connection.execute(
            "TRUNCATE auth.sessions, public.class_members, public.classes, public.users CASCADE"
        )
        users = [
            (ids["teacher_a"], "验证教师甲", "fixture.teacher.a", "teacher", None, "active"),
            (ids["teacher_b"], "验证教师乙", "fixture.teacher.b", "teacher", None, "active"),
            (
                ids["teacher_empty"],
                "验证空班教师",
                "fixture.teacher.empty",
                "teacher",
                None,
                "active",
            ),
            (ids["student"], "验证学生", "fixture.student", "student", "FIXTURE-001", "active"),
            (
                ids["student_disabled"],
                "验证停用学生",
                "fixture.student.disabled",
                "student",
                "FIXTURE-002",
                "disabled",
            ),
            (
                ids["student_b"],
                "验证学生乙",
                "fixture.student.b",
                "student",
                "FIXTURE-003",
                "active",
            ),
        ]
        for user_id, name, login, role, number, status in users:
            connection.execute(
                "INSERT INTO public.users(id,name,login_name,password_hash,role,identity_number,status) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s)",
                (user_id, name, login, password_hash, role, number, status),
            )
        has_admin = connection.execute(
            """SELECT 1 FROM information_schema.columns
               WHERE table_schema='public' AND table_name='users' AND column_name='is_admin'"""
        ).fetchone()
        if has_admin:
            connection.execute(
                "UPDATE public.users SET is_admin=true WHERE id=%s", (ids["teacher_a"],)
            )
        for key, label, class_number, teacher, status in [
            ("class_a", "验证一班", 1, "teacher_a", "active"),
            ("class_b", "验证二班", 2, "teacher_b", "active"),
            ("class_private", "独立三班", 3, "teacher_b", "active"),
            ("class_archived", "归档四班", 4, "teacher_b", "archived"),
        ]:
            connection.execute(
                "INSERT INTO public.classes(id,name,school_year,grade_level,class_number,managed_by,status) "
                "VALUES(%s,%s,'2026-2027',5,%s,%s,%s)",
                (ids[key], label, class_number, ids[teacher], status),
            )
        for class_key, user_key, subject in [
            ("class_a", "teacher_a", "科学"),
            ("class_b", "teacher_a", "科学"),
            ("class_b", "teacher_a", "数学"),
            ("class_b", "teacher_b", "科学"),
            ("class_a", "student", None),
            ("class_a", "student_disabled", None),
            ("class_b", "student_b", None),
        ]:
            connection.execute(
                "INSERT INTO public.class_members(class_id,user_id,subject,joined_at) VALUES(%s,%s,%s,%s)",
                (ids[class_key], ids[user_key], subject, joined),
            )
        connection.execute(
            "INSERT INTO public.class_members(class_id,user_id,subject,joined_at,left_at) "
            "VALUES(%s,%s,'科学',%s,%s)",
            (ids["class_private"], ids["teacher_a"], joined, now - timedelta(days=1)),
        )
        from .knowledge_support import seed_knowledge

        if knowledge:
            seed_knowledge(connection, ids["teacher_a"])
    return ids
