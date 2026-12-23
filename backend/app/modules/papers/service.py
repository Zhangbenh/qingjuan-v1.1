"""Atomic manual composition: independent snapshots, edit tokens and historical media pools."""

from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from ...access import is_admin, sees_others
from ...errors import ApiError
from ..auth.service import timestamp, utcnow
from ..knowledge import repository as knowledge
from ..media import repository as media_repository
from ..questions.content import media_ids, to_database, to_public, validate_content, writable
from . import repository


def actions(status, task_refs, *, read_only=False):
    if read_only:
        return ["read"]
    if status == "draft":
        result = ["read", "edit", "copy", "archive"]
        if not task_refs:
            result.append("delete")
        return result
    return ["read", "copy", "archive"] if status == "locked" else ["read", "copy"]


def summary(record, *, count=None, total=None, task_refs=None, viewer_id=None):
    read_only = viewer_id is not None and record.get("created_by") not in (None, viewer_id)
    result = {
        "id": str(record["id"]),
        "title": record["title"],
        "subject": record["subject"],
        "description": record["description"],
        "gradeLevel": record.get("grade_level"),
        "status": record["status"],
        "questionCount": record["question_count"] if count is None else count,
        "fullScore": float(record["full_score"] if total is None else total),
        "createdAt": timestamp(record["created_at"]),
        "updatedAt": timestamp(record["updated_at"]),
        "allowedActions": actions(
            record["status"],
            record["has_tasks"] if task_refs is None else task_refs,
            read_only=read_only,
        ),
    }
    if read_only:
        result["readOnly"] = True
        result["createdByName"] = record.get("created_by_name") or ""
    return result


def dumped_content(item):
    return item.content.model_dump(mode="json", exclude={"explanation"})


def detail(record, items, *, task_refs, explanations=None, viewer_id=None):
    result = summary(
        record,
        count=len(items),
        total=sum((item["score"] for item in items), Decimal(0)),
        task_refs=task_refs,
        viewer_id=viewer_id,
    )
    result["createdBy"] = str(record["created_by"])
    result["items"] = []
    for item in sorted(items, key=lambda row: row["sort_order"]):
        snapshot = item["question_snapshot"]
        value = {
            "paperItemId": str(item["id"]),
            "sourceQuestionId": None
            if item["source_question_id"] is None
            else str(item["source_question_id"]),
            "order": item["sort_order"],
            "score": float(item["score"]),
            "content": to_public(snapshot),
        }
        if explanation := snapshot.get("explanation"):
            value["explanation"] = explanation
        question_text = (explanations or {}).get(item["source_question_id"], "")
        if isinstance(question_text, str) and question_text.strip():
            value["explanationFromQuestion"] = True
        result["items"].append(value)
    return result


def require_paper(record):
    if record is None:
        raise ApiError("RESOURCE_NOT_FOUND")
    return record


def check_updated(record, token):
    if record["updated_at"] != datetime.fromisoformat(token):
        raise ApiError("UPDATE_CONFLICT", current_updated_at=timestamp(record["updated_at"]))


def validate_items(items, subject, old_by_id):
    keys, ids, orders = [], [], []
    for item in items:
        if item.paperItemId is None:
            keys.append(item.clientItemKey)
        else:
            ids.append(item.paperItemId)
            old = old_by_id.get(item.paperItemId)
            if old is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            if item.sourceQuestionId != old["source_question_id"]:
                raise ApiError("VALIDATION_ERROR")
        orders.append(item.order)
        content = dumped_content(item)
        validate_content(content)
        if content["subject"] != subject:
            raise ApiError("INVALID_QUESTION")
    if (
        len(keys) != len(set(keys))
        or len(ids) != len(set(ids))
        or sorted(orders) != list(range(1, len(items) + 1))
    ):
        raise ApiError("VALIDATION_ERROR")


