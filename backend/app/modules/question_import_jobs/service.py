"""Atomic ZIP-to-draft import and an independently resumable suggestion-only workflow."""

from datetime import timedelta
from uuid import uuid4

from ...errors import ApiError
from ..auth.service import timestamp, utcnow
from ..media import repository as media
from ..media import storage
from ..media.service import confirmed_abort
from ..question_imports import repository as receipts
from ..question_imports.service import QuestionImportService
from ..questions import repository as questions
from ..questions.content import to_database, to_public
from . import catalog, repository
from .package import parse_v3, validate_v3
from .provider import PROMPT_VERSION, MatchingFailure, MatchingProvider

PROVIDER_COOLDOWN = "MATCHING_PROVIDER_COOLDOWN"

ERRORS = {
    "MATCHING_RESULT_UNKNOWN": "本次调用结果不明，未自动重复计费；请核对后主动重试。",
    "MATCHING_PROVIDER_UNAVAILABLE": "AI服务返回失败，请稍后主动重试。",
    PROVIDER_COOLDOWN: "AI服务暂不可用，剩余题目已保留，后台会在等待后继续尝试。",
    "MATCHING_INVALID_RESULT": "AI建议未通过编号、结构或依据校验，请手动选择或主动重试。",
    "MATCHING_INPUT_TOO_LARGE": "本册目录或题目超过单次AI输入限制，请手动选择知识点。",
    "MATCHING_NO_CANDIDATES": "所选册书没有当前可用的具体知识点，请维护目录后重试。",
    "MATCHING_SCOPE_CHANGED": "所选册书或候选知识点已停用，请核对目录。",
    "MATCHING_FILE_UNAVAILABLE": "题目配图暂不可读取，请检查媒体存储。",
    "MATCHING_ACCOUNT_DISABLED": "教师账号已停用，匹配任务已停止。",
}


def error(code):
    return {"code": code, "message": ERRORS.get(code, "匹配未完成，请手动校对。")}


def provider_cooldown(job):
    return (job["error_json"] or {}).get("code") == PROVIDER_COOLDOWN


def recorded_usage(item, usage, run_id):
    """Keep known billed usage for every explicit run, including late non-adoptable results."""
    ledger = dict(item["usage_json"].get("runs", {}))
    ledger[str(run_id)] = usage
    active = ledger.get(str(item["run_id"]), {})
    return {
        **active,
        "runs": ledger,
        "totalCallCount": sum(value.get("callCount", 0) for value in ledger.values()),
        "totalKnownTokens": sum(value.get("total_tokens", 0) for value in ledger.values()),
        "hasUncertainUsage": any(value.get("uncertain", False) for value in ledger.values()),
    }


def item_public(item):
    return {
        "id": str(item["id"]),
        "importKey": item["import_key"],
        "sourceNumber": item["source_number"],
        "questionId": str(item["question_id"]) if item["question_id"] else None,
        "questionStatus": item.get("question_status"),
        "status": item["status"],
        "runId": str(item["run_id"]),
        "basedOnUpdatedAt": timestamp(item["based_on_updated_at"])
        if item["based_on_updated_at"]
        else None,
        "suggestions": item["suggestions_json"],
        "warnings": item["warnings_json"],
        "error": item["error_json"],
        "usage": item["usage_json"],
        "attemptCount": item["attempt_count"],
    }


def question_context(conn, record, *, matching_available=False):
    item = repository.linked(conn, record["id"])
    if item is None:
        return None
    job = repository.find_job(conn, item["job_id"], record["created_by"])
    if job is None:
        raise ApiError("DEPENDENCY_UNAVAILABLE")
    return {
        "jobId": str(job["id"]),
        "bookId": str(job["book_id"]),
        **{
            key: value
            for key, value in item_public(item).items()
            if key
            in {
                "importKey",
                "sourceNumber",
                "runId",
                "basedOnUpdatedAt",
                "status",
                "suggestions",
                "warnings",
                "error",
            }
        },
        "stale": item["based_on_updated_at"] != record["updated_at"],
        "matchingAvailable": matching_available,
    }


