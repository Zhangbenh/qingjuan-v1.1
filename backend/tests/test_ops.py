"""Read-only qj-ops commands and the operator identity prototype.

Identity writes run only against the disposable verification database.
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict

from app.db import Database
from app.errors import ApiError
from app.modules.knowledge.schemas import NodeCreate
from app.modules.knowledge.service import KnowledgeService
from app.modules.question_import_jobs.repository import insert_item, insert_job, set_item, set_job
from app.modules.questions.content import to_database, writable
from app.modules.questions.drafts import DraftQuestionUpdateRequest, QuestionCreateCommand
from app.modules.questions.repository import create_draft
from app.modules.questions.schemas import QuestionStatusRequest
from app.modules.questions.service import QuestionService
from app.ops import cli as ops_cli
from app.ops.identity import OperatorIdentity, service_transaction
from app.ops.reports import combine_fingerprints

from .knowledge_support import MATH_POINT, POINT_A, kid

EMPTY_FINGERPRINT = hashlib.sha256(b"").hexdigest()


@contextmanager
def app_db(settings):
    database = Database(settings)
    database.pool.open(wait=False)
    try:
        yield database
    finally:
        database.pool.close()


def library_counts(database):
    with database.connect() as connection:
        return connection.execute(
            """SELECT
                 (SELECT count(*) FROM public.questions) AS questions,
                 (SELECT count(*) FROM public.knowledge_nodes WHERE node_type='point') AS points,
                 (SELECT count(*) FROM public.question_knowledge_links) AS links,
                 (SELECT count(*) FROM public.question_import_jobs) AS jobs,
                 (SELECT count(*) FROM auth.sessions) AS sessions,
                 (SELECT count(*) FROM public.media_files) AS media"""
        ).fetchone()


def assert_hidden(text, database):
    password = conninfo_to_dict(database.app_dsn)["password"]
    assert password not in text
    assert database.app_dsn not in text
    assert "password_hash" not in text


def invoke(monkeypatch, database, capsys, args):
    database.require_disposable()
    monkeypatch.setenv("QINGJUAN_DATABASE_URL", database.app_dsn)
    monkeypatch.setattr(sys, "argv", ["qj-ops", *args])
    code = ops_cli.main()
    return code, capsys.readouterr()


def judge_content(text):
    return to_database(
        {
            "questionType": "judge",
            "subject": "科学",
            "stem": [{"type": "text", "text": text}],
            "options": [],
            "blankCount": 0,
            "referenceAnswer": "true",
            "rubric": "按参考答案评分。",
            "knowledgeTags": [],
        }
    )


def seed_review_job(settings, teacher_id):
    observed = SimpleNamespace(import_key="observed", source_number="1")
    failed = SimpleNamespace(import_key="failed", source_number="2")
    package = SimpleNamespace(
        package_id=uuid4(),
        content_hash="ab" * 32,
        media={},
        questions=[observed, failed],
    )
    with app_db(settings) as database, database.transaction() as connection:
        connection.execute("SELECT id FROM public.users WHERE id=%s FOR UPDATE", (teacher_id,))
        first = create_draft(
            connection, judge_content("观察实验时应保留记录。"), Decimal("2.00"), teacher_id
        )
        second = create_draft(connection, judge_content("=1+1"), Decimal("2.00"), teacher_id)
        job_id, run_id = uuid4(), uuid4()
        insert_job(
            connection,
            job_id,
            teacher_id,
            package,
            kid("sciencebook"),
            run_id,
            "fixture-model",
            "ops-test",
        )
        first_item = insert_item(connection, uuid4(), job_id, observed, first, run_id)
        second_item = insert_item(connection, uuid4(), job_id, failed, second, run_id)
        set_item(
            connection,
            first_item["id"],
            status="matched",
            suggestions_json=[
                {
                    "knowledgePointId": str(POINT_A),
                    "path": ["五年级上册", "验证单元", "第1课验证课", "观察"],
                    "reason": "直接考查观察。",
                    "evidence": "观察实验时应保留记录。",
                    "autoFillEligible": False,
                }
            ],
            warnings_json=["请核对观察记录。"],
            based_on_updated_at=datetime.now(UTC) - timedelta(days=1),
        )
        set_item(
            connection,
            second_item["id"],
            status="failed",
            suggestions_json=[],
            error_json={
                "code": "MATCHING_PROVIDER_UNAVAILABLE",
                "message": "匹配未完成，请手工选择知识点。",
            },
        )
        set_job(connection, job_id, status="partially_failed")
    return job_id


def exercise_services(auth, settings):
    from app.modules.question_import_jobs.service import QuestionImportJobService

    from .test_question_imports import bundle, zip_bytes

    jobs = QuestionImportJobService(auth, settings)
    document, assets = bundle(kinds=("judge",), images=False, version=3)
    created = jobs.create(
        "not-a-session",
        "not-a-csrf-token",
        BytesIO(zip_bytes(document, assets)),
        kid("sciencebook"),
    )
    question_id = created["job"]["items"][0]["questionId"]
    questions = QuestionService(auth)
    detail = questions.read("not-a-session", question_id)
    content = writable(detail["content"])
    content["knowledgePointIds"] = [str(POINT_A)]
    updated = questions.update(
        "not-a-session",
        "not-a-csrf-token",
        question_id,
        DraftQuestionUpdateRequest.model_validate(
            {
                "content": content,
                "defaultScore": Decimal("3.5"),
                "expectedUpdatedAt": detail["updatedAt"],
            }
        ),
    )
    confirmed = questions.change_status(
        "not-a-session",
        "not-a-csrf-token",
        question_id,
        QuestionStatusRequest.model_validate(
            {"status": "active", "expectedUpdatedAt": updated["updatedAt"]}
        ),
    )
    point = KnowledgeService(auth, settings.knowledge_maintainer_ids).write(
        "not-a-session",
        "not-a-csrf-token",
        NodeCreate.model_validate(
            {
                "nodeType": "point",
                "parentId": str(kid("sciencelesson")),
                "name": "适配验证点",
                "sortOrder": 9,
                "status": "active",
                "description": "只在临时测试库验证运维身份",
                "boundary": "",
                "sourceRefs": [],
                "contentScope": "textbook",
            }
        ),
    )
    return created, confirmed, point


def test_cli_does_not_reference_the_identity_adapter():
    text = ops_cli.__loader__.get_source(ops_cli.__name__)
    assert "OperatorIdentity" not in text
    assert "service_transaction" not in text


def test_connection_failure_does_not_print_the_database_url(monkeypatch, capsys):
    def explode():
        raise RuntimeError("postgresql://qingjuan_app:super-secret-password@db/qingjuan")

    monkeypatch.setattr(ops_cli.Settings, "from_env", explode)
    monkeypatch.setattr(sys, "argv", ["qj-ops", "baseline"])
    assert ops_cli.main() == 1
    captured = capsys.readouterr()
    assert "super-secret-password" not in captured.out + captured.err
    assert "postgresql://" not in captured.out + captured.err
    assert "只读查询失败" in captured.err


def test_readonly_transaction_rejects_writes(database, records, settings):
    database.require_disposable()
    before = library_counts(database)
    with app_db(settings) as opened, opened.readonly() as connection:
        flag = connection.execute("SHOW transaction_read_only").fetchone()
        assert flag["transaction_read_only"] == "on"
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            connection.execute("UPDATE public.knowledge_nodes SET sort_order=sort_order")
    assert library_counts(database) == before


def test_baseline_counts_and_stable_fingerprint(database, records, monkeypatch, capsys):
    code, output = invoke(monkeypatch, database, capsys, ["baseline"])
    assert code == 0, output.err
    report = json.loads(output.out)
    assert report["ok"] is True
    assert report["questions"] == {"active": 0, "archived": 0, "draft": 0, "total": 0}
    assert report["knowledgePoints"] == {"active": 4, "inactive": 0, "total": 4}
    assert report["knowledgeNodes"]["book"] == {"active": 2, "inactive": 0}
    assert report["knowledgeNodes"]["unit"] == {"active": 2, "inactive": 0}
    assert report["knowledgeNodes"]["lesson"] == {"active": 2, "inactive": 0}
    assert report["links"] == 0
    assert report["fingerprints"]["questions"] == EMPTY_FINGERPRINT
    assert report["fingerprints"]["links"] == EMPTY_FINGERPRINT
    assert report["fingerprints"]["library"] == combine_fingerprints(report["fingerprints"])
    again, second = invoke(monkeypatch, database, capsys, ["baseline"])
    assert again == 0
    assert json.loads(second.out)["fingerprints"] == report["fingerprints"]
    assert_hidden(output.out + output.err + second.out + second.err, database)
    assert library_counts(database)["questions"] == 0


def test_baseline_fingerprint_tracks_knowledge_edits(database, records, monkeypatch, capsys):
    first = json.loads(invoke(monkeypatch, database, capsys, ["baseline"])[1].out)
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.knowledge_nodes SET name='观察改' WHERE id=%s", (POINT_A,)
        )
    second = json.loads(invoke(monkeypatch, database, capsys, ["baseline"])[1].out)
    assert second["questions"] == first["questions"]
    assert second["links"] == first["links"]
    assert second["fingerprints"]["questions"] == first["fingerprints"]["questions"]
    assert second["fingerprints"]["knowledgeNodes"] != first["fingerprints"]["knowledgeNodes"]
    assert second["fingerprints"]["library"] != first["fingerprints"]["library"]


def test_pkg_validate_uses_server_rules_and_writes_nothing(
    database, records, monkeypatch, capsys, tmp_path
):
    from .test_question_imports import bundle, zip_bytes

    document, assets = bundle(kinds=("judge",), images=False, version=3)
    package = tmp_path / "包.zip"
    package.write_bytes(zip_bytes(document, assets))
    before = library_counts(database)
    code, output = invoke(
        monkeypatch,
        database,
        capsys,
        ["pkg", "validate", str(package), "--book", str(kid("sciencebook"))],
    )
    report = json.loads(output.out)
    assert code == 0, output.err
    assert report["ok"] is True
    assert report["version"] == 3
    assert report["questionCount"] == 1
    assert report["mediaCount"] == 0
    assert report["book"]["subject"] == "科学"
    assert report["mediaIdsPersisted"] is False
    mismatch, rejected = invoke(
        monkeypatch,
        database,
        capsys,
        ["pkg", "validate", str(package), "--book", str(kid("mathbook"))],
    )
    failure = json.loads(rejected.out)
    assert mismatch == 1
    assert failure["ok"] is False
    assert failure["code"] == "INVALID_IMPORT_PACKAGE"
    assert any("subject" in item["field"] for item in failure["fieldErrors"])
    legacy, _ = bundle(kinds=("judge",), images=False, version=1)
    legacy_path = tmp_path / "v1.zip"
    legacy_path.write_bytes(zip_bytes(legacy, {}))
    old, old_output = invoke(
        monkeypatch,
        database,
        capsys,
        ["pkg", "validate", str(legacy_path), "--book", str(kid("sciencebook"))],
    )
    assert old == 1
    assert json.loads(old_output.out)["ok"] is False
    missing, missing_output = invoke(
        monkeypatch,
        database,
        capsys,
        ["pkg", "validate", str(tmp_path / "missing.zip"), "--book", str(kid("sciencebook"))],
    )
    assert missing == 1
    assert json.loads(missing_output.out)["code"] == "PACKAGE_FILE_UNREADABLE"
    invalid, invalid_output = invoke(
        monkeypatch, database, capsys, ["pkg", "validate", str(package), "--book", "not-a-uuid"]
    )
    assert invalid == 1
    assert "UUID" in invalid_output.err
    assert invalid_output.out == ""
    assert library_counts(database) == before
    assert_hidden(output.out + rejected.out + old_output.out + missing_output.out, database)


def test_match_status_and_kp_review_are_read_only(
    database, records, settings, monkeypatch, capsys, tmp_path
):
    job_id = seed_review_job(settings, records["teacher_a"])
    before = library_counts(database)
    code, output = invoke(monkeypatch, database, capsys, ["match-status", "--job", str(job_id)])
    report = json.loads(output.out)
    assert code == 0, output.err
    assert report["status"] == "partially_failed"
    assert report["teacherId"] == str(records["teacher_a"])
    assert report["teacherName"] == "验证教师甲"
    assert report["book"]["id"] == str(kid("sciencebook"))
    assert report["counts"] == {
        "activeQuestions": 0,
        "archivedQuestions": 0,
        "confirmed": 0,
        "discarded": 0,
        "draftQuestions": 2,
        "failed": 1,
        "items": 2,
        "matched": 1,
        "queued": 0,
        "running": 0,
    }
    assert report["pending"] == []
    assert report["failures"] == [
        {
            "attemptCount": 0,
            "error": {
                "code": "MATCHING_PROVIDER_UNAVAILABLE",
                "message": "匹配未完成，请手工选择知识点。",
            },
            "importKey": "failed",
            "questionId": report["failures"][0]["questionId"],
            "questionStatus": "draft",
            "sourceNumber": "2",
        }
    ]
    assert "fixture.teacher" not in output.out
    missing, missing_output = invoke(
        monkeypatch, database, capsys, ["match-status", "--job", str(uuid4())]
    )
    assert missing == 1
    assert json.loads(missing_output.out)["code"] == "RESOURCE_NOT_FOUND"
    destination = tmp_path / "kp_review.csv"
    exported, export_output = invoke(
        monkeypatch,
        database,
        capsys,
        ["kp-review", "--job", str(job_id), "-o", str(destination)],
    )
    assert exported == 0, export_output.err
    assert json.loads(export_output.out)["rows"] == 5
    with destination.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    items = [row for row in rows if row["rowType"] == "item"]
    candidates = [row for row in rows if row["rowType"] == "candidate"]
    observed = next(row for row in items if row["importKey"] == "observed")
    failed = next(row for row in items if row["importKey"] == "failed")
    assert observed["stale"] == "true"
    assert observed["questionStatus"] == "draft"
    assert observed["updatedAt"].endswith("Z")
    assert observed["suggestionPointIds"] == str(POINT_A)
    assert observed["suggestionPaths"] == "五年级上册 / 验证单元 / 第1课验证课 / 观察"
    assert observed["warnings"] == "请核对观察记录。"
    assert failed["stemText"] == "'=1+1"
    assert failed["stale"] == "false"
    assert failed["errorCode"] == "MATCHING_PROVIDER_UNAVAILABLE"
    assert {row["pointName"] for row in candidates} == {"观察", "控制变量", "测量"}
    assert {row["selectable"] for row in candidates} == {"true"}
    text = destination.read_text(encoding="utf-8")
    assert str(MATH_POINT) not in text
    assert str(job_id) in text
    refused, refused_output = invoke(
        monkeypatch,
        database,
        capsys,
        ["kp-review", "--job", str(job_id), "-o", str(destination)],
    )
    assert refused == 1
    assert "未覆盖" in refused_output.err
    assert destination.read_text(encoding="utf-8") == text
    assert library_counts(database) == before
    assert_hidden(output.out + export_output.out + refused_output.err, database)


def test_operator_identity_can_roll_back_service_writes(database, records, settings, monkeypatch):
    database.require_disposable()

    def explode(*_args, **_kwargs):
        raise AssertionError("csrf checked")

    monkeypatch.setattr("app.security.check_csrf", explode)
    before = library_counts(database)
    with database.connect() as connection:
        original = connection.execute(
            "SELECT name, updated_at FROM public.knowledge_nodes WHERE id=%s", (POINT_A,)
        ).fetchone()
    with app_db(settings) as opened, service_transaction(opened, rollback=True) as joined:
        created, confirmed, point = exercise_services(
            OperatorIdentity(joined, settings, "fixture.teacher.a"), settings
        )
    assert created["createdQuestionCount"] == 1
    assert created["replayed"] is False
    assert confirmed["status"] == "active"
    assert point["name"] == "适配验证点"
    assert library_counts(database) == before
    with database.connect() as connection:
        assert (
            connection.execute(
                "SELECT name, updated_at FROM public.knowledge_nodes WHERE id=%s", (POINT_A,)
            ).fetchone()
            == original
        )


def test_import_rollback_leaves_image_files(database, records, settings):
    """The database savepoint does not cover bytes already written to the media directory."""
    from app.modules.question_import_jobs.service import QuestionImportJobService

    from .test_question_imports import bundle, zip_bytes

    database.require_disposable()
    before = library_counts(database)
    document, assets = bundle(kinds=("judge",), images=True, version=3)
    with app_db(settings) as opened, service_transaction(opened, rollback=True) as joined:
        created = QuestionImportJobService(
            OperatorIdentity(joined, settings, "fixture.teacher.a"), settings
        ).create(
            "not-a-session",
            "not-a-csrf-token",
            BytesIO(zip_bytes(document, assets)),
            kid("sciencebook"),
        )
    assert created["createdQuestionCount"] == 1
    assert created["createdMediaCount"] == 1
    assert library_counts(database) == before
    files = [path for path in settings.media_root.rglob("*") if path.is_file()]
    assert len(files) == 1


def test_operator_identity_commits_import_and_confirm_without_a_session(
    database, records, settings, monkeypatch, capsys
):
    database.require_disposable()

    def explode(*_args, **_kwargs):
        raise AssertionError("csrf checked")

    monkeypatch.setattr("app.security.check_csrf", explode)
    with database.connect() as connection:
        original_hash = connection.execute(
            "SELECT password_hash FROM public.users WHERE id=%s", (records["teacher_a"],)
        ).fetchone()["password_hash"]
        original_point = connection.execute(
            "SELECT name, updated_at FROM public.knowledge_nodes WHERE id=%s", (POINT_A,)
        ).fetchone()
    with app_db(settings) as opened:
        auth = OperatorIdentity(opened, settings, "fixture.teacher.a")
        with auth.authorized(
            "not-a-session", None, check_write=True, teacher=True, management_write=True
        ) as (connection, user, session):
            assert user["id"] == records["teacher_a"]
            assert user["role"] == "teacher"
            assert session["policy"] == "operator"
            assert session["id"] is None
            assert session["csrf_token"] is None
            assert "password_hash" not in session
            assert (
                connection.execute("SELECT count(*) AS n FROM auth.sessions").fetchone()["n"] == 0
            )
        created, confirmed, point = exercise_services(auth, settings)
    assert created["createdQuestionCount"] == 1
    assert confirmed["status"] == "active"
    assert point["nodeType"] == "point"
    counts = library_counts(database)
    assert counts["questions"] == 1
    assert counts["points"] == 5
    assert counts["links"] == 1
    assert counts["jobs"] == 1
    assert counts["sessions"] == 0
    assert counts["media"] == 0
    with database.connect() as connection:
        assert (
            connection.execute(
                "SELECT password_hash FROM public.users WHERE id=%s", (records["teacher_a"],)
            ).fetchone()["password_hash"]
            == original_hash
        )
        assert (
            connection.execute(
                "SELECT name, updated_at FROM public.knowledge_nodes WHERE id=%s", (POINT_A,)
            ).fetchone()
            == original_point
        )
        assert (
            connection.execute("SELECT status FROM public.questions").fetchone()["status"]
            == "active"
        )
        assert (
            connection.execute("SELECT status FROM public.question_import_items").fetchone()[
                "status"
            ]
            == "confirmed"
        )
        assert (
            connection.execute(
                "SELECT name FROM public.knowledge_nodes WHERE name='适配验证点'"
            ).fetchone()["name"]
            == "适配验证点"
        )
    code, output = invoke(monkeypatch, database, capsys, ["baseline"])
    report = json.loads(output.out)
    assert code == 0
    assert report["questions"]["active"] == 1
    assert report["questions"]["draft"] == 0
    assert report["links"] == 1
    assert report["knowledgePoints"]["active"] == 5
    assert report["fingerprints"]["questions"] != EMPTY_FINGERPRINT
    again = json.loads(invoke(monkeypatch, database, capsys, ["baseline"])[1].out)
    assert again["fingerprints"] == report["fingerprints"]
    assert library_counts(database)["questions"] == 1
    assert_hidden(output.out, database)


def test_operator_identity_rejects_the_wrong_actor(database, records, settings):
    database.require_disposable()
    before = library_counts(database)
    with pytest.raises(ValueError):
        OperatorIdentity(None, settings, "")
    with app_db(settings) as opened:
        student = OperatorIdentity(opened, settings, "fixture.student")
        with pytest.raises(ApiError) as forbidden:
            QuestionService(student).create(
                None,
                None,
                QuestionCreateCommand.model_validate(
                    {"status": "draft", "content": {"subject": "科学"}, "defaultScore": None}
                ),
            )
        assert forbidden.value.code == "FORBIDDEN"
        missing_auth = OperatorIdentity(opened, settings, "missing.teacher").authorized(
            None, None, check_write=True, teacher=True
        )
        with pytest.raises(ApiError) as missing, missing_auth:
            pass
        assert missing.value.code == "SESSION_REQUIRED"
        now = datetime.now(UTC)
        with database.connect() as connection:
            connection.execute(
                "UPDATE public.users SET status='disabled' WHERE id=%s", (records["teacher_empty"],)
            )
            connection.execute(
                """INSERT INTO auth.sessions(token_hash,csrf_token,user_id,created_at,authenticated_at,
                   last_seen_at,idle_expires_at,absolute_expires_at) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)""",
                (
                    "a" * 64,
                    "b" * 43,
                    records["teacher_empty"],
                    now,
                    now,
                    now,
                    now + timedelta(hours=1),
                    now + timedelta(hours=2),
                ),
            )
        disabled_auth = OperatorIdentity(opened, settings, "fixture.teacher.empty").authorized(
            None, None, check_write=True, teacher=True
        )
        with pytest.raises(ApiError) as disabled, disabled_auth:
            pass
        assert disabled.value.code == "ACCOUNT_DISABLED"
        with pytest.raises(ApiError) as maintainer:
            KnowledgeService(
                OperatorIdentity(opened, settings, "fixture.teacher.b"),
                settings.knowledge_maintainer_ids,
            ).write(
                None,
                None,
                NodeCreate.model_validate(
                    {
                        "nodeType": "point",
                        "parentId": str(kid("sciencelesson")),
                        "name": "未批准点",
                        "description": "不应写入",
                        "boundary": "",
                        "sourceRefs": [],
                        "contentScope": "textbook",
                    }
                ),
            )
        assert maintainer.value.code == "FORBIDDEN"
    counts = library_counts(database)
    assert counts["questions"] == before["questions"]
    assert counts["points"] == before["points"]
    assert counts["jobs"] == before["jobs"]
    assert counts["sessions"] == 1
    with database.connect() as connection:
        assert (
            connection.execute(
                "SELECT revoked_at FROM auth.sessions WHERE token_hash=%s", ("a" * 64,)
            ).fetchone()["revoked_at"]
            is None
        )
