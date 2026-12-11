"""Reconcile the reviewed legacy batch only in a disposable database/media directory."""

from __future__ import annotations

import copy
import hashlib
import importlib
import json
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pytest

from app.modules.question_imports.package import parse_package

from .knowledge_support import POINT_A, POINT_B, seed_knowledge
from .question_support import image_bytes, stored_files
from .roster_support import request_write
from .support import database_manager, seed_records, verification_database
from .test_foundation_api import API, bootstrap, headers, login

ROOT = Path(__file__).resolve().parents[2]
REVIEWED = ROOT / "import-packages/grade5-science-a3-independent-v2"
BUSINESS_TABLES = (
    "users",
    "classes",
    "class_members",
    "media_files",
    "questions",
    "papers",
    "paper_items",
    "tasks",
    "task_students",
    "answer_records",
)


@pytest.fixture
def database():
    # The importer replays a pre-005 batch. Admin is granted after 014 is applied.
    with verification_database(through="004_task_timing") as isolated:
        yield isolated


@pytest.fixture
def records(database):
    return seed_records(database, knowledge=False)


@pytest.fixture
def legacy_tools(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "tools/exam_import"))
    return (
        importlib.import_module("import_local"),
        importlib.import_module("build_upload_package"),
        importlib.import_module("register_legacy_import"),
    )


def snapshot(database, *, receipts=False):
    database.require_disposable()
    with database.connect() as connection:
        return {
            table: connection.execute(f"SELECT * FROM public.{table} ORDER BY id").fetchall()
            for table in (*BUSINESS_TABLES, *(["question_imports"] if receipts else []))
        }


def counts(database):
    rows = snapshot(database, receipts=True)
    return {key: len(rows[key]) for key in ("questions", "media_files", "question_imports")}


@pytest.fixture
def legacy_batch(database, settings, app, client, tmp_path, legacy_tools):
    """Run the existing 37/40 importer against fictional teacher_a, never the main DB."""
    database.require_disposable()
    importer, builder, registration = legacy_tools
    receipt_path = tmp_path / "trusted-local-receipt.json"
    result = importer.run_import(
        app.state.db,
        settings.media_root,
        REVIEWED,
        "fixture.teacher.a",
        apply=True,
        report=receipt_path,
    )
    assert result["status"] == "imported"
    assert result["newQuestionCount"] == 37 and result["newMediaCount"] == 40
    assert counts(database) == {"questions": 37, "media_files": 40, "question_imports": 0}
    document, assets = builder.from_reviewed_legacy(REVIEWED, result["batchId"])
    zip_path = tmp_path / "legacy-upload.zip"
    info = builder.write_zip(zip_path, document, assets)
    assert info["questionCount"] == 37 and info["mediaCount"] == 40
    # Reproduce a real pre-005 import, then migrate while preserving the immutable
    # success payload and the original name backup. IDs are synthetic test points.
    database_manager().migrate(database.name)
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.users SET is_admin=true WHERE login_name='fixture.teacher.a'"
        )
        teacher = connection.execute(
            "SELECT id FROM public.users WHERE login_name='fixture.teacher.a'"
        ).fetchone()["id"]
        seed_knowledge(connection, teacher)
        for question in connection.execute("SELECT id FROM public.questions").fetchall():
            for point in (POINT_A, POINT_B):
                connection.execute(
                    "INSERT INTO public.question_knowledge_links(question_id,point_id,created_by) VALUES(%s,%s,%s)",
                    (question["id"], point, teacher),
                )
    return {
        "db": app.state.db,
        "settings": settings,
        "importer": importer,
        "builder": builder,
        "registration": registration,
        "receipt_path": receipt_path,
        "zip_path": zip_path,
        "document": document,
        "assets": assets,
        "result": result,
    }


