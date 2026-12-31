"""Question workflows: strict ownership, server edit tokens and stable paper copies."""

from datetime import datetime

from pydantic import ValidationError

from ...errors import ApiError
from ..admin_accounts.audit import write_audit
from ..auth.service import timestamp, utcnow
from ..knowledge import repository as knowledge
from ..media import repository as media_repository
from ..papers.recent import recently_used_map, require_own_paper
from ..question_recognitions import quality_state
from ..question_recognitions import repository as recognitions
from . import repository
from .content import compact_face, media_ids, to_database, to_public, validate_content, writable
from .drafts import DraftQuestionCreateRequest, validate_draft_content
from .schemas import QuestionCreateRequest


def allowed_actions(status, *, can_edit=True):
    if not can_edit:
        return ["read"]
    return {
        "draft": ["read", "edit", "activate", "delete"],
        "active": ["read", "edit", "archive"],
        "archived": ["read", "restore"],
    }[status]


def detail(record, *, can_edit=True):
    content = to_public(record)
    explanation = record.get("explanation") or ""
    if explanation:
        content["explanation"] = explanation
    result = {
        "id": str(record["id"]),
        "content": content,
        "defaultScore": None if record["default_score"] is None else float(record["default_score"]),
        "status": record["status"],
        "createdBy": str(record["created_by"]),
        "createdAt": timestamp(record["created_at"]),
        "updatedAt": timestamp(record["updated_at"]),
        "allowedActions": allowed_actions(record["status"], can_edit=can_edit),
    }
    if record.get("recognition_context") is not None:
        result["recognition"] = record["recognition_context"]
    if record.get("import_matching") is not None:
        result["importMatching"] = record["import_matching"]
    if record.get("confirmed_at") is not None:
        result.update(
            confirmedBy=str(record["confirmed_by"]), confirmedAt=timestamp(record["confirmed_at"])
        )
    return result


def summary(record, *, include_face=False, can_edit=True):
    preview = "\n".join(block["text"] for block in record["stem"] if block["type"] == "text")
    if not preview.strip() and any(block["type"] == "image" for block in record["stem"]):
        preview = "图片题干"
    result = {
        "id": str(record["id"]),
        "questionType": record["question_type"],
        "subject": record["subject"],
        "stemPreview": preview[:240],
        **record["knowledge_projection"],
        "defaultScore": None if record["default_score"] is None else float(record["default_score"]),
        "status": record["status"],
        "updatedAt": timestamp(record["updated_at"]),
        "allowedActions": allowed_actions(record["status"], can_edit=can_edit),
    }
    if include_face:
        result["face"] = compact_face(record)
    return result


def check_updated(record, token):
    if record["updated_at"] != datetime.fromisoformat(token):
        raise ApiError("UPDATE_CONFLICT", current_updated_at=timestamp(record["updated_at"]))


def require_question(record):
    if record is None:
        raise ApiError("RESOURCE_NOT_FOUND")
    return record


def question_detail(
    conn,
    record,
    external_path_prefix="",
    *,
    recognition_archived=True,
    matching_available=False,
    can_edit=True,
):
    from ..question_import_jobs.service import question_context

    record["import_matching"] = question_context(
        conn, record, matching_available=matching_available
    )
    if record.get("recognition_job_id") and not recognition_archived:
        from ..question_recognitions.repository import question_context

        record["recognition_context"] = question_context(conn, record, external_path_prefix)
    return detail(knowledge.attach(conn, [record])[0], can_edit=can_edit)


def authorize_references(conn, actor_id, content, previous_ids=frozenset(), *, admin=False):
    requested = media_ids(content)
    records = media_repository.lock_references(conn, requested)
    if requested != set(records):
        raise ApiError("RESOURCE_NOT_FOUND")
    foreign = [
        media_id
        for media_id, record in records.items()
        if record["uploaded_by"] != actor_id and media_id not in previous_ids
    ]
    if not foreign:
        return
    # Administrators may reuse an image already stored on any bank question.
    if admin and media_repository.referenced_by_questions(
        conn, foreign, include_drafts=True
    ) >= set(foreign):
        return
    raise ApiError("RESOURCE_NOT_FOUND")