def check_draft_scope(conn, record, content, review=None):
    item = repository.linked(conn, record["id"])
    if item is None:
        if review:
            raise ApiError("MATCHING_REVIEW_CONFLICT")
        return
    job = repository.find_job(conn, item["job_id"], record["created_by"])
    if job is None:
        raise ApiError("DEPENDENCY_UNAVAILABLE")
    catalog.validate_scope(conn, job["book_id"], content["knowledgePointIds"], content["subject"])
    if review and (
        item["status"] != "matched"
        or item["run_id"] != review.runId
        or item["based_on_updated_at"] != record["updated_at"]
        or timestamp(item["based_on_updated_at"]) != review.basedOnUpdatedAt
    ):
        raise ApiError("MATCHING_REVIEW_CONFLICT")
    if review:
        previous = to_public(record)
        if any(
            content[key] != previous[key]
            for key in content
            if key not in {"knowledgePointIds", "explanation"}
        ):
            raise ApiError("MATCHING_REVIEW_CONFLICT")


def settle_job(conn, job):
    items = repository.items(conn, job["id"])
    current = [i for i in items if i["run_id"] == job["run_id"]]
    if any(i["status"] in {"queued", "running"} for i in current):
        if provider_cooldown(job):
            return job
        return repository.set_job(conn, job["id"], lease_until=None)
    # A partial rerun does not erase earlier matching facts from the other items.
    # Teacher-confirmed/skipped and discarded items are neither AI success nor failure.
    failures = sum(i["status"] == "failed" for i in items)
    matched = sum(i["status"] == "matched" for i in items)
    status = "completed" if not failures else "failed" if not matched else "partially_failed"
    return repository.set_job(
        conn,
        job["id"],
        status=status,
        lease_until=None,
        finished_at=utcnow(),
        error_json=None if provider_cooldown(job) else job["error_json"],
    )