def authorize_inputs(conn, actor_id, subject, items, old_items):
    new_source_ids = {
        item.sourceQuestionId
        for item in items
        if item.paperItemId is None and item.sourceQuestionId is not None
    }
    source_ids = {item.sourceQuestionId for item in items if item.sourceQuestionId is not None}
    sources = repository.lock_source_questions(conn, source_ids)
    if not new_source_ids <= set(sources):
        raise ApiError("RESOURCE_NOT_FOUND")
    for source_id in new_source_ids:
        source = sources[source_id]
        if source["status"] != "active":
            raise ApiError("STATE_CONFLICT")
        if source["subject"] != subject:
            raise ApiError("INVALID_QUESTION")
    snapshots = {}
    old_by_id = {row["id"]: row for row in old_items}
    for item in items:
        content = dumped_content(item)
        old = old_by_id.get(item.paperItemId)
        previous = old["question_snapshot"] if old else None
        source = sources.get(item.sourceQuestionId) if old is None else None
        snapshot = knowledge_snapshot(conn, content, previous, source)
        source_row = sources.get(item.sourceQuestionId)
        question_text = source_row["explanation"] if source_row is not None else ""
        if not isinstance(question_text, str):
            question_text = ""
        paper_text = (
            item.explanation
            if "explanation" in item.model_fields_set
            else (previous or {}).get("explanation", "")
        )
        body_changed = previous is None or (
            item.order != old["sort_order"]
            or item.score != old["score"]
            or content != writable(to_public(previous))
        )
        if previous is None or body_changed:
            chosen = question_text if question_text.strip() else paper_text
        elif question_text.strip():
            chosen = previous.get("explanation", "")
        else:
            chosen = paper_text
        if chosen:
            snapshot["explanation"] = chosen
        snapshots[id(item)] = snapshot
    old_pool = (
        set().union(*(media_ids(row["question_snapshot"]) for row in old_items))
        if old_items
        else set()
    )
    requested = (
        set().union(*(media_ids(dumped_content(item)) for item in items))
        if items
        else set()
    )
    files = media_repository.lock_references(conn, requested)
    if requested != set(files):
        raise ApiError("RESOURCE_NOT_FOUND")
    bank = media_repository.referenced_by_questions(conn, requested, include_drafts=False)
    for item in items:
        source = sources.get(item.sourceQuestionId)
        allowed = old_pool | bank | (media_ids(to_public(source)) if source is not None else set())
        for media_id in media_ids(dumped_content(item)):
            if files[media_id]["uploaded_by"] != actor_id and media_id not in allowed:
                raise ApiError("RESOURCE_NOT_FOUND")
    return snapshots


def knowledge_snapshot(conn, content, previous=None, source=None):
    ids = content["knowledgePointIds"]
    old_knowledge = previous.get("knowledge_snapshot") if previous else None
    old_ids = set(old_knowledge["knowledgePointIds"]) if old_knowledge else set()
    if previous and set(ids) == old_ids and content["subject"] == previous["subject"]:
        result = to_database(content)
        result.pop("explanation", None)
        result["knowledge_tags"] = previous["knowledge_tags"]
        if old_knowledge is not None:
            result["knowledge_snapshot"] = old_knowledge
        return result
    retained = {UUID(value) for value in old_ids}
    if source is not None:
        retained = knowledge.point_ids(conn, source["id"])
    projected = knowledge.validate_selection(conn, ids, content["subject"], retained)
    snapshot = {"version": 1, **projected, "capturedAt": timestamp(utcnow())}
    result = to_database(content)
    result.pop("explanation", None)
    result["knowledge_tags"] = projected["knowledgeTags"]
    result["knowledge_snapshot"] = snapshot
    return result


def same_item(item, old, snapshot):
    previous = old["question_snapshot"]
    return (
        item.order == old["sort_order"]
        and item.score == old["score"]
        and item.sourceQuestionId == old["source_question_id"]
        and dumped_content(item) == writable(to_public(previous))
        and snapshot.get("explanation", "") == previous.get("explanation", "")
    )


def render(conn, record, items, *, task_refs, viewer_id=None):
    return detail(
        record,
        items,
        task_refs=task_refs,
        explanations=repository.source_explanations(conn, items),
        viewer_id=viewer_id,
    )


