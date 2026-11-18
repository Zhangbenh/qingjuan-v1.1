"""Exercise the explicit importer only against a disposable PostgreSQL database."""

from __future__ import annotations

import copy
import json
import sys
from contextlib import contextmanager
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import import_local as importer
from app.config import Settings
from app.db import Database
from app.main import create_app
from app.modules.question_imports.legacy import QuestionCreateRequest
from app.modules.questions import repository
from app.modules.questions.content import to_database, to_public
from tests.knowledge_support import POINT_A, POINT_B, seed_knowledge
from tests.question_support import question_payload
from tests.support import ORIGIN, database_manager, seed_records, verification_database
from tests.test_foundation_api import API, login

PACKAGE = ROOT / "import-packages/grade5-science-a3-independent-v2"


@pytest.fixture
def isolated_database():
    # This maintenance tool reproduces the historical, pre-directory import.
    # A fresh database per example lets the API round-trip upgrade independently.
    with verification_database(through="004_task_timing") as database:
        yield database


@pytest.fixture
def environment(isolated_database, tmp_path):
    records = seed_records(isolated_database, knowledge=False)
    settings = Settings(db_dsn=isolated_database.app_dsn, media_root=tmp_path / "media")
    database = Database(settings)
    database.pool.open(wait=False)
    try:
        yield database, settings, records
    finally:
        database.pool.close()


def run(environment, *, apply=False, login_name="fixture.teacher.a"):
    database, settings, _ = environment
    return importer.run_import(
        database, settings.media_root, PACKAGE, login_name, apply=apply
    )


def snapshot(database):
    with database.transaction() as connection:
        return {
            table: connection.execute(
                f"SELECT * FROM public.{table} ORDER BY id"
            ).fetchall()
            for table in ("questions", "media_files", "papers")
        }


def legacy_content(content):
    """Compare every legacy field while excluding newly derived read-only fields."""
    return {
        key: value
        for key, value in content.items()
        if key not in {"knowledgePointIds", "knowledgeGroups"}
    }


def catalog_snapshot(database):
    with database.transaction() as connection:
        return {
            "nodes": connection.execute(
                "SELECT * FROM public.knowledge_nodes ORDER BY id"
            ).fetchall(),
            "links": connection.execute(
                "SELECT * FROM public.question_knowledge_links ORDER BY question_id,point_id"
            ).fetchall(),
        }


def test_dry_run_has_no_business_or_file_writes(environment):
    database, settings, _ = environment
    before = snapshot(database)
    result = run(environment)
    assert result["status"] == "planned"
    assert len(result["questions"]) == 37 and len(result["media"]) == 40
    assert snapshot(database) == before
    assert not settings.media_root.exists()


