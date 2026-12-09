"""import. Writes run only against the disposable verification database."""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from app.errors import ApiError
from app.modules.auth.service import timestamp
from app.modules.media.images import inspect_image
from app.modules.question_import_jobs.package import parse_v3
from app.modules.question_import_jobs.service import QuestionImportJobService
from app.modules.question_imports.service import media_id_for
from app.ops import cli as ops_cli
from app.ops.apply import predicted_media_keys
from app.ops.safety import OpsRefusal, load_backup, remove_proven_media

from .knowledge_support import POINT_A, kid
from .support import PASSWORD
from .test_ops import assert_hidden, library_counts
from .test_ops_apply import (
    assert_quiet,
    backup_receipt,
    content_of,
    digest,
    invoke_write,
    plant_active,
)
from .test_question_imports import bundle, zip_bytes

EXPLANATION = "这是解题解析，不是评分说明。"
RUBRIC = "按实验条件与记录评分。"
STEM = "保留题干原文"


def archive_receipt(directory, *, age=timedelta(0), digest=None, payload=None):
    directory.mkdir(parents=True, exist_ok=True)
    archive = directory / "qingjuan-20261208T051102Z-ef93d9e6b1eb.tar.gz"
    archive.write_bytes(b"single-archive-backup")
    body = payload or {
        "id": "qingjuan-20261208T051102Z-ef93d9e6b1eb",
        "createdAt": timestamp(datetime.now(UTC) - age),
        "archive": {
            "path": str(archive),
            "sha256": digest or hashlib.sha256(archive.read_bytes()).hexdigest(),
        },
    }
    path = directory / "backup.json"
    path.write_text(json.dumps(body), encoding="utf-8")
    return path


def science_zip(path, *, explanation=EXPLANATION, package_id=None, images=True):
    document, assets = bundle(kinds=("judge",), images=images, version=3)
    if package_id is not None:
        document["packageId"] = str(package_id)
    document["questions"][0]["request"]["content"]["explanation"] = explanation
    path.write_bytes(zip_bytes(document, assets))
    return document


def media_key(package_path, teacher_id):
    with package_path.open("rb") as handle, parse_v3(handle) as package:
        media_id = media_id_for(teacher_id, package)["assets/实验.png"]
        _mime, extension = inspect_image(package.media["assets/实验.png"].path.read_bytes())
        payload = package.media["assets/实验.png"].path.read_bytes()
    return f"{media_id.hex[:2]}/{media_id}.{extension}", payload


def file_map(root):
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file()
    }


def quiet(text):
    assert EXPLANATION not in text
    assert RUBRIC not in text
    assert STEM not in text
    assert PASSWORD not in text
    assert "password_hash" not in text


