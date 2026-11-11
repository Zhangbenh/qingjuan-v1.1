"""Question workflows: strict ownership, server edit tokens and stable paper copies."""

from datetime import datetime

from ...errors import ApiError
from ..auth.service import timestamp
from ..media import repository as media_repository
from . import repository
from .content import media_ids, to_database, to_public, validate_content


def allowed_actions(status):
    return ["read", "edit", "archive"] if status == "active" else ["read", "restore"]


def detail(record):
    return {
        "id": str(record["id"]),
        "content": to_public(record),
        "defaultScore": float(record["default_score"]),
        "status": record["status"],
        "createdBy": str(record["created_by"]),
        "createdAt": timestamp(record["created_at"]),
        "updatedAt": timestamp(record["updated_at"]),
        "allowedActions": allowed_actions(record["status"]),
    }


def summary(record):
    preview = "\n".join(block["text"] for block in record["stem"] if block["type"] == "text")
    if not preview.strip() and any(block["type"] == "image" for block in record["stem"]):
        preview = "图片题干"
    return {
        "id": str(record["id"]),
        "questionType": record["question_type"],
        "subject": record["subject"],
        "stemPreview": preview[:240],
        "knowledgeTags": record["knowledge_tags"],
        "defaultScore": float(record["default_score"]),
        "status": record["status"],
        "updatedAt": timestamp(record["updated_at"]),
        "allowedActions": allowed_actions(record["status"]),
    }


def check_updated(record, token):
    if record["updated_at"] != datetime.fromisoformat(token):
        raise ApiError("UPDATE_CONFLICT", current_updated_at=timestamp(record["updated_at"]))


def require_question(record):
    if record is None:
        raise ApiError("RESOURCE_NOT_FOUND")
    return record


def authorize_references(conn, actor_id, content, previous_ids=frozenset()):
    requested = media_ids(content)
    records = media_repository.lock_references(conn, requested)
    if requested != set(records) or any(
        record["uploaded_by"] != actor_id and media_id not in previous_ids
        for media_id, record in records.items()
    ):
        raise ApiError("RESOURCE_NOT_FOUND")


class QuestionService:
    def __init__(self, auth):
        self.auth = auth

    def list(self, raw, filters):
        with self.auth.authorized(raw, teacher=True) as (conn, user, _):
            total, records = repository.list_questions(conn, user["id"], filters)
            return {
                "items": [summary(record) for record in records],
                "page": filters.page,
                "pageSize": filters.pageSize,
                "total": total,
            }

    def read(self, raw, question_id):
        with self.auth.authorized(raw, teacher=True) as (conn, user, _):
            return detail(require_question(repository.find_question(conn, question_id, user["id"])))

    def create(self, raw, csrf, model):
        content = model.content.model_dump(mode="json")
        validate_content(content)
        with self.auth.authorized(raw, csrf, check_write=True, teacher=True) as (conn, user, _):
            authorize_references(conn, user["id"], content)
            return detail(
                repository.create_question(
                    conn, to_database(content), model.defaultScore, user["id"]
                )
            )

    def update(self, raw, csrf, question_id, model):
        content = model.content.model_dump(mode="json")
        validate_content(content)
        with self.auth.authorized(raw, csrf, check_write=True, teacher=True) as (conn, user, _):
            record = require_question(
                repository.find_question(conn, question_id, user["id"], lock=True)
            )
            check_updated(record, model.expectedUpdatedAt)
            if record["status"] != "active":
                raise ApiError("STATE_CONFLICT")
            # Only the server's locked old question can grandfather an existing reference.
            authorize_references(conn, user["id"], content, media_ids(to_public(record)))
            if to_public(record) == content and record["default_score"] == model.defaultScore:
                return detail(record)
            return detail(
                repository.update_question(
                    conn, question_id, to_database(content), model.defaultScore
                )
            )

    def change_status(self, raw, csrf, question_id, model):
        with self.auth.authorized(raw, csrf, check_write=True, teacher=True) as (conn, user, _):
            record = require_question(
                repository.find_question(conn, question_id, user["id"], lock=True)
            )
            check_updated(record, model.expectedUpdatedAt)
            if record["status"] != model.status:
                record = repository.change_status(conn, question_id, model.status)
            return detail(record)