def test_apply_round_trip_api_original_bytes_and_idempotence(
    environment, isolated_database
):
    database, settings, records = environment
    payload = question_payload(defaultScore=2)
    payload["content"].pop("knowledgePointIds")
    payload["content"]["knowledgeTags"] = ["既有虚构标签"]
    model = QuestionCreateRequest.model_validate(payload)
    with database.transaction() as connection:
        existing = repository.create_question(
            connection,
            to_database(model.content.model_dump(mode="json")),
            model.defaultScore,
            records["teacher_a"],
        )
    result = run(environment, apply=True)
    assert result["status"] == "imported"
    assert result["newQuestionCount"] == 37 and result["newMediaCount"] == 40
    rows = snapshot(database)
    assert len(rows["questions"]) == 38 and len(rows["media_files"]) == 40
    assert rows["papers"] == []
    assert next(q for q in rows["questions"] if q["id"] == existing["id"]) == existing

    original = json.loads((PACKAGE / "questions.json").read_text())
    media_ids = {m["assetPath"]: m["mediaId"] for m in result["media"]}
    expected_questions = {}
    for source, mapping in zip(original["questions"], result["questions"], strict=True):
        assert source["importKey"] == mapping["importKey"]
        assert source["sourceNumber"] == mapping["sourceNumber"]
        expected = copy.deepcopy(source["request"]["content"])
        for group in [expected["stem"], *(o["content"] for o in expected["options"])]:
            for block in group:
                if block["type"] == "image":
                    block["mediaId"] = media_ids[block.pop("assetPath")]
        expected_questions[mapping["questionId"]] = expected
    for record in rows["questions"]:
        if record["id"] == existing["id"]:
            continue
        assert (
            legacy_content(to_public(record)) == expected_questions[str(record["id"])]
        )
        assert record["default_score"] == 2
        assert record["created_by"] == records["teacher_a"]

    # Upgrade the actual imported records before using today's API. Synthetic
    # point IDs prove the contract without treating fixtures as textbook facts.
    database_manager().migrate(isolated_database.name)
    with isolated_database.connect() as connection:
        seed_knowledge(connection, records["teacher_a"])
        for question in connection.execute(
            "SELECT id FROM public.questions"
        ).fetchall():
            for point in (POINT_A, POINT_B):
                connection.execute(
                    "INSERT INTO public.question_knowledge_links(question_id,point_id,created_by) "
                    "VALUES(%s,%s,%s)",
                    (question["id"], point, records["teacher_a"]),
                )
    migrated_rows = snapshot(database)
    assert migrated_rows["media_files"] == rows["media_files"]
    assert migrated_rows["papers"] == rows["papers"]
    # 007 adds nullable recognition/confirmation metadata without fabricating
    # provenance for old questions. Keep every old-column comparison intact.
    recognition_columns = {
        "recognition_job_id",
        "source_item_key",
        "confirmed_by",
        "confirmed_at",
    }
    assert all(
        all(row[column] is None for column in recognition_columns)
        for row in migrated_rows["questions"]
    )
    assert set(migrated_rows["questions"][0]) == (
        set(rows["questions"][0]) | recognition_columns
    )
    assert [
        {
            key: value
            for key, value in row.items()
            if key != "updated_at" and key not in recognition_columns
        }
        for row in migrated_rows["questions"]
    ] == [
        {key: value for key, value in row.items() if key != "updated_at"}
        for row in rows["questions"]
    ]
    catalog = catalog_snapshot(database)
    assert len(catalog["nodes"]) == 10 and len(catalog["links"]) == 76

    with TestClient(create_app(settings), base_url=ORIGIN) as client:
        login(client)
        listing = client.get(API + "/teacher/questions", params={"pageSize": 100})
        assert listing.status_code == 200 and listing.json()["total"] == 38
        for question_id, expected in expected_questions.items():
            response = client.get(API + f"/teacher/questions/{question_id}")
            assert response.status_code == 200
            content = response.json()["content"]
            assert {
                key: value
                for key, value in content.items()
                if key not in {"knowledgePointIds", "knowledgeGroups", "knowledgeTags"}
            } == {
                key: value for key, value in expected.items() if key != "knowledgeTags"
            }
            assert content["knowledgePointIds"] == sorted([str(POINT_A), str(POINT_B)])
            assert content["knowledgeTags"][:3] == [
                "五年级上册",
                "验证单元",
                "第1课验证课",
            ]
            assert len(content["knowledgeTags"]) == 5
            assert set(content["knowledgeTags"][3:]) == {"观察", "控制变量"}
            assert all(
                "/" not in tag and not any(character.isspace() for character in tag)
                for tag in content["knowledgeTags"]
            )
            assert {
                key: len(value) for key, value in content["knowledgeGroups"].items()
            } == {"books": 1, "units": 1, "lessons": 1, "points": 2}
        for media in result["media"]:
            response = client.get(API + f"/media/{media['mediaId']}/content")
            assert response.status_code == 200
            assert response.content == (PACKAGE / media["assetPath"]).read_bytes()
            assert response.headers["cache-control"] == "private, no-store"
    with TestClient(create_app(settings), base_url=ORIGIN) as client:
        login(client, "fixture.teacher.b")
        assert (
            client.get(
                API + f"/teacher/questions/{result['questions'][0]['questionId']}"
            ).status_code
            == 404
        )
        assert (
            client.get(
                API + f"/media/{result['media'][0]['mediaId']}/content"
            ).status_code
            == 404
        )
    repeated = run(environment, apply=True)
    assert repeated["status"] == "already_imported"
    assert repeated["newQuestionCount"] == repeated["newMediaCount"] == 0
    assert repeated["questions"] == result["questions"]
    assert snapshot(database) == migrated_rows
    assert catalog_snapshot(database) == catalog