def draft_projection(conn, point_ids, subject, retained=frozenset()):
    return (
        knowledge.validate_selection(conn, point_ids, subject, retained)
        if point_ids
        else knowledge.projection([], [])
    )


def create_draft_record(
    conn, actor_id, content, default_score, *, recognition_job_id=None, source_item_key=None
):
    model = DraftQuestionCreateRequest.model_validate(
        {"content": content, "defaultScore": default_score}
    )
    content = model.content.model_dump(mode="json")
    validate_draft_content(content)
    authorize_references(conn, actor_id, content)
    draft_projection(conn, content["knowledgePointIds"], content["subject"])
    record = repository.create_draft(
        conn,
        to_database(content),
        model.defaultScore,
        actor_id,
        recognition_job_id,
        source_item_key,
    )
    knowledge.replace_links(conn, record["id"], content["knowledgePointIds"], actor_id)
    return repository.find_question(conn, record["id"])


def complete_model(model):
    # Preserve required-field validation for complete requests, even though the draft DTO has defaults.
    values = model.model_dump(exclude_unset=True)
    return QuestionCreateRequest.model_validate(
        {
            key: value
            for key, value in values.items()
            if key
            not in {"status", "expectedUpdatedAt", "qualityReview", "knowledgeMatchingReview"}
        }
    )


def lock_question_context(conn, question_id, *, recognition_archived=True):
    from ..question_import_jobs.repository import lock_linked

    initial = require_question(repository.find_question(conn, question_id))
    owner_id = initial["created_by"]
    lock_linked(conn, question_id, owner_id)
    job = None
    if initial.get("recognition_job_id"):
        job = recognitions.lock_job(conn, initial["recognition_job_id"], owner_id)
    record = require_question(repository.find_question(conn, question_id, lock=True))
    item = (
        next((i for i in job["items"] if i["itemKey"] == record["source_item_key"]), None)
        if job
        else None
    )
    if (
        not recognition_archived
        and record.get("recognition_job_id")
        and (
            item is None
            or item.get("questionId") != str(record["id"])
            or item.get("status") == "discarded"
        )
    ):
        # A broken source mapping must never turn an AI draft into an unguarded
        # manual draft. Keep both content and confirmation unchanged for repair.
        raise ApiError("DEPENDENCY_UNAVAILABLE")
    return record, job, item