def test_backup_receipt_accepts_one_archive_without_weakening_checks(tmp_path):
    loaded = load_backup(archive_receipt(tmp_path / "archive", age=timedelta(minutes=-4)))
    assert loaded["archivePath"].endswith("qingjuan-20261208T051102Z-ef93d9e6b1eb.tar.gz")
    assert loaded["databasePath"] is None
    assert loaded["mediaPath"] is None
    assert loaded["id"] == "qingjuan-20261208T051102Z-ef93d9e6b1eb"

    two = load_backup(backup_receipt(tmp_path / "split"))
    assert two["archivePath"] is None
    assert two["databasePath"].endswith("db.dump")
    assert two["mediaPath"].endswith("media.txt")

    with pytest.raises(OpsRefusal) as future:
        load_backup(archive_receipt(tmp_path / "future", age=timedelta(minutes=-6)))
    assert future.value.code == "BACKUP_STALE"
    with pytest.raises(OpsRefusal) as stale:
        load_backup(archive_receipt(tmp_path / "stale", age=timedelta(hours=13)))
    assert stale.value.code == "BACKUP_STALE"
    with pytest.raises(OpsRefusal) as mismatch:
        load_backup(archive_receipt(tmp_path / "bad", digest="ab" * 32))
    assert mismatch.value.code == "BACKUP_MISMATCH"
    with pytest.raises(OpsRefusal) as upper:
        load_backup(archive_receipt(tmp_path / "upper", digest="AB" * 32))
    assert upper.value.code == "BACKUP_MISMATCH"

    archive = archive_receipt(tmp_path / "tamper")
    body = json.loads(archive.read_text(encoding="utf-8"))
    Path(body["archive"]["path"]).write_bytes(b"single-archive-backup-tampered")
    with pytest.raises(OpsRefusal) as tampered:
        load_backup(archive)
    assert tampered.value.code == "BACKUP_MISMATCH"

    mixed = archive_receipt(tmp_path / "mixed")
    mixed_body = json.loads(mixed.read_text(encoding="utf-8"))
    mixed_body["database"] = mixed_body["archive"]
    mixed_body["media"] = mixed_body["archive"]
    mixed.write_text(json.dumps(mixed_body), encoding="utf-8")
    with pytest.raises(OpsRefusal) as both:
        load_backup(mixed)
    assert both.value.code == "BACKUP_MISMATCH"

    empty = archive_receipt(
        tmp_path / "empty",
        payload={"id": "backup-empty", "createdAt": timestamp(datetime.now(UTC))},
    )
    with pytest.raises(OpsRefusal) as missing:
        load_backup(empty)
    assert missing.value.code == "BACKUP_MISMATCH"


def test_remove_proven_media_leaves_unproven_and_existing(tmp_path):
    root = tmp_path / "media"
    (root / "ab").mkdir(parents=True)
    created = root / "ab" / "created.png"
    created.write_bytes(b"new")
    stranger = root / "stranger.bin"
    stranger.write_bytes(b"leave-me")
    kept = root / "keep.txt"
    kept.write_bytes(b"existing")
    removed = remove_proven_media(root, ["ab/created.png", "../keep.txt"])
    assert removed == ["ab/created.png"]
    assert not created.exists()
    assert stranger.read_bytes() == b"leave-me"
    assert kept.read_bytes() == b"existing"


def test_predicted_keys_follow_the_real_teacher(tmp_path):
    package = tmp_path / "包.zip"
    science_zip(package)
    teacher = uuid4()
    assert predicted_media_keys(package, teacher) == {media_key(package, teacher)[0]}
    assert predicted_media_keys(package, UUID(int=0)) == {media_key(package, UUID(int=0))[0]}
    assert predicted_media_keys(package, teacher) != predicted_media_keys(package, UUID(int=0))
    source = Path(predicted_media_keys.__code__.co_filename).read_text(encoding="utf-8")
    assert "UUID(int=0)" not in source
    assert "QuestionImportJobService" in source