def test_failure_rolls_back_entire_batch_and_reuses_verified_files(
    environment, monkeypatch
):
    database, settings, _ = environment
    original = importer.insert_question
    calls = 0

    def fail_on_second(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("synthetic failure")
        return original(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(importer, "insert_question", fail_on_second)
        with pytest.raises(importer.LocalImportError):
            run(environment, apply=True)
    assert snapshot(database) == {"questions": [], "media_files": [], "papers": []}
    files_before = {
        p: p.read_bytes() for p in settings.media_root.rglob("*") if p.is_file()
    }
    result = run(environment, apply=True)
    assert result["status"] == "imported"
    assert all(path.read_bytes() == content for path, content in files_before.items())
    assert sum(p.is_file() for p in settings.media_root.rglob("*")) == 40


def test_lost_commit_acknowledgement_is_reconciled_without_duplicates(
    environment, monkeypatch
):
    database, _, _ = environment
    transaction = database.transaction

    @contextmanager
    def lost_ack():
        with transaction() as connection:
            before = connection.execute(
                "SELECT count(*) AS n FROM public.questions"
            ).fetchone()["n"]
            yield connection
            after = connection.execute(
                "SELECT count(*) AS n FROM public.questions"
            ).fetchone()["n"]
        if after > before:
            raise psycopg.OperationalError("synthetic lost COMMIT acknowledgement")

    with monkeypatch.context() as patch:
        patch.setattr(database, "transaction", lost_ack)
        with pytest.raises(importer.LocalImportError):
            run(environment, apply=True)
    assert len(snapshot(database)["questions"]) == 37
    result = run(environment)
    assert result["status"] == "already_imported"
    assert len(snapshot(database)["questions"]) == 37


def test_existing_batch_content_conflict_does_not_overwrite(environment):
    database, _, _ = environment
    result = run(environment, apply=True)
    with database.transaction() as connection:
        connection.execute(
            "UPDATE public.questions SET rubric='教师后续修改' WHERE id=%s",
            (result["questions"][0]["questionId"],),
        )
    before = snapshot(database)
    with pytest.raises(importer.LocalImportError):
        run(environment, apply=True)
    assert snapshot(database) == before


def test_partial_batch_is_refused_without_filling_or_overwriting(environment):
    database, _, _ = environment
    result = run(environment, apply=True)
    with database.transaction() as connection:
        connection.execute(
            "DELETE FROM public.questions WHERE id=%s",
            (result["questions"][0]["questionId"],),
        )
    before = snapshot(database)
    with pytest.raises(importer.LocalImportError):
        run(environment, apply=True)
    assert snapshot(database) == before


def test_different_bytes_at_planned_media_path_are_never_overwritten(environment):
    database, settings, _ = environment
    planned = run(environment)
    path = settings.media_root / planned["media"][0]["storageKey"]
    path.parent.mkdir(parents=True)
    path.write_bytes(b"existing unrelated bytes")
    with pytest.raises(importer.LocalImportError):
        run(environment, apply=True)
    assert path.read_bytes() == b"existing unrelated bytes"
    assert snapshot(database) == {"questions": [], "media_files": [], "papers": []}


def test_disabled_teacher_cannot_receive_import(environment):
    database, settings, records = environment
    with database.transaction() as connection:
        connection.execute(
            "UPDATE public.users SET status='disabled' WHERE id=%s",
            (records["teacher_a"],),
        )
    with pytest.raises(importer.LocalImportError):
        run(environment, apply=True)
    assert snapshot(database) == {"questions": [], "media_files": [], "papers": []}
    assert not settings.media_root.exists()


@pytest.mark.parametrize("login_name", ["fixture.student", "missing.teacher"])
def test_only_existing_active_teacher_is_accepted(environment, login_name):
    database, settings, _ = environment
    with pytest.raises(importer.LocalImportError):
        run(environment, apply=True, login_name=login_name)
    assert snapshot(database) == {"questions": [], "media_files": [], "papers": []}
    assert not settings.media_root.exists()
