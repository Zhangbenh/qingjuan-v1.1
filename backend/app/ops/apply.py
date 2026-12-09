"""confirm, kp-add and import. The whole plan stays inside one service_transaction.

Service methods commit when they own the connection. Joining them onto one
outer transaction is what makes dry-run and the preservation check able to
roll every write back. Image files are outside that transaction. import records
keys it can prove it created, deletes those keys after a dry-run or a failed
apply, and leaves every other file. Read-only commands do not import this module.
"""

import hashlib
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
from ..modules.media.images import inspect_image
from ..modules.question_import_jobs.package import parse_v3
from ..modules.question_import_jobs.service import QuestionImportJobService
from ..modules.question_imports.package import MAX_ZIP_BYTES
from ..modules.question_imports.service import media_id_for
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
    remove_proven_media,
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
        for key in ("backupArchive", "backupDatabase", "backupMedia"):
            if outcome.get(key):
                record[key] = outcome[key]
    if outcome.get("approvalId"):
        record["approvalId"] = outcome["approvalId"]
        record["approvedAt"] = outcome["approvedAt"]
    if outcome["command"] == "import":
        record["packageId"] = outcome["packageId"]
        record["replayed"] = outcome["replayed"]
        record["createdQuestionCount"] = outcome["createdQuestionCount"]
        record["createdMediaCount"] = outcome["createdMediaCount"]
    return record