class QuestionService:
    def __init__(self, auth):
        self.auth = auth

    def list(self, raw, filters):
        with self.auth.authorized(raw, teacher=True) as (conn, user, _):
            if (filters.includeRecentlyUsed or filters.hideRecentlyUsed) and not filters.subject:
                raise ApiError(
                    "VALIDATION_ERROR",
                    fields=[
                        {
                            "field": "subject",
                            "code": "required",
                            "message": "查看最近用过的题目时需要指定学科。",
                        }
                    ],
                )
            if filters.exceptPaperId is not None:
                require_own_paper(conn, user["id"], filters.exceptPaperId)
            total, records = repository.list_questions(conn, user, filters)
            can_edit = bool(user.get("is_admin"))
            attached = knowledge.attach(conn, records)
            recent = (
                recently_used_map(
                    conn,
                    user["id"],
                    filters.subject,
                    [record["id"] for record in attached],
                    filters.exceptPaperId,
                )
                if filters.includeRecentlyUsed
                else {}
            )
            items = []
            for record in attached:
                item = summary(record, include_face=filters.includeFace, can_edit=can_edit)
                if filters.includeRecentlyUsed:
                    item["recentlyUsed"] = recent.get(str(record["id"]))
                items.append(item)
            return {
                "items": items,
                "page": filters.page,
                "pageSize": filters.pageSize,
                "total": total,
                "permissions": {"canEdit": can_edit},
            }

    def catalog(self, raw, filters):
        with self.auth.authorized(raw, teacher=True) as (conn, user, _):
            return {"pointIds": repository.assigned_point_ids(conn, user, filters)}

    def read(self, raw, question_id):
        with self.auth.authorized(raw, teacher=True) as (conn, user, _):
            record = require_question(repository.find_question(conn, question_id))
            if record["status"] == "draft" and not user.get("is_admin"):
                raise ApiError("RESOURCE_NOT_FOUND")
            return question_detail(
                conn,
                record,
                self.auth.settings.external_path_prefix,
                recognition_archived=self.auth.settings.recognition_archived,
                matching_available=self.auth.settings.matching_enabled
                and bool(self.auth.settings.matching_api_key),
                can_edit=bool(user.get("is_admin")),
            )

    def create(self, raw, csrf, model):
        if getattr(model, "status", "active") == "draft":
            with self.auth.authorized(raw, csrf, check_write=True, teacher=True, admin=True) as (
                conn,
                user,
                _,
            ):
                record = create_draft_record(
                    conn, user["id"], model.content.model_dump(mode="json"), model.defaultScore
                )
                write_audit(
                    conn,
                    user["id"],
                    "question.create",
                    "question",
                    record["id"],
                    {"status": "draft"},
                )
                return question_detail(
                    conn,
                    record,
                    self.auth.settings.external_path_prefix,
                    recognition_archived=self.auth.settings.recognition_archived,
                    matching_available=self.auth.settings.matching_enabled
                    and bool(self.auth.settings.matching_api_key),
                )
        model = complete_model(model)
        content = model.content.model_dump(mode="json")
        validate_content(content)
        with self.auth.authorized(raw, csrf, check_write=True, teacher=True, admin=True) as (
            conn,
            user,
            _,
        ):
            authorize_references(conn, user["id"], content, admin=True)
            projection = knowledge.validate_selection(
                conn, content["knowledgePointIds"], content["subject"]
            )
            record = repository.create_question(
                conn, to_database(content), model.defaultScore, user["id"]
            )
            knowledge.replace_links(conn, record["id"], content["knowledgePointIds"], user["id"])
            record = repository.find_question(conn, record["id"])
            write_audit(
                conn,
                user["id"],
                "question.create",
                "question",
                record["id"],
                {"status": record["status"]},
            )
            return detail({**record, "knowledge_projection": projection})

    def update(self, raw, csrf, question_id, model):
        with self.auth.authorized(raw, csrf, check_write=True, teacher=True, admin=True) as (
            conn,
            user,
            _,
        ):
            record, job, item = lock_question_context(
                conn,
                question_id,
                recognition_archived=self.auth.settings.recognition_archived,
            )
            check_updated(record, model.expectedUpdatedAt)
            if record["status"] == "archived":
                raise ApiError("STATE_CONFLICT")
            review_request = getattr(model, "qualityReview", None)
            if review_request and self.auth.settings.recognition_archived:
                raise ApiError("RECOGNITION_ARCHIVED")
            is_draft = record["status"] == "draft"
            matching_review = getattr(model, "knowledgeMatchingReview", None)
            if matching_review is not None and not is_draft:
                raise ApiError("MATCHING_REVIEW_CONFLICT")
            if review_request and (not is_draft or item is None):
                raise ApiError("STATE_CONFLICT")
            if not is_draft:
                model = complete_model(model)
            content = model.content.model_dump(mode="json")
            (validate_draft_content if is_draft else validate_content)(content)
            from ..question_import_jobs.service import check_draft_scope

            if is_draft:
                check_draft_scope(conn, record, content, matching_review)
                from ..ai_import.hooks import check_web_scope

                check_web_scope(conn, record, content)
            authorize_references(
                conn, user["id"], content, media_ids(to_public(record)), admin=True
            )
            previous = knowledge.point_ids(conn, question_id)
            projection = (draft_projection if is_draft else knowledge.validate_selection)(
                conn, content["knowledgePointIds"], content["subject"], previous
            )
            record["knowledge_projection"] = projection
            old_content = {
                key: value
                for key, value in writable(to_public(knowledge.attach(conn, [record])[0])).items()
                if key != "explanation"
            }
            content_for_compare = {
                key: value for key, value in content.items() if key != "explanation"
            }
            kept_explanation = (
                content["explanation"]
                if "explanation" in model.content.model_fields_set
                else record["explanation"]
            )
            explanation_changed = kept_explanation != record["explanation"]
            changed = (
                old_content != content_for_compare or record["default_score"] != model.defaultScore
            )
            quality_changed = False
            if is_draft and item is not None and not self.auth.settings.recognition_archived:
                old_quality = quality_state.project(
                    old_content,
                    item.get("quality"),
                    observations=item.get("visualObservations"),
                    suggestions=item.get("suggestions"),
                    seed=f"{job['id']}:{item['itemKey']}",
                )
                candidate = item.get("suggestedQuality")
                if (
                    not isinstance(candidate, dict)
                    or candidate.get("contentHash") != quality_state.content_hash(content)
                    or item.get("basedOnUpdatedAt") != timestamp(record["updated_at"])
                ):
                    candidate = old_quality
                new_quality = quality_state.project(
                    content,
                    candidate,
                    observations=item.get("visualObservations"),
                    suggestions=item.get("suggestions"),
                )
                if review_request:
                    if item["status"] in {"pending", "running"}:
                        raise ApiError("STATE_CONFLICT")
                    new_quality = quality_state.record_resolution(
                        old_quality,
                        new_quality,
                        review_request,
                        actor_id=user["id"],
                        at=timestamp(utcnow()),
                    )
                quality_changed = changed or review_request is not None
                if quality_changed:
                    item["quality"] = new_quality
                    recognitions.update_items(conn, job["id"], job["items"])
            if not changed and not explanation_changed and not quality_changed:
                return question_detail(
                    conn,
                    record,
                    self.auth.settings.external_path_prefix,
                    recognition_archived=self.auth.settings.recognition_archived,
                    matching_available=self.auth.settings.matching_enabled
                    and bool(self.auth.settings.matching_api_key),
                )
            if (
                {key: value for key, value in old_content.items() if key != "knowledgePointIds"}
                != {
                    key: value
                    for key, value in content_for_compare.items()
                    if key != "knowledgePointIds"
                }
                or record["default_score"] != model.defaultScore
                or explanation_changed
            ):
                stored = to_database(content_for_compare)
                stored["explanation"] = kept_explanation
                repository.update_question(conn, question_id, stored, model.defaultScore)
            elif quality_changed:
                repository.touch_question(conn, question_id)
            knowledge.replace_links(
                conn, question_id, content["knowledgePointIds"], user["id"], previous
            )
            saved = repository.find_question(conn, question_id)
            if is_draft:
                from ..ai_import.hooks import on_web_update

                on_web_update(conn, saved, content)
            else:
                from ..ai_import.hooks import invalidate_linked_question

                invalidate_linked_question(conn, saved["id"])
            write_audit(
                conn,
                user["id"],
                "question.update",
                "question",
                question_id,
                {"status": saved["status"]},
            )
            return question_detail(
                conn,
                saved,
                self.auth.settings.external_path_prefix,
                recognition_archived=self.auth.settings.recognition_archived,
                matching_available=self.auth.settings.matching_enabled
                and bool(self.auth.settings.matching_api_key),
            )

    def change_status(self, raw, csrf, question_id, model):
        with self.auth.authorized(raw, csrf, check_write=True, teacher=True, admin=True) as (
            conn,
            user,
            _,
        ):
            record, job, item = lock_question_context(
                conn,
                question_id,
                recognition_archived=self.auth.settings.recognition_archived,
            )
            check_updated(record, model.expectedUpdatedAt)
            confirming_draft = record["status"] == "draft"
            if record["status"] == "draft":
                if model.status != "active":
                    raise ApiError("STATE_CONFLICT")
                content = writable(to_public(knowledge.attach(conn, [record])[0]))
                try:
                    complete = QuestionCreateRequest.model_validate(
                        {"content": content, "defaultScore": record["default_score"]}
                    )
                except ValidationError as failure:
                    raise ApiError(
                        "INVALID_QUESTION",
                        fields=[
                            {
                                "field": ".".join(str(part) for part in issue["loc"])[:200],
                                "code": "draft_incomplete",
                                "message": "请补齐此字段并核对题型规则后再确认为可用",
                            }
                            for issue in failure.errors(include_input=False, include_context=False)[
                                :100
                            ]
                        ],
                    ) from failure
                validate_content(complete.content.model_dump(mode="json"))
                authorize_references(conn, user["id"], content, media_ids(content))
                # Draft selections never receive the inactive historic-reference exemption.
                knowledge.validate_selection(conn, content["knowledgePointIds"], content["subject"])
                from ..question_import_jobs.service import check_draft_scope

                check_draft_scope(conn, record, content)
                from ..ai_import.hooks import check_web_scope

                check_web_scope(conn, record, content)
                if item is not None and not self.auth.settings.recognition_archived:
                    if item["status"] in {"pending", "running"}:
                        raise ApiError(
                            "QUESTION_REVIEW_REQUIRED",
                            fields=[
                                {
                                    "field": "recognition.quality",
                                    "code": "REVIEW_RUNNING",
                                    "message": "原图复核正在进行，请等待结果后确认。",
                                }
                            ],
                        )
                    current_quality = quality_state.project(
                        content,
                        item.get("quality"),
                        observations=item.get("visualObservations"),
                        suggestions=item.get("suggestions"),
                        seed=f"{job['id']}:{item['itemKey']}",
                    )
                    quality_state.require_confirmable(current_quality)
            if record["status"] != model.status:
                previous_status = record["status"]
                record = repository.change_status(conn, question_id, model.status)
                if confirming_draft and model.status == "active":
                    from ..ai_import.hooks import on_web_activate

                    on_web_activate(conn, record, user["id"])
                elif previous_status == "active" and model.status == "archived":
                    from ..ai_import.hooks import invalidate_linked_question

                    invalidate_linked_question(conn, question_id)
                write_audit(
                    conn,
                    user["id"],
                    "question.restore"
                    if model.status == "active" and previous_status == "archived"
                    else "question.archive"
                    if model.status == "archived"
                    else "question.activate",
                    "question",
                    question_id,
                    {"status": model.status},
                )
                from ..question_import_jobs import repository as import_jobs

                linked = import_jobs.linked(conn, question_id)
                if linked is not None and confirming_draft and model.status == "active":
                    # Preserve AI matching facts after teacher confirmation. A pending
                    # item is marked skipped, while matched/failed history remains visible.
                    if linked["status"] in {"queued", "running"}:
                        import_jobs.set_item(conn, linked["id"], status="confirmed")
                    from ..question_import_jobs.service import settle_job

                    matching_job = import_jobs.find_job(
                        conn, linked["job_id"], record["created_by"]
                    )
                    # Do not clear an unrelated item in flight's lease.
                    if not any(
                        i["status"] in {"queued", "running"}
                        for i in import_jobs.items(conn, linked["job_id"])
                    ):
                        settle_job(conn, matching_job)
            return question_detail(
                conn,
                record,
                self.auth.settings.external_path_prefix,
                recognition_archived=self.auth.settings.recognition_archived,
                matching_available=self.auth.settings.matching_enabled
                and bool(self.auth.settings.matching_api_key),
            )

    def delete(self, raw, csrf, question_id, token):
        with self.auth.authorized(raw, csrf, check_write=True, teacher=True, admin=True) as (
            conn,
            user,
            _,
        ):
            from ..question_import_jobs.repository import lock_linked

            initial = require_question(repository.find_question(conn, question_id))
            matching_job, _matching_item = lock_linked(conn, question_id, initial["created_by"])
            job_id = initial.get("recognition_job_id")
            if job_id:
                from ..question_recognitions.repository import lock_job

                lock_job(conn, job_id, initial["created_by"])
            record = require_question(repository.find_question(conn, question_id, lock=True))
            check_updated(record, token)
            if record["status"] != "draft":
                raise ApiError("STATE_CONFLICT")
            if job_id:
                from ..question_recognitions.repository import discard_item

                discard_item(conn, job_id, record["source_item_key"], question_id)
            from ..ai_import.hooks import on_web_delete

            on_web_delete(conn, question_id, user["id"])
            repository.delete_draft(conn, question_id)
            write_audit(conn, user["id"], "question.delete_draft", "question", question_id, {})
            from ..question_import_jobs import repository as import_jobs
            from ..question_import_jobs.service import settle_job

            if matching_job and not any(
                i["status"] in {"queued", "running"}
                for i in import_jobs.items(conn, matching_job["id"])
            ):
                settle_job(conn, matching_job)
            return {"id": str(question_id), "deleted": True}