def test_import_dry_run_removes_new_images_and_apply_stores_explanation(
    database, records, settings, monkeypatch, capsys, tmp_path
):
    bystander = plant_active(settings)
    point_digest = digest(database, "public.knowledge_nodes", POINT_A)
    bystander_digest = digest(database, "public.questions", bystander)
    before = library_counts(database)
    package = tmp_path / "包.zip"
    science_zip(package)
    relative, payload = media_key(package, records["teacher_a"])
    assert relative != media_key(package, UUID(int=0))[0]
    media = tmp_path / "media"
    media.mkdir()
    kept = media / "keep.txt"
    kept.write_bytes(b"existing-media")
    audit = tmp_path / "audit"
    audit.mkdir()
    code, output = invoke_write(
        monkeypatch,
        database,
        capsys,
        [
            "import",
            str(package),
            "--book",
            str(kid("sciencebook")),
            "--login",
            "fixture.teacher.a",
        ],
        media_root=media,
    )
    report = json.loads(output.out)
    assert code == 0, output.err
    assert report["applied"] is False
    assert report["replayed"] is False
    assert report["createdQuestionCount"] == 1
    assert report["createdMediaCount"] == 1
    assert report["mediaFilesKept"] is False
    assert report["mediaFilesCreated"] == []
    assert report["mediaFilesRemoved"] == [relative]
    assert report["questions"][0]["status"] == "draft"
    assert report["questions"][0]["importKey"] == "q0"
    assert "stem" not in report["questions"][0]
    assert file_map(media) == {"keep.txt": b"existing-media"}
    assert library_counts(database) == before
    assert not (audit / "audit.jsonl").exists()
    quiet(output.out + output.err)
    assert_hidden(output.out + output.err, database)

    receipt = archive_receipt(tmp_path / "backup")
    applied, applied_output = invoke_write(
        monkeypatch,
        database,
        capsys,
        [
            "import",
            str(package),
            "--book",
            str(kid("sciencebook")),
            "--login",
            "fixture.teacher.a",
            "--apply",
            "--backup",
            str(receipt),
            "--audit-dir",
            str(audit),
        ],
        media_root=media,
    )
    committed = json.loads(applied_output.out)
    assert applied == 0, applied_output.err
    assert committed["applied"] is True
    assert committed["mediaFilesKept"] is True
    assert committed["mediaFilesCreated"] == [relative]
    assert committed["backupId"] == "qingjuan-20261208T051102Z-ef93d9e6b1eb"
    assert "mediaFilesRemoved" not in committed
    assert file_map(media)[relative] == payload
    assert file_map(media)["keep.txt"] == b"existing-media"
    question_id = committed["questions"][0]["id"]
    stored = content_of(database, question_id)
    assert stored["explanation"] == EXPLANATION
    assert stored["rubric"] == RUBRIC
    assert EXPLANATION not in stored["rubric"]
    with database.connect() as connection:
        job = connection.execute(
            """SELECT status, teacher_id, book_id,
                      (SELECT status FROM public.question_import_items WHERE job_id = j.id) AS item
               FROM public.question_import_jobs j WHERE j.id = %s""",
            (committed["jobId"],),
        ).fetchone()
        owner = connection.execute(
            "SELECT created_by FROM public.questions WHERE id = %s", (question_id,)
        ).fetchone()
        media_row = connection.execute(
            "SELECT storage_key, uploaded_by FROM public.media_files"
        ).fetchone()
        links = connection.execute(
            "SELECT count(*) AS n FROM public.question_knowledge_links WHERE question_id = %s",
            (question_id,),
        ).fetchone()["n"]
    assert job["status"] == "queued"
    assert job["item"] == "queued"
    assert job["teacher_id"] == records["teacher_a"]
    assert job["book_id"] == kid("sciencebook")
    assert owner["created_by"] == records["teacher_a"]
    assert media_row["storage_key"] == relative
    assert media_row["uploaded_by"] == records["teacher_a"]
    assert links == 0
    assert digest(database, "public.knowledge_nodes", POINT_A) == point_digest
    assert digest(database, "public.questions", bystander) == bystander_digest
    counts = library_counts(database)
    assert counts["questions"] == before["questions"] + 1
    assert counts["jobs"] == before["jobs"] + 1
    assert counts["media"] == before["media"] + 1
    assert counts["points"] == before["points"]
    assert counts["links"] == before["links"]
    assert counts["sessions"] == before["sessions"]
    rollback = json.loads((audit / f"{committed['operationId']}.rollback.json").read_text())
    assert rollback["persisted"] is True
    assert rollback["mediaFilesCreated"] == [relative]
    lines = [
        json.loads(line)
        for line in (audit / "audit.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert [line["result"] for line in lines] == ["pending", "committed"]
    assert lines[-1]["backupArchive"].endswith(".tar.gz")
    assert "backupDatabase" not in lines[-1]
    assert lines[-1]["replayed"] is False
    assert lines[-1]["planSha256"] == hashlib.sha256(package.read_bytes()).hexdigest()
    assert (
        lines[-1]["fingerprints"]["protectedQuestions"]["before"]
        == lines[-1]["fingerprints"]["protectedQuestions"]["after"]
    )
    blob = applied_output.out + applied_output.err
    blob += (audit / "audit.jsonl").read_text(encoding="utf-8")
    blob += (audit / f"{committed['operationId']}.rollback.json").read_text(encoding="utf-8")
    quiet(blob)
    assert_quiet(blob, database)


def test_import_replays_same_package_and_conflicts_on_different_content(
    database, records, settings, monkeypatch, capsys, tmp_path
):
    package = tmp_path / "包.zip"
    document = science_zip(package)
    media = tmp_path / "media"
    media.mkdir()
    (media / "keep.txt").write_bytes(b"existing-media")
    audit = tmp_path / "audit"
    audit.mkdir()
    receipt = backup_receipt(tmp_path / "split")
    args = [
        "import",
        str(package),
        "--book",
        str(kid("sciencebook")),
        "--login",
        "fixture.teacher.a",
        "--apply",
        "--backup",
        str(receipt),
        "--audit-dir",
        str(audit),
    ]
    first, first_output = invoke_write(monkeypatch, database, capsys, args, media_root=media)
    assert first == 0, first_output.err
    first_report = json.loads(first_output.out)
    relative, payload = media_key(package, records["teacher_a"])
    before = library_counts(database)
    again, again_output = invoke_write(monkeypatch, database, capsys, args, media_root=media)
    replay = json.loads(again_output.out)
    assert again == 0, again_output.err
    assert replay["replayed"] is True
    assert replay["createdQuestionCount"] == 0
    assert replay["createdMediaCount"] == 0
    assert replay["mediaFilesCreated"] == []
    assert replay["jobId"] == first_report["jobId"]
    assert library_counts(database) == before
    assert file_map(media)[relative] == payload
    assert file_map(media)["keep.txt"] == b"existing-media"

    changed = tmp_path / "changed.zip"
    science_zip(changed, explanation="另一份解析", package_id=document["packageId"])
    other = media_key(changed, records["teacher_a"])[0]
    assert other != relative
    conflict, conflict_output = invoke_write(
        monkeypatch,
        database,
        capsys,
        [
            "import",
            str(changed),
            "--book",
            str(kid("sciencebook")),
            "--login",
            "fixture.teacher.a",
            "--apply",
            "--backup",
            str(receipt),
            "--audit-dir",
            str(audit),
        ],
        media_root=media,
    )
    assert conflict == 1
    assert json.loads(conflict_output.out)["code"] == "IMPORT_PACKAGE_CONFLICT"
    assert library_counts(database) == before
    assert content_of(database, first_report["questions"][0]["id"])["explanation"] == EXPLANATION
    assert file_map(media) == {"keep.txt": b"existing-media", relative: payload}
    assert not (media / other).exists()
    quiet(conflict_output.out + conflict_output.err)


def test_import_failure_removes_only_proven_files(
    database, records, settings, monkeypatch, capsys, tmp_path
):
    package = tmp_path / "包.zip"
    science_zip(package)
    media = tmp_path / "media"
    media.mkdir()
    (media / "keep.txt").write_bytes(b"existing-media")
    relative, _payload = media_key(package, records["teacher_a"])
    existing = media / relative
    existing.parent.mkdir(parents=True)
    existing.write_bytes(b"already-here")
    before = library_counts(database)
    code, output = invoke_write(
        monkeypatch,
        database,
        capsys,
        [
            "import",
            str(package),
            "--book",
            str(kid("sciencebook")),
            "--login",
            "fixture.teacher.a",
        ],
        media_root=media,
    )
    assert code == 1
    assert json.loads(output.out)["code"] == "DEPENDENCY_UNAVAILABLE"
    assert existing.read_bytes() == b"already-here"
    assert file_map(media) == {"keep.txt": b"existing-media", relative: b"already-here"}
    assert library_counts(database) == before
    existing.unlink()

    fresh = tmp_path / "fresh.zip"
    science_zip(fresh)
    fresh_key, _payload = media_key(fresh, records["teacher_a"])
    real = QuestionImportJobService.create

    def boom(self, raw, csrf, fileobj, book_id):
        real(self, raw, csrf, fileobj, book_id)
        (media / "stranger.bin").write_bytes(b"not-ours")
        raise ApiError("DEPENDENCY_UNAVAILABLE")

    monkeypatch.setattr(QuestionImportJobService, "create", boom)
    audit = tmp_path / "audit"
    audit.mkdir()
    failed, failed_output = invoke_write(
        monkeypatch,
        database,
        capsys,
        [
            "import",
            str(fresh),
            "--book",
            str(kid("sciencebook")),
            "--login",
            "fixture.teacher.a",
            "--apply",
            "--backup",
            str(archive_receipt(tmp_path / "gate")),
            "--audit-dir",
            str(audit),
        ],
        media_root=media,
    )
    assert failed == 1
    assert json.loads(failed_output.out)["code"] == "DEPENDENCY_UNAVAILABLE"
    assert not (media / fresh_key).exists()
    assert (media / "stranger.bin").read_bytes() == b"not-ours"
    assert (media / "keep.txt").read_bytes() == b"existing-media"
    assert library_counts(database) == before
    assert "committed" not in (audit / "audit.jsonl").read_text(encoding="utf-8")
    monkeypatch.setattr(QuestionImportJobService, "create", real)

    wrong, wrong_output = invoke_write(
        monkeypatch,
        database,
        capsys,
        [
            "import",
            str(fresh),
            "--book",
            str(kid("mathbook")),
            "--login",
            "fixture.teacher.a",
        ],
        media_root=media,
    )
    assert wrong == 1
    assert json.loads(wrong_output.out)["code"] == "INVALID_IMPORT_PACKAGE"
    assert not (media / fresh_key).exists()
    assert library_counts(database) == before

    student, student_output = invoke_write(
        monkeypatch,
        database,
        capsys,
        [
            "import",
            str(fresh),
            "--book",
            str(kid("sciencebook")),
            "--login",
            "fixture.student",
        ],
        media_root=media,
    )
    assert student == 1
    assert json.loads(student_output.out)["code"] == "FORBIDDEN"
    assert library_counts(database) == before

    missing, missing_output = invoke_write(
        monkeypatch,
        database,
        capsys,
        [
            "import",
            str(fresh),
            "--book",
            str(kid("sciencebook")),
            "--login",
            "fixture.teacher.a",
            "--apply",
            "--audit-dir",
            str(audit),
        ],
        media_root=media,
    )
    assert missing == 1
    assert json.loads(missing_output.out)["code"] == "BACKUP_REQUIRED"
    stale, stale_output = invoke_write(
        monkeypatch,
        database,
        capsys,
        [
            "import",
            str(fresh),
            "--book",
            str(kid("sciencebook")),
            "--login",
            "fixture.teacher.a",
            "--apply",
            "--backup",
            str(archive_receipt(tmp_path / "old", age=timedelta(hours=13))),
            "--audit-dir",
            str(audit),
        ],
        media_root=media,
    )
    assert stale == 1
    assert json.loads(stale_output.out)["code"] == "BACKUP_STALE"
    assert library_counts(database) == before
    assert (media / "keep.txt").read_bytes() == b"existing-media"
    assert (media / "stranger.bin").read_bytes() == b"not-ours"


def test_import_refuses_a_bad_book_or_missing_package_without_a_database(monkeypatch, capsys):
    monkeypatch.setattr(
        sys,
        "argv",
        ["qj-ops", "import", "missing.zip", "--book", "not-a-uuid", "--login", "fixture.teacher.a"],
    )
    assert ops_cli.main() == 1
    assert "UUID" in capsys.readouterr().err
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "qj-ops",
            "import",
            "/tmp/qingjuan-missing-package.zip",
            "--book",
            str(uuid4()),
            "--login",
            "fixture.teacher.a",
        ],
    )
    assert ops_cli.main() == 1
    assert json.loads(capsys.readouterr().out)["code"] == "PACKAGE_FILE_UNREADABLE"
