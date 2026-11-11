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
from app.modules.questions import repository
from app.modules.questions.content import to_database, to_public
from app.modules.questions.schemas import QuestionCreateRequest
from tests.question_support import question_payload
from tests.support import ORIGIN, seed_records, verification_database
from tests.test_foundation_api import API, login

PACKAGE = ROOT / "import-packages/grade5-science-a3-independent-v2"


@pytest.fixture(scope="session")
def isolated_database():
    with verification_database() as database:
        yield database


@pytest.fixture
def environment(isolated_database, tmp_path):
    records = seed_records(isolated_database)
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


def test_dry_run_has_no_business_or_file_writes(environment):
    database, settings, _ = environment
    before = snapshot(database)
    result = run(environment)
    assert result["status"] == "planned"
    assert len(result["questions"]) == 37 and len(result["media"]) == 40
    assert snapshot(database) == before
    assert not settings.media_root.exists()


def test_apply_round_trip_api_original_bytes_and_idempotence(environment):
    database, settings, records = environment
    model = QuestionCreateRequest.model_validate(question_payload(defaultScore=2))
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
        assert to_public(record) == expected_questions[str(record["id"])]
        assert record["default_score"] == 2
        assert record["created_by"] == records["teacher_a"]

    with TestClient(create_app(settings), base_url=ORIGIN) as client:
        login(client)
        listing = client.get(API + "/teacher/questions", params={"pageSize": 100})
        assert listing.status_code == 200 and listing.json()["total"] == 38
        for question_id, expected in expected_questions.items():
            response = client.get(API + f"/teacher/questions/{question_id}")
            assert response.status_code == 200
            assert response.json()["content"] == expected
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
    assert snapshot(database) == rows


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
