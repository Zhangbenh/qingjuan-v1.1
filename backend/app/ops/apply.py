"""confirm and kp-add. The whole plan stays inside one service_transaction.

Service methods commit when they own the connection. Joining them onto one
outer transaction is what makes dry-run and the preservation check able to
roll every write back. Read-only commands do not import this module.
"""

import json
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from ..config import Settings
from ..db import Database
from ..errors import ApiError
from ..modules.auth import repository as accounts
from ..modules.auth.service import timestamp
from ..modules.knowledge.service import KnowledgeService
from ..modules.questions.content import writable
from ..modules.questions.drafts import DraftQuestionUpdateRequest
from ..modules.questions.schemas import QuestionStatusRequest
from ..modules.questions.service import QuestionService
from .identity import OperatorIdentity, service_transaction
from .plans import load_confirm_plan, load_point_plan
from .safety import (
    OpsRefusal,
    append_jsonl,
    assert_preserved,
    bank_counts,
    load_backup,
    media_files,
    require_audit_dir,
    snapshot,
    write_json_file,
)

_LOGIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{2,63}")


def _emit(payload):
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))


def _api_public(failure):
    body = {"ok": False, "code": failure.code, "message": failure.message}
    if failure.current_updated_at:
        body["currentUpdatedAt"] = failure.current_updated_at
    fields = []
    for item in failure.fields or []:
        if isinstance(item, dict):
            fields.append(
                {
                    "field": str(item.get("field", ""))[:200],
                    "code": str(item.get("code", ""))[:80],
                }
            )
    if fields:
        body["fieldErrors"] = fields
    return body


def _teacher_id(conn, login):
    row = accounts.find_login_user(conn, login, lock=True)
    if row is None:
        raise OpsRefusal("SESSION_REQUIRED", "登录名不存在")
    user_id, status, role = row["id"], row["status"], row["role"]
    del row
    if status != "active":
        raise OpsRefusal("ACCOUNT_DISABLED", "账号已停用")
    if role != "teacher":
        raise OpsRefusal("FORBIDDEN", "需要教师身份")
    return user_id


def _load_targets(conn, plan, job_id, owner):
    found = conn.execute(
        """SELECT q.id, q.status, q.updated_at, q.created_by, i.job_id
           FROM public.questions q
           LEFT JOIN public.question_import_items i ON i.question_id = q.id
           WHERE q.id = ANY(%s)""",
        ([entry.question_id for entry in plan],),
    ).fetchall()
    by_id = {row["id"]: row for row in found}
    for entry in plan:
        row = by_id.get(entry.question_id)
        if row is None or row["job_id"] != job_id or row["created_by"] != owner:
            raise OpsRefusal(
                "PLAN_TARGET_REJECTED",
                "计划中的题目不属于该批次。",
                questionIds=[str(entry.question_id)],
                reason="not_in_job",
            )
        if row["status"] != "draft":
            raise OpsRefusal(
                "PLAN_TARGET_REJECTED",
                "计划中的题目不是草稿。",
                questionIds=[str(entry.question_id)],
                reason="not_draft",
                status=row["status"],
            )
        token = timestamp(row["updated_at"])
        if token != entry.expected_updated_at:
            raise OpsRefusal(
                "UPDATE_CONFLICT",
                "题目已更新，计划里的时间令牌已失效。",
                questionIds=[str(entry.question_id)],
                currentUpdatedAt=token,
            )
    return plan


def _confirm_one(questions, conn, entry):
    detail = questions.read(None, entry.question_id)
    content = writable(detail["content"])
    previous_points = [str(item) for item in content.get("knowledgePointIds") or []]
    content["knowledgePointIds"] = [str(item) for item in entry.point_ids]
    score = conn.execute(
        "SELECT default_score FROM public.questions WHERE id=%s", (entry.question_id,)
    ).fetchone()["default_score"]
    updated = questions.update(
        None,
        None,
        entry.question_id,
        DraftQuestionUpdateRequest.model_validate(
            {
                "content": content,
                "defaultScore": score,
                "expectedUpdatedAt": entry.expected_updated_at,
            }
        ),
    )
    confirmed = questions.change_status(
        None,
        None,
        entry.question_id,
        QuestionStatusRequest.model_validate(
            {"status": "active", "expectedUpdatedAt": updated["updatedAt"]}
        ),
    )
    result = {
        "id": str(confirmed["id"]),
        "previousStatus": "draft",
        "resultingStatus": confirmed["status"],
        "previousPointIds": previous_points,
        "knowledgePointIds": [str(item) for item in confirmed["content"]["knowledgePointIds"]],
        "action": "confirmed",
    }
    del detail, content, updated, confirmed
    return result