def _rollback_document(outcome, persisted):
    document = {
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
    if outcome.get("mediaFilesUnproven"):
        document["mediaFilesUnproven"] = outcome["mediaFilesUnproven"]
    return document


def _public(outcome):
    if outcome["command"] == "import":
        questions = [
            {
                "id": item["id"],
                "importKey": item["importKey"],
                "status": item["resultingStatus"],
            }
            for item in outcome["questions"]
        ]
    else:
        questions = [
            {
                "id": item["id"],
                "previousStatus": item["previousStatus"],
                "resultingStatus": item["resultingStatus"],
                "knowledgePointIds": item["knowledgePointIds"],
            }
            for item in outcome["questions"]
        ]
    body = {
        "ok": True,
        "applied": outcome["applied"],
        "command": outcome["command"],
        "operationId": outcome["operationId"],
        "login": outcome["login"],
        "questions": questions,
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
    if outcome["command"] == "import":
        body["packageId"] = outcome["packageId"]
        body["bookId"] = outcome["bookId"]
        body["replayed"] = outcome["replayed"]
        body["createdQuestionCount"] = outcome["createdQuestionCount"]
        body["createdMediaCount"] = outcome["createdMediaCount"]
        body["mediaFilesKept"] = outcome["applied"]
    if outcome.get("mediaFilesUnproven"):
        body["mediaFilesUnproven"] = outcome["mediaFilesUnproven"]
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


def _remember_backup(outcome, backup):
    if backup is None:
        return
    outcome["backupId"] = backup["id"]
    if backup.get("archivePath"):
        outcome["backupArchive"] = backup["archivePath"]
    if backup.get("databasePath"):
        outcome["backupDatabase"] = backup["databasePath"]
    if backup.get("mediaPath"):
        outcome["backupMedia"] = backup["mediaPath"]


def _execute(settings, args, plan_hash, backup, audit_dir, operation, media_state=None):
    started = time.monotonic()
    media_before = media_files(settings.media_root)
    media_state = media_state if media_state is not None else {}
    database = Database(settings)
    database.pool.open(wait=False)
    committed = False
    dry_report = None
    try:
        with service_transaction(database, rollback=not args.apply) as joined:
            outcome = operation(joined)
            after = media_files(settings.media_root)
            disappeared = sorted(media_before - after)
            if disappeared:
                raise OpsRefusal(
                    "MEDIA_CHANGED",
                    "媒体目录有文件消失，已回滚数据库。已有媒体不会被删除。",
                )
            fresh = after - media_before
            proven = media_state.get("proven")
            if proven is None:
                outcome["mediaFilesCreated"] = sorted(fresh)
            else:
                outcome["mediaFilesCreated"] = sorted(fresh & set(proven))
                unproven = sorted(fresh - set(proven))
                if unproven:
                    outcome["mediaFilesUnproven"] = unproven
            outcome["applied"] = bool(args.apply)
            outcome["login"] = args.login
            outcome["planSha256"] = plan_hash
            outcome["durationMs"] = int((time.monotonic() - started) * 1000)
            _remember_backup(outcome, backup)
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
        pending = sys.exc_info()[1]
        try:
            proven = media_state.get("proven")
            if not committed and proven is not None:
                fresh = media_files(settings.media_root) - media_before
                removed = remove_proven_media(settings.media_root, sorted(fresh & set(proven)))
                still = sorted((fresh & set(proven)) - set(removed))
                if dry_report is not None and pending is None:
                    dry_report["mediaFilesRemoved"] = removed
                    dry_report["mediaFilesCreated"] = still
                    dry_report["mediaFilesKept"] = False
                if still and pending is None:
                    raise OpsRefusal(
                        "MEDIA_CLEANUP_FAILED", "演练或失败提交新建的媒体文件未能删除。"
                    )
        except OSError:
            if pending is None:
                raise OpsRefusal(
                    "MEDIA_CLEANUP_FAILED", "演练或失败提交新建的媒体文件未能删除。"
                ) from None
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


def load_import_package(path):
    file = Path(path)
    if not file.is_file():
        raise OpsRefusal("PACKAGE_FILE_UNREADABLE", "导入包文件不存在或无法读取")
    digest = hashlib.sha256()
    size = 0
    try:
        with file.open("rb") as handle:
            while chunk := handle.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_ZIP_BYTES:
                    raise OpsRefusal("PAYLOAD_TOO_LARGE", "导入包超过大小限制。")
                digest.update(chunk)
    except OSError:
        raise OpsRefusal("PACKAGE_FILE_UNREADABLE", "导入包文件不存在或无法读取") from None
    return file, digest.hexdigest()


def predicted_media_keys(package_path, teacher_id):
    """Storage keys validate_v3 would derive for this teacher and this package."""
    keys = set()
    try:
        with package_path.open("rb") as handle, parse_v3(handle) as package:
            ids = media_id_for(teacher_id, package)
            for path, media in package.media.items():
                try:
                    _mime, extension = inspect_image(media.path.read_bytes())
                except ApiError:
                    continue
                media_id = ids[path]
                keys.add(f"{media_id.hex[:2]}/{media_id}.{extension}")
    except OSError:
        raise OpsRefusal("PACKAGE_FILE_UNREADABLE", "导入包文件不存在或无法读取") from None
    return keys


def _import_package(joined, settings, package_path, book_id, login, media_state):
    actor = _teacher_id(joined.connection, login)
    media_state["proven"] = predicted_media_keys(package_path, actor)
    before_counts = bank_counts(joined.connection)
    before = snapshot(joined.connection, [])
    service = QuestionImportJobService(OperatorIdentity(joined, settings, login), settings)
    with package_path.open("rb") as handle:
        created = service.create("not-a-session", "not-a-csrf-token", handle, book_id)
    fingerprints = assert_preserved(joined.connection, before)
    job = created["job"]
    questions = []
    for item in job.get("items") or []:
        question_id = item.get("questionId")
        if not question_id:
            continue
        questions.append(
            {
                "id": question_id,
                "importKey": item.get("importKey"),
                "resultingStatus": item.get("questionStatus") or "draft",
                "action": "imported",
            }
        )
    return {
        "command": "import",
        "jobId": job["id"],
        "packageId": job["packageId"],
        "bookId": job["bookId"],
        "replayed": created["replayed"],
        "createdQuestionCount": created["createdQuestionCount"],
        "createdMediaCount": created["createdMediaCount"],
        "questions": questions,
        "created": [],
        "countsBefore": before_counts,
        "countsAfter": bank_counts(joined.connection),
        "fingerprints": fingerprints,
        "operationId": str(uuid4()),
    }


def execute_import(settings, args, package_path, plan_hash, backup, audit_dir):
    media_state = {}
    book_id = UUID(args.book)

    def operation(joined):
        return _import_package(joined, settings, package_path, book_id, args.login, media_state)

    return _execute(settings, args, plan_hash, backup, audit_dir, operation, media_state)


def run_write(args):
    try:
        if not isinstance(args.login, str) or not _LOGIN.fullmatch(args.login):
            print("运维身份需要有效登录名。", file=sys.stderr)
            return 1
        if args.command == "confirm":
            plan, plan_hash = load_confirm_plan(args.plan)
        elif args.command == "kp-add":
            plan, plan_hash = load_point_plan(args.plan)
        else:
            plan, plan_hash = load_import_package(args.package)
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
        elif args.command == "kp-add":
            report = execute_kp_add(settings, args, plan, plan_hash, backup, audit_dir)
        else:
            report = execute_import(settings, args, plan, plan_hash, backup, audit_dir)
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