def register(batch, *, apply=True, receipt_path=None, zip_path=None):
    with (
        (zip_path or batch["zip_path"]).open("rb") as source,
        parse_package(source) as package,
        batch["db"].transaction() as connection,
    ):
        return batch["registration"].register(
            connection,
            batch["settings"].media_root,
            REVIEWED,
            receipt_path or batch["receipt_path"],
            package,
            "fixture.teacher.a",
            apply=apply,
        )


def expected_items(batch):
    return [
        {
            "importKey": item["importKey"],
            "sourceNumber": str(item["sourceNumber"]),
            "questionId": item["questionId"],
        }
        for item in batch["result"]["questions"]
    ]


def upload(client, zip_path):
    with zip_path.open("rb") as source:
        return client.post(
            API + "/teacher/questions/import",
            headers=headers(bootstrap(client)["csrfToken"]),
            files={"file": ("已审核旧批次.zip", source, "application/zip")},
        )


def test_upload_builder_preserves_reviewed_source_and_is_reproducible(legacy_tools, tmp_path):
    _, builder, _ = legacy_tools
    paths = [REVIEWED / name for name in ("questions.json", "manifest.json")]
    original_hashes = {path: hashlib.sha256(path.read_bytes()).digest() for path in paths}
    document, assets = builder.from_reviewed_legacy(REVIEWED, str(uuid4()))
    source = json.loads((REVIEWED / "questions.json").read_text())
    assert len(document["questions"]) == 37 and len(assets) == 40
    assert [item["sourceNumber"] for item in document["questions"]] == [
        str(item["sourceNumber"]) for item in source["questions"]
    ]
    assert all(data == (REVIEWED / name).read_bytes() for name, data in assets.items())
    first, second = tmp_path / "first.zip", tmp_path / "second.zip"
    first_info = builder.write_zip(first, document, assets)
    second_info = builder.write_zip(second, document, assets)
    assert first_info == second_info and first.read_bytes() == second.read_bytes()
    with parse_package(BytesIO(first.read_bytes())) as package:
        assert len(package.media) == 40 and len(package.questions) == 37
    assert {path: hashlib.sha256(path.read_bytes()).digest() for path in paths} == original_hashes


def test_legacy_registration_only_appends_receipt_and_repeats_without_writes(
    legacy_batch, database, settings
):
    batch = legacy_batch
    before = snapshot(database)
    before_files = stored_files(settings.media_root)
    dry_run = register(batch, apply=False)
    assert dry_run["registered"] is False and dry_run["inserted"] is False
    assert counts(database)["question_imports"] == 0
    first = register(batch)
    assert first["registered"] and first["inserted"]
    assert first["receipt"]["replayed"]
    assert first["receipt"]["items"] == expected_items(batch)
    assert first["receipt"]["createdQuestionCount"] == 0
    assert first["receipt"]["createdMediaCount"] == 0
    assert snapshot(database) == before
    complete = snapshot(database, receipts=True)
    again = register(batch)
    assert again["registered"] and not again["inserted"]
    assert again["receipt"] == first["receipt"]
    assert snapshot(database, receipts=True) == complete
    assert stored_files(settings.media_root) == before_files


def test_registered_legacy_zip_http_replay_uses_original_question_and_media_ids(
    legacy_batch, client, database, settings
):
    batch = legacy_batch
    register(batch)
    before = snapshot(database, receipts=True)
    before_files = stored_files(settings.media_root)
    login(client)
    response = upload(client, batch["zip_path"])
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["replayed"] and result["items"] == expected_items(batch)
    assert result["createdQuestionCount"] == result["createdMediaCount"] == 0
    assert result["questionCount"] == 37 and result["mediaCount"] == 40
    assert snapshot(database, receipts=True) == before
    assert stored_files(settings.media_root) == before_files
    for media in batch["result"]["media"]:
        response = client.get(API + f"/media/{media['mediaId']}/content")
        assert response.status_code == 200
        assert response.content == (REVIEWED / media["assetPath"]).read_bytes()