class QuestionImportJobService:
    def __init__(self, auth, settings, *, provider=None):
        self.auth, self.settings = auth, settings
        self.provider = provider or MatchingProvider(settings)
        self.storage = QuestionImportService(auth, settings.media_root)

    @property
    def configured(self):
        return self.settings.matching_enabled and bool(self.settings.matching_api_key)

    def detail(self, conn, job, *, full=True):
        items = repository.items(conn, job["id"])
        b = catalog.book(conn, job["book_id"], require_active=False)
        result = {
            "id": str(job["id"]),
            "packageId": str(job["package_id"]),
            "bookId": str(b["id"]),
            "book": {
                "id": str(b["id"]),
                "name": b["name"],
                "subject": b["subject"],
                "gradeLevel": b["grade_level"],
                "volume": b["volume"],
            },
            "status": job["status"],
            "runId": str(job["run_id"]),
            "runKind": job["run_kind"],
            "questionCount": len(items),
            "mediaCount": job["media_count"],
            "matchedCount": sum(i["status"] == "matched" for i in items),
            "failedCount": sum(i["status"] == "failed" for i in items),
            "draftCount": sum(i["question_status"] == "draft" for i in items),
            "activeCount": sum(i["question_status"] == "active" for i in items),
            "discardedCount": sum(i["status"] == "discarded" for i in items),
            "createdAt": timestamp(job["created_at"]),
            "updatedAt": timestamp(job["updated_at"]),
            "error": error(PROVIDER_COOLDOWN) if provider_cooldown(job) else job["error_json"],
            "matchingAvailable": self.configured,
        }
        if full:
            result.update(
                items=[item_public(i) for i in items],
                model=job["model"],
                promptVersion=job["prompt_version"],
            )
        return result

    def _existing(self, conn, teacher_id, package, book_id):
        if receipts.find_receipt(conn, teacher_id, package.package_id) is not None:
            raise ApiError("IMPORT_PACKAGE_CONFLICT")
        job = repository.by_package(conn, teacher_id, package.package_id)
        if job is not None and (
            job["content_hash"] != package.content_hash or job["book_id"] != book_id
        ):
            raise ApiError("IMPORT_PACKAGE_CONFLICT")
        return job

    def create(self, raw, csrf, fileobj, book_id):
        finished = False
        try:
            with parse_v3(fileobj) as package:
                with self.auth.authorized(
                    raw, csrf, check_write=True, teacher=True, admin=True, touch=False
                ) as (conn, user, _):
                    teacher_id = user["id"]
                    existing = self._existing(conn, teacher_id, package, book_id)
                    if existing:
                        return {
                            "job": self.detail(conn, existing),
                            "replayed": True,
                            "createdQuestionCount": 0,
                            "createdMediaCount": 0,
                        }
                    selected = catalog.book(conn, book_id)
                validated = validate_v3(package, teacher_id, selected["subject"])
                with self.auth.authorized(raw, csrf, check_write=True, teacher=True, admin=True) as (
                    conn,
                    user,
                    _,
                ):
                    if user["id"] != teacher_id:
                        raise ApiError("SESSION_REVOKED")
                    existing = self._existing(conn, teacher_id, package, book_id)
                    if existing:
                        return {
                            "job": self.detail(conn, existing),
                            "replayed": True,
                            "createdQuestionCount": 0,
                            "createdMediaCount": 0,
                        }
                    catalog.book(conn, book_id)
                    job_id, run_id = uuid4(), uuid4()
                    job = repository.insert_job(
                        conn,
                        job_id,
                        teacher_id,
                        package,
                        book_id,
                        run_id,
                        self.settings.matching_model,
                        PROMPT_VERSION,
                    )
                    self.storage._store_media(package, validated.media, teacher_id, conn)
                    for source, model in zip(package.questions, validated.questions, strict=True):
                        content = model.content.model_dump(mode="json")
                        question = questions.create_draft(
                            conn, to_database(content), model.defaultScore, teacher_id
                        )
                        repository.insert_item(conn, uuid4(), job_id, source, question, run_id)
                    from ..admin_accounts.audit import write_audit

                    write_audit(
                        conn,
                        teacher_id,
                        "question.import",
                        "import_job",
                        job_id,
                        {"createdQuestionCount": len(package.questions)},
                    )
                    result = {
                        "job": self.detail(conn, job),
                        "replayed": False,
                        "createdQuestionCount": len(package.questions),
                        "createdMediaCount": len(package.media),
                    }
                    finished = True
                return result
        except Exception as failure:
            if finished and not confirmed_abort(failure):
                raise ApiError("DEPENDENCY_UNAVAILABLE") from None
            if isinstance(failure, (OSError, storage.InvalidStoragePath)):
                raise ApiError("DEPENDENCY_UNAVAILABLE") from None
            raise

    def list(self, raw, filters):
        with self.auth.authorized(raw, teacher=True, admin=True) as (conn, user, _):
            conditions, values = ["teacher_id=%s"], [user["id"]]
            for key, column in (("bookId", "book_id"), ("status", "status")):
                value = getattr(filters, key)
                if value is not None:
                    conditions.append(column + "=%s")
                    values.append(value)
            where = " AND ".join(conditions)
            total = conn.execute(
                "SELECT count(*) AS n FROM public.question_import_jobs WHERE " + where,
                tuple(values),
            ).fetchone()["n"]
            rows = conn.execute(
                "SELECT * FROM public.question_import_jobs WHERE "
                + where
                + " ORDER BY created_at DESC,id LIMIT %s OFFSET %s",
                tuple(values) + (filters.pageSize, (filters.page - 1) * filters.pageSize),
            ).fetchall()
            return {
                "items": [self.detail(conn, row, full=False) for row in rows],
                "page": filters.page,
                "pageSize": filters.pageSize,
                "total": total,
            }

    def read(self, raw, job_id):
        with self.auth.authorized(raw, teacher=True, admin=True) as (conn, user, _):
            job = repository.find_job(conn, job_id, user["id"])
            if job is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            return self.detail(conn, job)

    def rerun(self, raw, csrf, job_id, model):
        with self.auth.authorized(raw, csrf, check_write=True, teacher=True, admin=True) as (conn, user, _):
            job = repository.find_job(conn, job_id, user["id"], lock=True)
            if job is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            requests = job["run_requests"]
            requested = sorted(model.importKeys)
            old = requests.get(str(model.requestId))
            if old:
                if old["action"] != model.action or old["importKeys"] != requested:
                    raise ApiError("MATCHING_RUN_CONFLICT")
                return {
                    "job": self.detail(conn, job),
                    "replayed": True,
                    "acceptedRunId": old["runId"],
                }
            if job["status"] in {"queued", "running"}:
                raise ApiError("STATE_CONFLICT")
            if len(requests) >= 100:
                raise ApiError("MATCHING_RUN_LIMIT")
            if not self.configured:
                raise ApiError("MATCHING_NOT_CONFIGURED")
            catalog.book(conn, job["book_id"])
            items = repository.items(conn, job_id, lock=True)
            if requested and not set(requested) <= {i["import_key"] for i in items}:
                raise ApiError("VALIDATION_ERROR")
            selected = [
                i
                for i in items
                if (not requested or i["import_key"] in requested)
                and i["question_status"] == "draft"
                and i["status"] != "discarded"
                and (model.action == "rematch" or i["status"] == "failed")
            ]
            if not selected or requested and len(selected) != len(requested):
                raise ApiError("STATE_CONFLICT")
            run_id = uuid4()
            requests[str(model.requestId)] = {
                "runId": str(run_id),
                "action": model.action,
                "importKeys": requested,
            }
            for item in selected:
                repository.set_item(
                    conn, item["id"], status="queued", run_id=run_id, error_json=None
                )
            job = repository.set_job(
                conn,
                job_id,
                status="queued",
                run_id=run_id,
                run_kind=model.action,
                run_item_keys=[i["import_key"] for i in selected],
                run_requests=requests,
                error_json=None,
                lease_until=None,
                started_at=None,
                finished_at=None,
                model=self.settings.matching_model,
                prompt_version=PROMPT_VERSION,
            )
            return {"job": self.detail(conn, job), "replayed": False, "acceptedRunId": str(run_id)}

    def _finish(self, conn, job, *, retry_after=None):
        if retry_after is not None:
            previous_delay = (
                job["error_json"].get("delaySeconds", 0) if provider_cooldown(job) else 0
            )
            delay = max(retry_after, min(300, max(30, previous_delay * 2)))
            job = repository.set_job(
                conn,
                job["id"],
                status="queued",
                lease_until=utcnow() + timedelta(seconds=delay),
                error_json={**error(PROVIDER_COOLDOWN), "delaySeconds": delay},
            )
        elif provider_cooldown(job):
            job = repository.set_job(conn, job["id"], error_json=None)
        return settle_job(conn, job)

    def run_once(self):
        """Process at most one item/call group; stop can interrupt between questions."""
        if not self.configured:
            return 0
        with self.auth.db.transaction() as conn:
            initial = conn.execute(
                "SELECT id,teacher_id FROM public.question_import_jobs "
                "WHERE status IN ('queued','running') AND (lease_until IS NULL OR lease_until < clock_timestamp()) "
                "ORDER BY created_at,id LIMIT 1"
            ).fetchone()
        if initial is None:
            return 0
        with self.auth.db.transaction() as conn:
            teacher = conn.execute(
                "SELECT id,status,role FROM public.users WHERE id=%s FOR UPDATE",
                (initial["teacher_id"],),
            ).fetchone()
            job = repository.find_job(conn, initial["id"], initial["teacher_id"], lock=True)
            if (
                job["status"] not in {"queued", "running"}
                or job["lease_until"]
                and job["lease_until"] > utcnow()
            ):
                return 0
            items = repository.items(conn, job["id"], lock=True)
            current = [
                i
                for i in items
                if i["run_id"] == job["run_id"] and i["status"] in {"queued", "running"}
            ]
            if not teacher or teacher["status"] != "active" or teacher["role"] != "teacher":
                for i in current:
                    repository.set_item(
                        conn,
                        i["id"],
                        status="failed",
                        error_json=error("MATCHING_ACCOUNT_DISABLED"),
                    )
                self._finish(conn, job)
                return 1
            if any(i["status"] == "running" for i in current):
                # A process died or its lease expired. Do not silently repeat possibly billed work.
                for i in current:
                    if i["status"] != "running":
                        continue
                    repository.set_item(
                        conn,
                        i["id"],
                        status="failed",
                        error_json=error("MATCHING_RESULT_UNKNOWN"),
                        usage_json=recorded_usage(
                            i, {"callCount": 1, "uncertain": True}, i["run_id"]
                        ),
                    )
                self._finish(conn, job)
                return 1
            selected = next((i for i in current if i["question_status"] == "draft"), None)
            for i in current:
                if i["question_status"] != "draft":
                    repository.set_item(conn, i["id"], status="confirmed")
            if selected is None:
                self._finish(conn, job)
                return 1
            question = questions.find_question(conn, selected["question_id"], lock=True)
            try:
                candidates = catalog.candidates(conn, job["book_id"])
            except ApiError:
                candidates = []
            if not candidates:
                repository.set_item(
                    conn,
                    selected["id"],
                    status="failed",
                    error_json=error("MATCHING_NO_CANDIDATES"),
                )
                self._finish(conn, job)
                return 1
            content = to_public(question)
            content.pop("knowledgeGroups", None)
            content.pop("knowledgeTags", None)
            image_map = {}
            try:
                groups = [("stem", content["stem"])] + [
                    ("options." + o["id"] + ".content", o["content"]) for o in content["options"]
                ]
                for field, blocks in groups:
                    for index, block in enumerate(blocks):
                        if block["type"] == "image":
                            media_id = block["mediaId"]
                            if media_id in image_map:
                                image_map[media_id]["fields"].append(field + "." + str(index))
                                continue
                            if len(image_map) >= 4:
                                raise ValueError("Too many unique question images")
                            info = media.find_media(conn, block["mediaId"])
                            if info is None:
                                raise OSError("Missing image metadata")
                            image_map[media_id] = {
                                "mediaId": media_id,
                                "fields": [field + "." + str(index)],
                                "data": storage.read_original(
                                    self.settings.media_root,
                                    info["storage_key"],
                                    info["size_bytes"],
                                ),
                            }
            except (OSError, ValueError):
                repository.set_item(
                    conn,
                    selected["id"],
                    status="failed",
                    error_json=error("MATCHING_FILE_UNAVAILABLE"),
                )
                self._finish(conn, job)
                return 1
            selected = repository.set_item(
                conn,
                selected["id"],
                status="running",
                based_on_updated_at=question["updated_at"],
                attempt_count=selected["attempt_count"] + 1,
                error_json=None,
            )
            job = repository.set_job(
                conn,
                job["id"],
                status="running",
                lease_until=utcnow()
                + timedelta(seconds=self.settings.matching_timeout_seconds * 2 + 90),
                started_at=job["started_at"] or utcnow(),
                attempt_count=job["attempt_count"] + 1,
            )
        result, failure = None, None
        try:
            result = self.provider.match(content, candidates, list(image_map.values()))
        except MatchingFailure as exc:
            failure = exc
        except Exception:  # noqa: BLE001 -- no untrusted provider details are persisted
            failure = MatchingFailure("MATCHING_RESULT_UNKNOWN", calls=1)
        with self.auth.db.transaction() as conn:
            teacher = conn.execute(
                "SELECT id,status FROM public.users WHERE id=%s FOR UPDATE", (job["teacher_id"],)
            ).fetchone()
            locked = repository.find_job(conn, job["id"], job["teacher_id"], lock=True)
            rows = repository.items(conn, job["id"], lock=True)
            item = next(i for i in rows if i["id"] == selected["id"])
            paid_usage = result["usage"] if result is not None else failure.usage
            if locked["run_id"] != job["run_id"] or item["run_id"] != selected["run_id"]:
                repository.set_item(
                    conn,
                    item["id"],
                    usage_json=recorded_usage(item, paid_usage, selected["run_id"]),
                )
                return 1
            if item["status"] != "running":
                # Deleting/confirming a draft does not erase usage from a completed billed call.
                repository.set_item(
                    conn,
                    item["id"],
                    usage_json=recorded_usage(item, paid_usage, selected["run_id"]),
                )
                if locked["attempt_count"] == job["attempt_count"]:
                    self._finish(conn, locked, retry_after=failure.retry_after if failure else None)
                return 1
            question = (
                questions.find_question(conn, item["question_id"], lock=True)
                if item["question_id"]
                else None
            )
            if question is None or question["status"] != "draft":
                if question:
                    repository.set_item(
                        conn,
                        item["id"],
                        status="confirmed",
                        usage_json=recorded_usage(item, paid_usage, selected["run_id"]),
                    )
                self._finish(conn, locked, retry_after=failure.retry_after if failure else None)
                return 1
            if teacher["status"] != "active":
                failure = MatchingFailure(
                    "MATCHING_ACCOUNT_DISABLED",
                    calls=paid_usage.get("callCount", 0),
                    usage=paid_usage,
                )
            if failure:
                repository.set_item(
                    conn,
                    item["id"],
                    status="failed",
                    error_json=error(failure.code),
                    usage_json=recorded_usage(item, failure.usage, selected["run_id"]),
                )
            else:
                # Revalidate active scope after the network call; suggestions never become links.
                try:
                    catalog.validate_scope(
                        conn,
                        job["book_id"],
                        [s["knowledgePointId"] for s in result["suggestions"]],
                        question["subject"],
                    )
                    if result["suggestions"]:
                        from ..knowledge.repository import validate_selection

                        validate_selection(
                            conn,
                            [s["knowledgePointId"] for s in result["suggestions"]],
                            question["subject"],
                        )
                except ApiError:
                    repository.set_item(
                        conn,
                        item["id"],
                        status="failed",
                        error_json=error("MATCHING_SCOPE_CHANGED"),
                        usage_json=recorded_usage(item, result["usage"], selected["run_id"]),
                    )
                else:
                    repository.set_item(
                        conn,
                        item["id"],
                        status="matched",
                        suggestions_json=result["suggestions"],
                        warnings_json=result["warnings"],
                        usage_json=recorded_usage(item, result["usage"], selected["run_id"]),
                        error_json=None,
                    )
            self._finish(conn, locked, retry_after=failure.retry_after if failure else None)
        return 1
