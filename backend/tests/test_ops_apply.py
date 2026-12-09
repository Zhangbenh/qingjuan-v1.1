"""confirm and kp-add. Writes run only against the disposable verification database."""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from app.modules.auth.service import timestamp
from app.modules.questions.drafts import QuestionCreateCommand
from app.modules.questions.schemas import QuestionStatusRequest
from app.modules.questions.service import QuestionService
from app.ops import cli as ops_cli
from app.ops.identity import OperatorIdentity, service_transaction
from app.ops.safety import OpsRefusal, assert_preserved, snapshot

from .knowledge_support import MATH_POINT, POINT_A, kid
from .support import PASSWORD
from .test_ops import app_db, assert_hidden, library_counts, seed_review_job

TOKEN = "2026-12-09T00:00:00.000000Z"


def invoke_write(monkeypatch, database, capsys, args, *, media_root, maintainer=None):
    database.require_disposable()
    monkeypatch.setenv("QINGJUAN_DATABASE_URL", database.app_dsn)
    monkeypatch.setenv("QINGJUAN_MEDIA_ROOT", str(media_root))
    if maintainer is None:
        monkeypatch.delenv("QINGJUAN_KNOWLEDGE_MAINTAINER_IDS", raising=False)
    else:
        monkeypatch.setenv("QINGJUAN_KNOWLEDGE_MAINTAINER_IDS", str(maintainer))
    monkeypatch.setattr(sys, "argv", ["qj-ops", *args])
    code = ops_cli.main()
    return code, capsys.readouterr()


