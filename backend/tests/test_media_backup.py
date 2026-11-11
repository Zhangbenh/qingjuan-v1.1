"""Recover nonempty SQL and immutable image bytes together in a second isolated store."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from dataclasses import replace
from uuid import uuid4

from fastapi.testclient import TestClient
from psycopg.conninfo import make_conninfo

from app import cli
from app.main import create_app

from .question_support import (
    create_question,
    image_bytes,
    media_rows,
    question_payload,
    stored_files,
    uploaded_image,
)
from .roster_support import read_ok
from .support import ORIGIN, VerificationDatabase, database_manager
from .test_foundation_api import API, COOKIE, assert_error, login, session_row, use_cookie


def test_database_and_immutable_images_restore_together_before_session_invalidation(
    client, settings, database, tmp_path, monkeypatch, capsys
):
    database.require_disposable()
    login(client)
    original_bytes = image_bytes("PNG", size=(9, 7), color=(11, 73, 139))
    media = uploaded_image(client, original_bytes)
    payload = question_payload("essay")
    payload["content"]["stem"].append({"type": "image", "mediaId": media["mediaId"]})
    question = create_question(client, payload)
    original_cookie = client.cookies.get(COOKIE)
    original_rows = media_rows(database)
    original_files = stored_files(settings.media_root)
    assert len(original_rows) == len(original_files) == 1

    manager = database_manager()
    recovered_name = "qingjuan_verify_media_restore_" + uuid4().hex[:12]
    recovered = VerificationDatabase(
        name=recovered_name,
        app_dsn=make_conninfo(database.app_dsn, dbname=recovered_name),
        admin_dsn=make_conninfo(database.admin_dsn, dbname=recovered_name),
    )
    recovered.require_disposable()
    recovered_root = tmp_path / "recovered-media"

    # pg_dump provides the consistent database snapshot first. Immutable originals
    # are copied afterwards; no media writer/cleaner runs in this acceptance case.
    archive = subprocess.run(
        manager.COMPOSE
        + ["exec", "-T", "postgres", "pg_dump", "-U", manager.ADMIN, "-d", database.name, "-Fc"],
        capture_output=True,
        check=False,
    )
    assert archive.returncode == 0, "Disposable database backup failed"
    assert archive.stdout
    created = False
    try:
        shutil.copytree(settings.media_root, recovered_root)
        assert stored_files(recovered_root) == original_files
        manager.sql(f"CREATE DATABASE {recovered_name};", "postgres", capture=True)
        created = True
        restored = subprocess.run(
            manager.COMPOSE
            + [
                "exec",
                "-T",
                "postgres",
                "pg_restore",
                "--exit-on-error",
                "--single-transaction",
                "--no-owner",
                "--no-privileges",
                "-U",
                manager.ADMIN,
                "-d",
                recovered_name,
            ],
            input=archive.stdout,
            capture_output=True,
            check=False,
        )
        assert restored.returncode == 0, "Disposable database recovery failed"
        # Only reapply existing application grants; migration checksums prevent replay.
        manager.migrate(recovered_name)
        assert media_rows(recovered) == original_rows
        assert session_row(recovered, original_cookie)["revoked_at"] is None

        monkeypatch.setenv("QINGJUAN_DATABASE_URL", recovered.app_dsn)
        monkeypatch.setenv("QINGJUAN_MEDIA_ROOT", str(recovered_root))
        monkeypatch.setattr(sys, "argv", ["qingjuan", "check-media"])
        capsys.readouterr()
        assert cli.main() == 0
        report = json.loads(capsys.readouterr().out)
        assert report["ok"] is True
        assert report["metadataCount"] == report["fileCount"] == 1
        for field in (
            "missingFiles",
            "mismatchedFiles",
            "unreadableFiles",
            "invalidPaths",
            "orphanFiles",
            "unsafeEntries",
            "unreferencedMediaIds",
        ):
            assert report[field] == []
        assert stored_files(recovered_root) == original_files
        for record in media_rows(recovered):
            assert (recovered_root / record["storage_key"]).read_bytes() == original_bytes

        # Restored cookies are explicitly invalidated before exposing recovered APIs.
        manager.revoke_restored_sessions(recovered_name)
        assert session_row(recovered, original_cookie)["revoked_reason"] == "restored"
        recovered_settings = replace(settings, db_dsn=recovered.app_dsn, media_root=recovered_root)
        with TestClient(create_app(recovered_settings), base_url=ORIGIN) as recovered_client:
            use_cookie(recovered_client, original_cookie)
            assert_error(recovered_client.get(media["contentUrl"]), 401, "SESSION_REVOKED")
            recovered_client.cookies.clear()
            login(recovered_client)
            restored_question = read_ok(
                recovered_client, f"/teacher/questions/{question['id']}", "QuestionDetail"
            )
            assert restored_question == question
            assert recovered_client.get(media["contentUrl"]).content == original_bytes
            assert recovered_client.get(API + "/me").json()["authenticated"] is True
        # The source store remains intact throughout verification of the copy.
        assert media_rows(database) == original_rows
        assert stored_files(settings.media_root) == original_files
        assert session_row(database, original_cookie)["revoked_at"] is None
    finally:
        if created:
            recovered.require_disposable()
            manager.sql(f"DROP DATABASE {recovered_name} WITH (FORCE);", "postgres", capture=True)
        shutil.rmtree(recovered_root, ignore_errors=True)