def _confirm_plan(joined, settings, plan, job_id, login):
    actor = _teacher_id(joined.connection, login)
    job = joined.connection.execute(
        """SELECT j.teacher_id, lower(u.login_name) AS login_name
           FROM public.question_import_jobs j
           JOIN public.users u ON u.id = j.teacher_id
           WHERE j.id = %s""",
        (job_id,),
    ).fetchone()
    if job is None:
        raise OpsRefusal("RESOURCE_NOT_FOUND", "导入批次不存在")
    same_login = job["login_name"] == login.casefold()
    owner = job["teacher_id"]
    del job
    if not same_login or owner != actor:
        raise OpsRefusal("LOGIN_MISMATCH", "登录名与批次教师不一致")
    _load_targets(joined.connection, plan, job_id, owner)
    before_counts = bank_counts(joined.connection)
    before = snapshot(joined.connection, [entry.question_id for entry in plan])
    questions = QuestionService(OperatorIdentity(joined, settings, login))
    changed = [_confirm_one(questions, joined.connection, entry) for entry in plan]
    fingerprints = assert_preserved(joined.connection, before)
    return {
        "command": "confirm",
        "jobId": str(job_id),
        "questions": changed,
        "created": [],
        "countsBefore": before_counts,
        "countsAfter": bank_counts(joined.connection),
        "fingerprints": fingerprints,
        "operationId": str(uuid4()),
    }


def _add_points(joined, settings, plan, login):
    _teacher_id(joined.connection, login)
    before_counts = bank_counts(joined.connection)
    before = snapshot(joined.connection, [])
    service = KnowledgeService(
        OperatorIdentity(joined, settings, login), settings.knowledge_maintainer_ids
    )
    created = []
    for model in plan.points:
        public = service.write(None, None, model, None)
        created.append(
            {
                "id": public["id"],
                "name": public["name"],
                "parentId": public["parentId"],
                "action": "insert",
            }
        )
        del public
    fingerprints = assert_preserved(joined.connection, before)
    return {
        "command": "kp-add",
        "approvalId": plan.approval_id,
        "approvedAt": plan.approved_at,
        "questions": [],
        "created": created,
        "countsBefore": before_counts,
        "countsAfter": bank_counts(joined.connection),
        "fingerprints": fingerprints,
        "operationId": str(uuid4()),
    }


def _audit_record(outcome, *, result):
    record = {
        "at": timestamp(datetime.now(UTC)),
        "operationId": outcome["operationId"],
        "command": outcome["command"],
        "login": outcome["login"],
        "apply": outcome["applied"],
        "planSha256": outcome["planSha256"],
        "result": result,
        "countsBefore": outcome["countsBefore"],
        "countsAfter": outcome["countsAfter"],
        "fingerprints": outcome["fingerprints"],
        "changedQuestionIds": [item["id"] for item in outcome["questions"]],
        "createdKnowledgePointIds": [item["id"] for item in outcome["created"]],
        "mediaFilesCreated": outcome["mediaFilesCreated"],
        "durationMs": outcome.get("durationMs"),
    }
    if outcome.get("jobId"):
        record["jobId"] = outcome["jobId"]
    if outcome.get("backupId"):
        record["backupId"] = outcome["backupId"]
        record["backupDatabase"] = outcome.get("backupDatabase")
        record["backupMedia"] = outcome.get("backupMedia")
    if outcome.get("approvalId"):
        record["approvalId"] = outcome["approvalId"]
        record["approvedAt"] = outcome["approvedAt"]
    return record


def _rollback_document(outcome, persisted):
    return {
        "operationId": outcome["operationId"],
        "command": outcome["command"],
        "persisted": persisted,
        "jobId": outcome.get("jobId"),
        "login": outcome["login"],
        "questions": outcome["questions"],
        "createdKnowledgePoints": outcome["created"],
        "mediaFilesCreated": outcome["mediaFilesCreated"],
        "note": "媒体路径只记录本命令新建的文件。已有媒体不删除。",
    }


def _public(outcome):
    body = {
        "ok": True,
        "applied": outcome["applied"],
        "command": outcome["command"],
        "operationId": outcome["operationId"],
        "login": outcome["login"],
        "questions": [
            {
                "id": item["id"],
                "previousStatus": item["previousStatus"],
                "resultingStatus": item["resultingStatus"],
                "knowledgePointIds": item["knowledgePointIds"],
            }
            for item in outcome["questions"]
        ],
        "createdKnowledgePoints": [
            {"id": item["id"], "name": item["name"], "parentId": item["parentId"]}
            for item in outcome["created"]
        ],
        "mediaFilesCreated": outcome["mediaFilesCreated"],
        "preserved": True,
        "backupId": outcome.get("backupId"),
        "audit": outcome.get("audit"),
        "rollback": outcome.get("rollback"),
    }
    if outcome.get("jobId"):
        body["jobId"] = outcome["jobId"]
    if outcome.get("approvalId"):
        body["approvalId"] = outcome["approvalId"]
    return {key: value for key, value in body.items() if value is not None}