def write_plan(path, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["questionId", "knowledgePointIds", "expectedUpdatedAt"],
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(rows)


def job_rows(database, job_id):
    with database.connect() as connection:
        return connection.execute(
            """SELECT i.import_key, i.question_id, i.status AS item_status, q.status,
                      q.updated_at, q.stem, q.rubric, q.explanation, q.reference_answer,
                      q.default_score
               FROM public.question_import_items i
               JOIN public.questions q ON q.id = i.question_id
               WHERE i.job_id = %s""",
            (job_id,),
        ).fetchall()


def content_of(database, question_id):
    with database.connect() as connection:
        return connection.execute(
            """SELECT stem, rubric, explanation, reference_answer, default_score
               FROM public.questions WHERE id = %s""",
            (question_id,),
        ).fetchone()


def digest(database, table, row_id):
    with database.connect() as connection:
        return connection.execute(
            f"SELECT md5(to_jsonb(t)::text) AS digest FROM {table} t WHERE id = %s",
            (row_id,),
        ).fetchone()["digest"]


def backup_receipt(directory, *, age=timedelta(0), database_sha=None):
    directory.mkdir(parents=True, exist_ok=True)
    dump = directory / "db.dump"
    media = directory / "media.txt"
    dump.write_bytes(b"database-backup")
    media.write_bytes(b"media-backup")
    payload = {
        "id": "backup-step2",
        "createdAt": timestamp(datetime.now(UTC) - age),
        "database": {
            "path": str(dump),
            "sha256": database_sha or hashlib.sha256(dump.read_bytes()).hexdigest(),
        },
        "media": {"path": str(media), "sha256": hashlib.sha256(media.read_bytes()).hexdigest()},
    }
    path = directory / "backup.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def point_plan(path, points, *, approval=True):
    document = {"points": points}
    if approval:
        document["approval"] = {
            "id": "approve-step2",
            "approvedAt": timestamp(datetime.now(UTC)),
            "statement": "批准新增下列知识点-仅测试",
        }
    path.write_text(json.dumps(document), encoding="utf-8")


def point_body(name):
    return {
        "nodeType": "point",
        "parentId": str(kid("sciencelesson")),
        "name": name,
        "sortOrder": 8,
        "status": "active",
        "description": "只在临时测试库验证新增",
        "boundary": "",
        "sourceRefs": [],
        "contentScope": "textbook",
    }


def assert_quiet(text, database):
    assert_hidden(text, database)
    assert PASSWORD not in text
    assert "password_hash" not in text
    assert "观察实验时应保留记录。" not in text
    assert "批准新增下列知识点-仅测试" not in text
    assert "只在临时测试库验证新增" not in text


def plant_active(settings):
    with app_db(settings) as opened:
        created = QuestionService(OperatorIdentity(opened, settings, "fixture.teacher.a")).create(
            None,
            None,
            QuestionCreateCommand.model_validate(
                {
                    "status": "active",
                    "defaultScore": Decimal(2),
                    "content": {
                        "questionType": "judge",
                        "subject": "科学",
                        "stem": [{"type": "text", "text": "已有可用题不得改动。"}],
                        "options": [],
                        "blankCount": 0,
                        "referenceAnswer": "true",
                        "rubric": "按参考答案评分。",
                        "knowledgePointIds": [str(POINT_A)],
                    },
                }
            ),
        )
    return created["id"]


def test_confirm_dry_run_rolls_back_and_apply_preserves_existing_rows(
    database, records, settings, monkeypatch, capsys, tmp_path
):
    bystander = plant_active(settings)
    job_id = seed_review_job(settings, records["teacher_a"])
    rows = {row["import_key"]: row for row in job_rows(database, job_id)}
    observed = rows["observed"]
    original = content_of(database, observed["question_id"])
    point_digest = digest(database, "public.knowledge_nodes", POINT_A)
    bystander_digest = digest(database, "public.questions", bystander)
    before = library_counts(database)
    plan = tmp_path / "confirm.csv"
    write_plan(
        plan,
        [
            {
                "questionId": str(observed["question_id"]),
                "knowledgePointIds": str(POINT_A),
                "expectedUpdatedAt": timestamp(observed["updated_at"]),
            }
        ],
    )
    media = settings.media_root
    media.mkdir()
    kept = media / "keep.txt"
    kept.write_text("existing-media", encoding="utf-8")
    audit = tmp_path / "audit"
    audit.mkdir()
    code, output = invoke_write(
        monkeypatch,
        database,
        capsys,
        [
            "confirm",
            str(plan),
            "--job",
            str(job_id),
            "--login",
            "fixture.teacher.a",
            "--audit-dir",
            str(audit),
        ],
        media_root=media,
    )
    report = json.loads(output.out)
    assert code == 0, output.err
    assert report["applied"] is False
    assert report["questions"][0]["resultingStatus"] == "active"
    assert report["questions"][0]["knowledgePointIds"] == [str(POINT_A)]
    assert report["mediaFilesCreated"] == []
    assert library_counts(database) == before
    assert content_of(database, observed["question_id"]) == original
    assert not (audit / "audit.jsonl").exists()
    assert_quiet(output.out + output.err, database)

    receipt = backup_receipt(tmp_path)
    applied, applied_output = invoke_write(
        monkeypatch,
        database,
        capsys,
        [
            "confirm",
            str(plan),
            "--job",
            str(job_id),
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
    assert committed["backupId"] == "backup-step2"
    assert committed["mediaFilesCreated"] == []
    assert kept.read_text(encoding="utf-8") == "existing-media"
    confirmed = {row["import_key"]: row for row in job_rows(database, job_id)}
    assert confirmed["observed"]["status"] == "active"
    assert confirmed["observed"]["item_status"] == "matched"
    assert confirmed["failed"]["status"] == "draft"
    assert confirmed["failed"]["item_status"] == "failed"
    assert content_of(database, observed["question_id"]) == original
    with database.connect() as connection:
        linked = connection.execute(
            "SELECT point_id FROM public.question_knowledge_links WHERE question_id = %s",
            (observed["question_id"],),
        ).fetchall()
        sibling = connection.execute(
            "SELECT count(*) AS n FROM public.question_knowledge_links WHERE question_id = %s",
            (confirmed["failed"]["question_id"],),
        ).fetchone()["n"]
    assert [row["point_id"] for row in linked] == [POINT_A]
    assert sibling == 0
    assert digest(database, "public.knowledge_nodes", POINT_A) == point_digest
    assert digest(database, "public.questions", bystander) == bystander_digest
    counts = library_counts(database)
    assert counts["questions"] == before["questions"]
    assert counts["points"] == before["points"]
    assert counts["links"] == before["links"] + 1
    assert counts["sessions"] == before["sessions"]
    rollback = json.loads((audit / f"{committed['operationId']}.rollback.json").read_text())
    assert rollback["persisted"] is True
    assert rollback["mediaFilesCreated"] == []
    assert rollback["questions"][0]["id"] == str(observed["question_id"])
    audit_lines = [
        json.loads(line)
        for line in (audit / "audit.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert [line["result"] for line in audit_lines] == ["pending", "committed"]
    assert (
        audit_lines[-1]["fingerprints"]["knowledgePoints"]["before"]
        == (audit_lines[-1]["fingerprints"]["knowledgePoints"]["after"])
    )
    assert (
        audit_lines[-1]["fingerprints"]["protectedQuestions"]["before"]
        == (audit_lines[-1]["fingerprints"]["protectedQuestions"]["after"])
    )
    blob = applied_output.out + applied_output.err + (audit / "audit.jsonl").read_text()
    blob += (audit / f"{committed['operationId']}.rollback.json").read_text()
    assert_quiet(blob, database)

    again, again_output = invoke_write(
        monkeypatch,
        database,
        capsys,
        [
            "confirm",
            str(plan),
            "--job",
            str(job_id),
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
    refused = json.loads(again_output.out)
    assert again == 1
    assert refused["code"] == "PLAN_TARGET_REJECTED"
    assert refused["reason"] == "not_draft"
    assert refused["status"] == "active"
    assert library_counts(database)["links"] == counts["links"]


def test_confirm_refuses_without_a_fresh_backup(
    database, records, settings, monkeypatch, capsys, tmp_path
):
    job_id = seed_review_job(settings, records["teacher_a"])
    observed = next(row for row in job_rows(database, job_id) if row["import_key"] == "observed")
    plan = tmp_path / "confirm.csv"
    write_plan(
        plan,
        [
            {
                "questionId": str(observed["question_id"]),
                "knowledgePointIds": str(POINT_A),
                "expectedUpdatedAt": timestamp(observed["updated_at"]),
            }
        ],
    )
    before = library_counts(database)
    audit = tmp_path / "audit"
    audit.mkdir()
    missing_dir, missing_output = invoke_write(
        monkeypatch,
        database,
        capsys,
        ["confirm", str(plan), "--job", str(job_id), "--login", "fixture.teacher.a", "--apply"],
        media_root=tmp_path / "media",
    )
    assert missing_dir == 1
    assert json.loads(missing_output.out)["code"] == "AUDIT_DIR_UNAVAILABLE"
    missing_backup, backup_output = invoke_write(
        monkeypatch,
        database,
        capsys,
        [
            "confirm",
            str(plan),
            "--job",
            str(job_id),
            "--login",
            "fixture.teacher.a",
            "--apply",
            "--audit-dir",
            str(audit),
        ],
        media_root=tmp_path / "media",
    )
    assert missing_backup == 1
    assert json.loads(backup_output.out)["code"] == "BACKUP_REQUIRED"
    stale = backup_receipt(tmp_path / "stale", age=timedelta(hours=13))
    stale_code, stale_output = invoke_write(
        monkeypatch,
        database,
        capsys,
        [
            "confirm",
            str(plan),
            "--job",
            str(job_id),
            "--login",
            "fixture.teacher.a",
            "--apply",
            "--backup",
            str(stale),
            "--audit-dir",
            str(audit),
        ],
        media_root=tmp_path / "media",
    )
    assert stale_code == 1
    assert json.loads(stale_output.out)["code"] == "BACKUP_STALE"
    future = backup_receipt(tmp_path / "future", age=timedelta(hours=-2))
    future_code, future_output = invoke_write(
        monkeypatch,
        database,
        capsys,
        [
            "confirm",
            str(plan),
            "--job",
            str(job_id),
            "--login",
            "fixture.teacher.a",
            "--apply",
            "--backup",
            str(future),
            "--audit-dir",
            str(audit),
        ],
        media_root=tmp_path / "media",
    )
    assert future_code == 1
    assert json.loads(future_output.out)["code"] == "BACKUP_STALE"
    mismatch = backup_receipt(tmp_path / "bad", database_sha="ab" * 32)
    bad_code, bad_output = invoke_write(
        monkeypatch,
        database,
        capsys,
        [
            "confirm",
            str(plan),
            "--job",
            str(job_id),
            "--login",
            "fixture.teacher.a",
            "--apply",
            "--backup",
            str(mismatch),
            "--audit-dir",
            str(audit),
        ],
        media_root=tmp_path / "media",
    )
    assert bad_code == 1
    assert json.loads(bad_output.out)["code"] == "BACKUP_MISMATCH"
    assert library_counts(database) == before
    text = "".join(
        item.out + item.err
        for item in (missing_output, backup_output, stale_output, future_output, bad_output)
    )
    text += (audit / "audit.jsonl").read_text(encoding="utf-8")
    assert_quiet(text, database)
    assert "committed" not in (audit / "audit.jsonl").read_text(encoding="utf-8")


def test_confirm_rejects_the_wrong_target_and_a_stale_token(
    database, records, settings, monkeypatch, capsys, tmp_path
):
    job_id = seed_review_job(settings, records["teacher_a"])
    other = seed_review_job(settings, records["teacher_a"])
    rows = {row["import_key"]: row for row in job_rows(database, job_id)}
    foreign = next(row for row in job_rows(database, other) if row["import_key"] == "observed")
    before = library_counts(database)
    plan = tmp_path / "confirm.csv"
    write_plan(
        plan,
        [
            {
                "questionId": str(foreign["question_id"]),
                "knowledgePointIds": str(POINT_A),
                "expectedUpdatedAt": timestamp(foreign["updated_at"]),
            }
        ],
    )
    code, output = invoke_write(
        monkeypatch,
        database,
        capsys,
        ["confirm", str(plan), "--job", str(job_id), "--login", "fixture.teacher.a"],
        media_root=tmp_path / "media",
    )
    assert code == 1
    assert json.loads(output.out)["reason"] == "not_in_job"
    write_plan(
        plan,
        [
            {
                "questionId": str(rows["observed"]["question_id"]),
                "knowledgePointIds": str(POINT_A),
                "expectedUpdatedAt": TOKEN,
            }
        ],
    )
    stale, stale_output = invoke_write(
        monkeypatch,
        database,
        capsys,
        ["confirm", str(plan), "--job", str(job_id), "--login", "fixture.teacher.a"],
        media_root=tmp_path / "media",
    )
    assert stale == 1
    assert json.loads(stale_output.out)["code"] == "UPDATE_CONFLICT"
    wrong_login, login_output = invoke_write(
        monkeypatch,
        database,
        capsys,
        ["confirm", str(plan), "--job", str(job_id), "--login", "fixture.teacher.b"],
        media_root=tmp_path / "media",
    )
    assert wrong_login == 1
    assert json.loads(login_output.out)["code"] == "LOGIN_MISMATCH"
    review = tmp_path / "review.csv"
    review.write_text("questionId,stemText\n", encoding="utf-8")
    rejected, rejected_output = invoke_write(
        monkeypatch,
        database,
        capsys,
        ["confirm", str(review), "--job", str(job_id), "--login", "fixture.teacher.a"],
        media_root=tmp_path / "media",
    )
    assert rejected == 1
    assert json.loads(rejected_output.out)["code"] == "PLAN_INVALID"
    assert library_counts(database) == before
    assert_quiet(output.out + stale_output.out + login_output.out + rejected_output.out, database)


def test_confirm_rolls_back_the_whole_plan_when_a_later_row_fails(
    database, records, settings, monkeypatch, capsys, tmp_path
):
    job_id = seed_review_job(settings, records["teacher_a"])
    rows = sorted(job_rows(database, job_id), key=lambda row: row["import_key"] != "observed")
    before = library_counts(database)
    plan = tmp_path / "confirm.csv"
    write_plan(
        plan,
        [
            {
                "questionId": str(row["question_id"]),
                "knowledgePointIds": str(
                    POINT_A if row["import_key"] == "observed" else MATH_POINT
                ),
                "expectedUpdatedAt": timestamp(row["updated_at"]),
            }
            for row in rows
        ],
    )
    code, output = invoke_write(
        monkeypatch,
        database,
        capsys,
        ["confirm", str(plan), "--job", str(job_id), "--login", "fixture.teacher.a"],
        media_root=tmp_path / "media",
    )
    assert code == 1
    assert json.loads(output.out)["code"] == "INVALID_KNOWLEDGE_SELECTION"
    assert library_counts(database) == before
    assert {row["status"] for row in job_rows(database, job_id)} == {"draft"}


def test_confirm_refuses_an_archived_question(
    database, records, settings, monkeypatch, capsys, tmp_path
):
    job_id = seed_review_job(settings, records["teacher_a"])
    observed = next(row for row in job_rows(database, job_id) if row["import_key"] == "observed")
    plan = tmp_path / "confirm.csv"
    write_plan(
        plan,
        [
            {
                "questionId": str(observed["question_id"]),
                "knowledgePointIds": str(POINT_A),
                "expectedUpdatedAt": timestamp(observed["updated_at"]),
            }
        ],
    )
    audit = tmp_path / "audit"
    audit.mkdir()
    receipt = backup_receipt(tmp_path)
    code, output = invoke_write(
        monkeypatch,
        database,
        capsys,
        [
            "confirm",
            str(plan),
            "--job",
            str(job_id),
            "--login",
            "fixture.teacher.a",
            "--apply",
            "--backup",
            str(receipt),
            "--audit-dir",
            str(audit),
        ],
        media_root=settings.media_root,
    )
    assert code == 0, output.err
    with app_db(settings) as opened:
        service = QuestionService(OperatorIdentity(opened, settings, "fixture.teacher.a"))
        current = service.read(None, observed["question_id"])
        service.change_status(
            None,
            None,
            observed["question_id"],
            QuestionStatusRequest.model_validate(
                {"status": "archived", "expectedUpdatedAt": current["updatedAt"]}
            ),
        )
    archived = next(row for row in job_rows(database, job_id) if row["import_key"] == "observed")
    write_plan(
        plan,
        [
            {
                "questionId": str(archived["question_id"]),
                "knowledgePointIds": str(POINT_A),
                "expectedUpdatedAt": timestamp(archived["updated_at"]),
            }
        ],
    )
    before = library_counts(database)
    refused, refused_output = invoke_write(
        monkeypatch,
        database,
        capsys,
        [
            "confirm",
            str(plan),
            "--job",
            str(job_id),
            "--login",
            "fixture.teacher.a",
            "--apply",
            "--backup",
            str(receipt),
            "--audit-dir",
            str(audit),
        ],
        media_root=settings.media_root,
    )
    body = json.loads(refused_output.out)
    assert refused == 1
    assert body["reason"] == "not_draft"
    assert body["status"] == "archived"
    assert library_counts(database) == before


def test_kp_add_requires_approval_and_only_inserts(
    database, records, settings, monkeypatch, capsys, tmp_path
):
    before = library_counts(database)
    original = digest(database, "public.knowledge_nodes", POINT_A)
    plan = tmp_path / "points.json"
    audit = tmp_path / "audit"
    audit.mkdir()
    receipt = backup_receipt(tmp_path)
    point_plan(plan, [point_body("批准新增点")], approval=False)
    missing, missing_output = invoke_write(
        monkeypatch,
        database,
        capsys,
        [
            "kp-add",
            str(plan),
            "--login",
            "fixture.teacher.a",
            "--apply",
            "--backup",
            str(receipt),
            "--audit-dir",
            str(audit),
        ],
        media_root=settings.media_root,
        maintainer=records["teacher_a"],
    )
    assert missing == 1
    assert json.loads(missing_output.out)["code"] == "APPROVAL_REQUIRED"
    renamed = point_body("观察改名")
    renamed["id"] = str(POINT_A)
    point_plan(plan, [renamed])
    labeled, labeled_output = invoke_write(
        monkeypatch,
        database,
        capsys,
        ["kp-add", str(plan), "--login", "fixture.teacher.a"],
        media_root=settings.media_root,
        maintainer=records["teacher_a"],
    )
    assert labeled == 1
    assert "只允许插入" in json.loads(labeled_output.out)["message"]
    point_plan(plan, [point_body("批准新增点")])
    dry_audit = tmp_path / "audit-dry"
    dry_audit.mkdir()
    dry, dry_output = invoke_write(
        monkeypatch,
        database,
        capsys,
        ["kp-add", str(plan), "--login", "fixture.teacher.a", "--audit-dir", str(dry_audit)],
        media_root=settings.media_root,
        maintainer=records["teacher_a"],
    )
    rehearsed = json.loads(dry_output.out)
    assert dry == 0, dry_output.err
    assert rehearsed["applied"] is False
    assert rehearsed["approvalId"] == "approve-step2"
    assert rehearsed["createdKnowledgePoints"][0]["name"] == "批准新增点"
    assert library_counts(database) == before
    assert not (dry_audit / "audit.jsonl").exists()
    forbidden, forbidden_output = invoke_write(
        monkeypatch,
        database,
        capsys,
        [
            "kp-add",
            str(plan),
            "--login",
            "fixture.teacher.b",
            "--apply",
            "--backup",
            str(receipt),
            "--audit-dir",
            str(audit),
        ],
        media_root=settings.media_root,
        maintainer=records["teacher_a"],
    )
    assert forbidden == 1
    assert json.loads(forbidden_output.out)["code"] == "FORBIDDEN"
    applied, applied_output = invoke_write(
        monkeypatch,
        database,
        capsys,
        [
            "kp-add",
            str(plan),
            "--login",
            "fixture.teacher.a",
            "--apply",
            "--backup",
            str(receipt),
            "--audit-dir",
            str(audit),
        ],
        media_root=settings.media_root,
        maintainer=records["teacher_a"],
    )
    created = json.loads(applied_output.out)
    assert applied == 0, applied_output.err
    assert created["applied"] is True
    assert created["createdKnowledgePoints"][0]["name"] == "批准新增点"
    counts = library_counts(database)
    assert counts["points"] == before["points"] + 1
    assert counts["questions"] == before["questions"]
    assert digest(database, "public.knowledge_nodes", POINT_A) == original
    duplicate = point_body("观察")
    point_plan(plan, [duplicate])
    conflict, conflict_output = invoke_write(
        monkeypatch,
        database,
        capsys,
        [
            "kp-add",
            str(plan),
            "--login",
            "fixture.teacher.a",
            "--apply",
            "--backup",
            str(receipt),
            "--audit-dir",
            str(audit),
        ],
        media_root=settings.media_root,
        maintainer=records["teacher_a"],
    )
    assert conflict == 1
    assert json.loads(conflict_output.out)["code"] == "KNOWLEDGE_NODE_CONFLICT"
    assert library_counts(database)["points"] == counts["points"]
    blob = applied_output.out + (audit / "audit.jsonl").read_text(encoding="utf-8")
    assert_quiet(blob, database)


def test_preservation_failure_rolls_back_the_point_edit(database, records, settings):
    database.require_disposable()
    with database.connect() as connection:
        original = connection.execute(
            "SELECT name, updated_at FROM public.knowledge_nodes WHERE id = %s", (POINT_A,)
        ).fetchone()
    with app_db(settings) as opened, service_transaction(opened, rollback=True) as joined:
        before = snapshot(joined.connection, [])
        joined.connection.execute(
            "UPDATE public.knowledge_nodes SET name = '观察改' WHERE id = %s", (POINT_A,)
        )
        with pytest.raises(OpsRefusal) as failure:
            assert_preserved(joined.connection, before)
        assert failure.value.code == "PRESERVATION_FAILED"
        assert str(POINT_A) in failure.value.details["knowledgePointIds"]
    with database.connect() as connection:
        assert (
            connection.execute(
                "SELECT name, updated_at FROM public.knowledge_nodes WHERE id = %s", (POINT_A,)
            ).fetchone()
            == original
        )


def test_apply_connection_failure_does_not_print_the_database_url(monkeypatch, capsys, tmp_path):
    plan = tmp_path / "confirm.csv"
    write_plan(
        plan,
        [
            {
                "questionId": str(uuid4()),
                "knowledgePointIds": str(POINT_A),
                "expectedUpdatedAt": TOKEN,
            }
        ],
    )

    def explode():
        raise RuntimeError("postgresql://qingjuan_app:super-secret-password@db/qingjuan")

    monkeypatch.setattr("app.ops.apply.Settings.from_env", explode)
    monkeypatch.setattr(
        sys,
        "argv",
        ["qj-ops", "confirm", str(plan), "--job", str(uuid4()), "--login", "fixture.teacher.a"],
    )
    assert ops_cli.main() == 1
    captured = capsys.readouterr()
    assert "super-secret-password" not in captured.out + captured.err
    assert "postgresql://" not in captured.out + captured.err
    assert "运维操作失败" in captured.err