def test_legacy_replay_and_registration_survive_later_question_edit_and_archive(
    legacy_batch, client, database, settings
):
    batch = legacy_batch
    original = register(batch)
    login(client)
    question_id = batch["result"]["questions"][0]["questionId"]
    detail = client.get(API + "/teacher/questions/" + question_id).json()
    payload = {
        "content": {
            key: value
            for key, value in detail["content"].items()
            if key not in {"knowledgeTags", "knowledgeGroups"}
        },
        "defaultScore": 7,
        "expectedUpdatedAt": detail["updatedAt"],
    }
    payload["content"]["stem"][0]["text"] = "教师登记回执后正常修改题干。"
    changed = request_write(client, "PUT", "/teacher/questions/" + question_id, payload)
    assert changed.status_code == 200, changed.text
    archived = request_write(
        client,
        "PATCH",
        "/teacher/questions/" + question_id + "/status",
        {"status": "archived", "expectedUpdatedAt": changed.json()["updatedAt"]},
    )
    assert archived.status_code == 200, archived.text
    before, before_files = snapshot(database, receipts=True), stored_files(settings.media_root)
    again = register(batch)
    assert not again["inserted"] and again["receipt"] == original["receipt"]
    replay = upload(client, batch["zip_path"])
    assert replay.status_code == 200, replay.text
    assert replay.json()["items"] == expected_items(batch)
    assert replay.json()["createdQuestionCount"] == replay.json()["createdMediaCount"] == 0
    assert snapshot(database, receipts=True) == before
    assert stored_files(settings.media_root) == before_files
    current = client.get(API + "/teacher/questions/" + question_id).json()
    assert current["status"] == "archived"
    assert current["content"]["stem"][0]["text"] == "教师登记回执后正常修改题干。"
    assert current["defaultScore"] == 7


@pytest.mark.parametrize("mutation", ["teacher", "question_id", "media_hash"])
def test_mismatched_trusted_legacy_receipt_is_rejected_without_database_writes(
    legacy_batch, database, settings, tmp_path, mutation
):
    batch = legacy_batch
    trusted = json.loads(batch["receipt_path"].read_text())
    if mutation == "teacher":
        trusted["teacher"]["id"] = str(uuid4())
    elif mutation == "question_id":
        trusted["questions"][0]["questionId"] = str(uuid4())
    else:
        trusted["media"][0]["sha256"] = "0" * 64
    forged = tmp_path / "mismatched-private-receipt.json"
    forged.write_text(json.dumps(trusted))
    before, before_files = snapshot(database, receipts=True), stored_files(settings.media_root)
    with pytest.raises(batch["importer"].LocalImportError) as failure:
        register(batch, receipt_path=forged)
    assert failure.value.code == "RECEIPT_MISMATCH"
    assert snapshot(database, receipts=True) == before
    assert stored_files(settings.media_root) == before_files


@pytest.mark.parametrize("mutation", ["package_id", "question", "image_bytes"])
def test_mismatched_legacy_zip_is_rejected_without_database_writes(
    legacy_batch, database, settings, tmp_path, mutation
):
    batch = legacy_batch
    document, assets = copy.deepcopy(batch["document"]), dict(batch["assets"])
    if mutation == "package_id":
        document["packageId"] = str(uuid4())
    elif mutation == "question":
        document["questions"][0]["request"]["content"]["rubric"] = "与审核批次不一致的评分说明"
    else:
        assets[next(iter(assets))] = image_bytes()
    changed = tmp_path / "mismatched-package.zip"
    batch["builder"].write_zip(changed, document, assets)
    before, before_files = snapshot(database, receipts=True), stored_files(settings.media_root)
    with pytest.raises(batch["importer"].LocalImportError) as failure:
        register(batch, zip_path=changed)
    assert failure.value.code == "PACKAGE_MISMATCH"
    assert snapshot(database, receipts=True) == before
    assert stored_files(settings.media_root) == before_files