def _refusal_audit(directory, *, command, login, plan_hash, job_id, failure):
    record = {
        "at": timestamp(datetime.now(UTC)),
        "command": command,
        "login": login,
        "apply": True,
        "planSha256": plan_hash,
        "result": "refused",
        "code": failure.code,
    }
    if job_id:
        record["jobId"] = str(job_id)
    try:
        append_jsonl(directory, record)
    except OSError:
        return


def _execute(settings, args, plan_hash, backup, audit_dir, operation):
    started = time.monotonic()
    media_before = media_files(settings.media_root)
    database = Database(settings)
    database.pool.open(wait=False)
    committed = False
    try:
        dry_report = None
        with service_transaction(database, rollback=not args.apply) as joined:
            outcome = operation(joined)
            after = media_files(settings.media_root)
            removed = sorted(media_before - after)
            if removed:
                raise OpsRefusal(
                    "MEDIA_CHANGED",
                    "媒体目录有文件消失，已回滚数据库。已有媒体不会被删除。",
                )
            outcome["mediaFilesCreated"] = sorted(after - media_before)
            outcome["applied"] = bool(args.apply)
            outcome["login"] = args.login
            outcome["planSha256"] = plan_hash
            outcome["durationMs"] = int((time.monotonic() - started) * 1000)
            if backup is not None:
                outcome["backupId"] = backup["id"]
                outcome["backupDatabase"] = backup["databasePath"]
                outcome["backupMedia"] = backup["mediaPath"]
            if args.apply:
                rollback_path = audit_dir / f"{outcome['operationId']}.rollback.json"
                write_json_file(
                    rollback_path, _rollback_document(outcome, "pending"), overwrite=False
                )
                audit_path = append_jsonl(audit_dir, _audit_record(outcome, result="pending"))
                outcome["rollback"] = str(rollback_path)
                outcome["audit"] = str(audit_path)
            else:
                dry_report = _public(outcome)
        if dry_report is not None:
            return dry_report
        committed = True
        write_json_file(
            Path(outcome["rollback"]), _rollback_document(outcome, True), overwrite=True
        )
        append_jsonl(audit_dir, _audit_record(outcome, result="committed"))
        return _public(outcome)
    except (OpsRefusal, ApiError) as failure:
        if args.apply and not committed:
            _refusal_audit(
                audit_dir,
                command=args.command,
                login=args.login,
                plan_hash=plan_hash,
                job_id=getattr(args, "job", None),
                failure=failure,
            )
        raise
    finally:
        database.pool.close()


def execute_confirm(settings, args, plan, plan_hash, backup, audit_dir):
    job_id = UUID(args.job)

    def operation(joined):
        return _confirm_plan(joined, settings, plan, job_id, args.login)

    return _execute(settings, args, plan_hash, backup, audit_dir, operation)


def execute_kp_add(settings, args, plan, plan_hash, backup, audit_dir):
    def operation(joined):
        return _add_points(joined, settings, plan, args.login)

    return _execute(settings, args, plan_hash, backup, audit_dir, operation)


def run_write(args):
    try:
        if not isinstance(args.login, str) or not _LOGIN.fullmatch(args.login):
            print("运维身份需要有效登录名。", file=sys.stderr)
            return 1
        if args.command == "confirm":
            plan, plan_hash = load_confirm_plan(args.plan)
        else:
            plan, plan_hash = load_point_plan(args.plan)
        backup = None
        audit_dir = None
        if args.apply:
            audit_dir = require_audit_dir(args.audit_dir)
            try:
                backup = load_backup(args.backup)
            except OpsRefusal as failure:
                _refusal_audit(
                    audit_dir,
                    command=args.command,
                    login=args.login,
                    plan_hash=plan_hash,
                    job_id=getattr(args, "job", None),
                    failure=failure,
                )
                raise
        settings = Settings.from_env()
        if args.command == "confirm":
            report = execute_confirm(settings, args, plan, plan_hash, backup, audit_dir)
        else:
            report = execute_kp_add(settings, args, plan, plan_hash, backup, audit_dir)
        _emit(report)
        return 0
    except OpsRefusal as failure:
        _emit(failure.public())
        return 1
    except ApiError as failure:
        _emit(_api_public(failure))
        return 1
    except Exception:  # noqa: BLE001 -- driver errors can echo a database URL
        print("运维操作失败，请检查数据库状态和本机配置。", file=sys.stderr)
        return 1
