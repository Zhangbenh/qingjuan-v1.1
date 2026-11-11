from __future__ import annotations

import json
import os
import subprocess
import sys
from uuid import uuid4

from app import cli

from .question_support import (
    create_question,
    image_bytes,
    media_rows,
    question_payload,
    stored_files,
    uploaded_image,
)
from .roster_support import snapshot_rows
from .support import ROOT
from .test_foundation_api import API, assert_error, login


def test_check_media_reports_missing_orphan_unreferenced_and_corrupt_files_without_changes(
    client, settings, database, monkeypatch, capsys
):
    from app.modules.media import storage

    login(client)
    referenced = uploaded_image(client)
    unreferenced = uploaded_image(client)
    payload = question_payload("essay")
    payload["content"]["stem"].append({"type": "image", "mediaId": referenced["mediaId"]})
    create_question(client, payload)
    rows = {str(row["id"]): row for row in media_rows(database)}
    (settings.media_root / rows[referenced["mediaId"]]["storage_key"]).unlink()
    altered_path = settings.media_root / rows[unreferenced["mediaId"]]["storage_key"]
    altered_path.write_bytes(altered_path.read_bytes() + b"damaged-size")
    orphan_key = storage.store_original(settings.media_root, uuid4(), "png", image_bytes())
    before_rows = media_rows(database)
    before_files = stored_files(settings.media_root)
    before_times = {path: (settings.media_root / path).stat().st_mtime_ns for path in before_files}
    monkeypatch.setenv("QINGJUAN_DATABASE_URL", database.app_dsn)
    monkeypatch.setenv("QINGJUAN_MEDIA_ROOT", str(settings.media_root))
    monkeypatch.setattr(sys, "argv", ["qingjuan", "check-media"])
    capsys.readouterr()
    assert cli.main() == 0
    result = json.loads(capsys.readouterr().out)
    assert result["ok"] is False
    assert result["metadataCount"] == 2
    assert referenced["mediaId"] in result["missingFiles"]
    assert unreferenced["mediaId"] in result["mismatchedFiles"]
    assert unreferenced["mediaId"] in result["unreferencedMediaIds"]
    assert referenced["mediaId"] not in result["unreferencedMediaIds"]
    assert orphan_key in result["orphanFiles"]
    assert media_rows(database) == before_rows
    assert stored_files(settings.media_root) == before_files
    assert {
        path: (settings.media_root / path).stat().st_mtime_ns for path in before_files
    } == before_times


def test_unreferenced_upload_and_orphan_are_audit_notices_not_integrity_failures(client, settings):
    from app.modules.media.audit import audit_storage
    from app.modules.media.storage import store_original

    login(client)
    media = uploaded_image(client)
    orphan = store_original(settings.media_root, uuid4(), "png", image_bytes())
    report = audit_storage(client.app.state.db, settings.media_root)
    assert report["ok"] is True
    assert report["unreferencedMediaIds"] == [media["mediaId"]]
    assert report["orphanFiles"] == [orphan]
    assert report["metadataCount"] == 1
    assert report["fileCount"] == 2


def test_storage_path_and_symlink_escape_are_never_read_or_fixed(
    client, settings, database, records, tmp_path
):
    from app.modules.media.audit import audit_storage

    login(client)
    settings.media_root.mkdir(parents=True, exist_ok=True)
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"controlled fixture outside media root")
    symlink = settings.media_root / "outside-link.png"
    symlink.symlink_to(outside)
    media_id = uuid4()
    with database.connect() as connection:
        connection.execute(
            "INSERT INTO public.media_files(id,original_name,storage_key,mime_type,size_bytes,uploaded_by) VALUES(%s,'unsafe.png','../outside.png','image/png',%s,%s)",
            (media_id, outside.stat().st_size, records["teacher_a"]),
        )
    response = client.get(API + f"/media/{media_id}/content")
    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE")
    assert b"controlled fixture" not in response.content
    before = outside.read_bytes()
    metadata = snapshot_rows(database, "SELECT * FROM public.media_files ORDER BY id")
    report = audit_storage(client.app.state.db, settings.media_root)
    assert report["ok"] is False
    assert str(media_id) in report["invalidPaths"]
    assert "outside-link.png" in report["unsafeEntries"]
    assert outside.read_bytes() == before
    assert symlink.is_symlink()
    assert snapshot_rows(database, "SELECT * FROM public.media_files ORDER BY id") == metadata


def test_fifo_read_and_audit_are_bounded_and_reject_nonregular_storage(
    client, settings, database, records
):
    login(client)
    settings.media_root.mkdir(parents=True, exist_ok=True)
    fifo = settings.media_root / "fixture-pipe.png"
    os.mkfifo(fifo)
    media_id = uuid4()
    with database.connect() as connection:
        connection.execute(
            "INSERT INTO public.media_files(id,original_name,storage_key,mime_type,size_bytes,uploaded_by) VALUES(%s,'pipe.png','fixture-pipe.png','image/png',1,%s)",
            (media_id, records["teacher_a"]),
        )
    read_script = """import sys
from app.modules.media.storage import read_original, InvalidStoragePath
try:
    read_original(sys.argv[1], 'fixture-pipe.png', 1)
except InvalidStoragePath:
    raise SystemExit(0)
raise SystemExit(1)
"""
    result = subprocess.run(
        [sys.executable, "-c", read_script, str(settings.media_root)],
        cwd=ROOT / "backend",
        capture_output=True,
        timeout=5,
        check=False,
    )
    assert result.returncode == 0
    audit_script = """import json, sys
from app.config import Settings
from app.db import Database
from app.modules.media.audit import audit_storage
db = Database(Settings.from_env())
db.pool.open(wait=False)
try:
    print(json.dumps(audit_storage(db, sys.argv[1])))
finally:
    db.pool.close()
"""
    environment = dict(
        os.environ,
        QINGJUAN_DATABASE_URL=database.app_dsn,
        QINGJUAN_MEDIA_ROOT=str(settings.media_root),
    )
    result = subprocess.run(
        [sys.executable, "-c", audit_script, str(settings.media_root)],
        cwd=ROOT / "backend",
        env=environment,
        capture_output=True,
        timeout=5,
        check=False,
    )
    assert result.returncode == 0
    report = json.loads(result.stdout)
    assert str(media_id) in report["invalidPaths"]
    assert "fixture-pipe.png" in report["unsafeEntries"]
    assert report["ok"] is False
    assert fifo.exists()
