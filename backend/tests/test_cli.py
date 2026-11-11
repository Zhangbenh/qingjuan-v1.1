from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher

from app import cli

from .support import NEW_PASSWORD
from .test_foundation_api import API, assert_error, login


def configure_cli(monkeypatch, database, command):
    database.require_disposable()
    monkeypatch.setenv("QINGJUAN_DATABASE_URL", database.app_dsn)
    monkeypatch.setattr(sys, "argv", ["qingjuan", command])


def test_teacher_creation_is_explicit_hashed_and_has_no_class_side_effects(
    database, records, monkeypatch, capsys
):
    configure_cli(monkeypatch, database, "create-teacher")
    fields = iter(["本地验证新教师", "fixture.created.teacher"])
    passwords = iter([NEW_PASSWORD, NEW_PASSWORD])
    monkeypatch.setattr("builtins.input", lambda prompt: next(fields))
    monkeypatch.setattr(cli, "getpass", lambda prompt: next(passwords))
    assert cli.main() == 0
    output = capsys.readouterr()
    assert NEW_PASSWORD not in output.out + output.err
    with database.connect() as connection:
        user = connection.execute(
            "SELECT * FROM public.users WHERE login_name='fixture.created.teacher'"
        ).fetchone()
        assert user["role"] == "teacher"
        assert user["status"] == "active"
        assert user["password_hash"] != NEW_PASSWORD
        assert PasswordHasher().verify(user["password_hash"], NEW_PASSWORD)
        assert connection.execute("SELECT count(*) AS n FROM public.users").fetchone()["n"] == 7
        assert connection.execute("SELECT count(*) AS n FROM public.classes").fetchone()["n"] == 4


def test_duplicate_teacher_name_does_not_reset_existing_password(
    database, records, monkeypatch, capsys
):
    with database.connect() as connection:
        original = connection.execute(
            "SELECT password_hash,updated_at FROM public.users WHERE login_name='fixture.teacher.a'"
        ).fetchone()
    configure_cli(monkeypatch, database, "create-teacher")
    fields = iter(["不能覆盖已有教师", "FIXTURE.TEACHER.A"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(fields))
    monkeypatch.setattr(cli, "getpass", lambda prompt: NEW_PASSWORD)
    assert cli.main() == 1
    assert "已存在" in capsys.readouterr().err
    with database.connect() as connection:
        assert (
            connection.execute(
                "SELECT password_hash,updated_at FROM public.users WHERE login_name='fixture.teacher.a'"
            ).fetchone()
            == original
        )


def test_cancelled_creation_leaves_no_account(database, records, monkeypatch):
    configure_cli(monkeypatch, database, "create-teacher")
    monkeypatch.setattr("builtins.input", lambda prompt: "fixture.cancelled")

    def cancelled(prompt):
        raise EOFError

    monkeypatch.setattr(cli, "getpass", cancelled)
    assert cli.main() == 1
    with database.connect() as connection:
        assert connection.execute("SELECT count(*) AS n FROM public.users").fetchone()["n"] == 6


def test_cleanup_and_restore_revocation_preserve_business_records(
    client, database, monkeypatch, capsys
):
    login(client)
    now = datetime.now(UTC)
    with database.connect() as connection:
        connection.execute(
            "INSERT INTO auth.sessions(token_hash,csrf_token,created_at,last_seen_at,idle_expires_at,absolute_expires_at) "
            "VALUES(%s,%s,%s,%s,%s,%s)",
            (
                "f" * 64,
                "x" * 43,
                now - timedelta(hours=1),
                now - timedelta(hours=1),
                now - timedelta(minutes=30),
                now - timedelta(minutes=30),
            ),
        )
        before = connection.execute("SELECT count(*) AS n FROM public.users").fetchone()["n"]
    configure_cli(monkeypatch, database, "cleanup-sessions")
    assert cli.main() == 0
    assert "1" in capsys.readouterr().out
    assert client.get(API + "/teacher/classes").status_code == 200
    with database.connect() as connection:
        assert (
            connection.execute(
                "SELECT count(*) AS n FROM auth.sessions WHERE token_hash=%s", ("f" * 64,)
            ).fetchone()["n"]
            == 0
        )
    configure_cli(monkeypatch, database, "revoke-restored-sessions")
    assert cli.main() == 0
    assert_error(client.get(API + "/teacher/classes"), 401, "SESSION_REVOKED")
    with database.connect() as connection:
        assert (
            connection.execute(
                "SELECT count(*) AS n FROM auth.sessions WHERE revoked_at IS NULL"
            ).fetchone()["n"]
            == 0
        )
        assert (
            connection.execute(
                "SELECT count(*) AS n FROM auth.sessions WHERE revoked_reason='restored'"
            ).fetchone()["n"]
            >= 1
        )
        assert (
            connection.execute("SELECT count(*) AS n FROM public.users").fetchone()["n"] == before
        )