class PaperService:
    def __init__(self, auth):
        self.auth = auth

    def list(self, raw, filters):
        with self.auth.authorized(raw, teacher=True) as (conn, user, _):
            total, records = repository.list_papers(
                conn, user["id"], filters, include_others=sees_others(user, filters)
            )
            return {
                "items": [summary(record, viewer_id=user["id"]) for record in records],
                "page": filters.page,
                "pageSize": filters.pageSize,
                "total": total,
            }

    def read(self, raw, paper_id):
        with self.auth.authorized(raw, teacher=True) as (conn, user, _):
            record = require_paper(
                repository.find_paper(
                    conn,
                    paper_id,
                    user["id"],
                    lock="share",
                    include_others=is_admin(user),
                )
            )
            return render(
                conn,
                record,
                repository.list_items(conn, paper_id),
                task_refs=repository.has_tasks(conn, paper_id),
                viewer_id=user["id"],
            )

    def create(self, raw, csrf, model):
        with self.auth.authorized(raw, csrf, check_write=True, teacher=True) as (conn, user, _):
            validate_items(model.items, model.subject, {})
            snapshots = authorize_inputs(conn, user["id"], model.subject, model.items, [])
            paper = repository.create_paper(
                conn,
                model.title,
                model.subject,
                model.description,
                user["id"],
                model.gradeLevel,
            )
            rows, mapping = [], []
            for item in sorted(model.items, key=lambda value: value.order):
                row = repository.create_item(
                    conn,
                    paper["id"],
                    uuid4(),
                    item.sourceQuestionId,
                    item.order,
                    item.score,
                    snapshots[id(item)],
                )
                rows.append(row)
                mapping.append({"clientItemKey": item.clientItemKey, "paperItemId": str(row["id"])})
            return {"paper": render(conn, paper, rows, task_refs=False), "itemIdMap": mapping}

    def save(self, raw, csrf, paper_id, model):
        with self.auth.authorized(raw, csrf, check_write=True, teacher=True) as (conn, user, _):
            paper = require_paper(repository.find_paper(conn, paper_id, user["id"], lock=True))
            check_updated(paper, model.expectedUpdatedAt)
            if paper["status"] != "draft":
                raise ApiError("PAPER_LOCKED")
            old_items = repository.list_items(conn, paper_id, lock=True)
            old_by_id = {row["id"]: row for row in old_items}
            validate_items(model.items, model.subject, old_by_id)
            snapshots = authorize_inputs(conn, user["id"], model.subject, model.items, old_items)
            next_grade = (
                model.gradeLevel
                if "gradeLevel" in model.model_fields_set
                else paper.get("grade_level")
            )
            metadata_same = (
                paper["title"],
                paper["subject"],
                paper["description"],
                paper.get("grade_level"),
            ) == (
                model.title,
                model.subject,
                model.description,
                next_grade,
            )
            if (
                metadata_same
                and len(model.items) == len(old_items)
                and all(
                    item.paperItemId is not None
                    and same_item(item, old_by_id[item.paperItemId], snapshots[id(item)])
                    for item in model.items
                )
            ):
                return {
                    "paper": render(
                        conn, paper, old_items, task_refs=repository.has_tasks(conn, paper_id)
                    ),
                    "itemIdMap": [],
                }
            repository.defer_item_order(conn)
            rebuilding = paper["subject"] != model.subject
            retained = {item.paperItemId for item in model.items if item.paperItemId is not None}
            for old in old_items:
                if rebuilding or old["id"] not in retained:
                    repository.delete_item(conn, old["id"])
            if rebuilding:
                repository.change_subject(conn, paper_id, model.subject)
            mapping = []
            for item in sorted(model.items, key=lambda value: value.order):
                content = snapshots[id(item)]
                if item.paperItemId is None:
                    row = repository.create_item(
                        conn,
                        paper_id,
                        uuid4(),
                        item.sourceQuestionId,
                        item.order,
                        item.score,
                        content,
                    )
                    mapping.append(
                        {"clientItemKey": item.clientItemKey, "paperItemId": str(row["id"])}
                    )
                elif rebuilding:
                    old = old_by_id[item.paperItemId]
                    repository.create_item(
                        conn,
                        paper_id,
                        old["id"],
                        old["source_question_id"],
                        item.order,
                        item.score,
                        content,
                        created_at=old["created_at"],
                        updated_at=max(utcnow(), old["updated_at"] + timedelta(microseconds=1)),
                    )
                elif not same_item(item, old_by_id[item.paperItemId], content):
                    repository.update_item(conn, item.paperItemId, item.order, item.score, content)
            paper = repository.update_paper(
                conn, paper_id, model.title, model.subject, model.description, next_grade
            )
            return {
                "paper": render(
                    conn,
                    paper,
                    repository.list_items(conn, paper_id),
                    task_refs=repository.has_tasks(conn, paper_id),
                ),
                "itemIdMap": mapping,
            }

    def copy(self, raw, csrf, paper_id, model):
        with self.auth.authorized(raw, csrf, check_write=True, teacher=True) as (conn, user, _):
            source = require_paper(repository.find_paper(conn, paper_id, user["id"], lock=True))
            check_updated(source, model.expectedUpdatedAt)
            old_items = repository.list_items(conn, paper_id)
            title = model.title if model.title is not None else source["title"][:196] + "（副本）"
            paper = repository.create_paper(
                conn,
                title,
                source["subject"],
                source["description"],
                user["id"],
                source.get("grade_level"),
            )
            rows = [
                repository.create_item(
                    conn,
                    paper["id"],
                    uuid4(),
                    old["source_question_id"],
                    old["sort_order"],
                    old["score"],
                    old["question_snapshot"],
                )
                for old in old_items
            ]
            return render(conn, paper, rows, task_refs=False)

    def archive(self, raw, csrf, paper_id, model):
        with self.auth.authorized(raw, csrf, check_write=True, teacher=True) as (conn, user, _):
            paper = require_paper(repository.find_paper(conn, paper_id, user["id"], lock=True))
            check_updated(paper, model.expectedUpdatedAt)
            if paper["status"] != "archived":
                paper = repository.archive_paper(conn, paper_id)
            return render(
                conn,
                paper,
                repository.list_items(conn, paper_id),
                task_refs=repository.has_tasks(conn, paper_id),
            )

    def delete(self, raw, csrf, paper_id, token):
        with self.auth.authorized(raw, csrf, check_write=True, teacher=True) as (conn, user, _):
            paper = require_paper(repository.find_paper(conn, paper_id, user["id"], lock=True))
            check_updated(paper, token)
            if repository.has_tasks(conn, paper_id):
                raise ApiError("PAPER_REFERENCED")
            if paper["status"] != "draft":
                raise ApiError("PAPER_LOCKED")
            for item in repository.list_items(conn, paper_id, lock=True):
                repository.delete_item(conn, item["id"])
            repository.delete_paper(conn, paper_id)
            return {"paperId": str(paper_id), "deleted": True}
