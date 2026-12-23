"""Publish one immutable distribution, then read collection summaries from its snapshots."""

from psycopg.errors import UniqueViolation
from pydantic import TypeAdapter, ValidationError

from ...access import is_admin, sees_others
from ...errors import ApiError
from ..auth.service import timestamp, utcnow
from ..media import repository as media_repository
from ..papers import repository as paper_repository
from ..papers.schemas import PaperContent
from ..papers.service import check_updated
from ..papers.service import summary as paper_summary
from ..questions.content import media_ids, to_public, validate_content, writable
from ..student_tasks.service import finalize_for_close
from . import repository
from .timing import availability, input_timing


def require_task(record):
    if record is None:
        raise ApiError("RESOURCE_NOT_FOUND")
    return record


def summary(record, now, *, viewer_id=None):
    result = {
        "taskId": str(record["id"]),
        "paperId": str(record["paper_id"]),
        "title": record["title"],
        "paperTitle": record["paper_title"],
        "subject": record["paper_subject"],
        "status": record["status"],
        "publishedAt": timestamp(record["published_at"]),
        "closedAt": None if record["closed_at"] is None else timestamp(record["closed_at"]),
        "opensAt": None if record["opens_at"] is None else timestamp(record["opens_at"]),
        "closesAt": None if record["closes_at"] is None else timestamp(record["closes_at"]),
        "timeLimitMinutes": record["time_limit_minutes"],
        "availability": availability(record, now),
        "classes": record["classes"],
        "progress": record["progress"],
    }
    if viewer_id is not None and record["published_by"] != viewer_id:
        result["readOnly"] = True
        result["publishedByName"] = record.get("published_by_name") or ""
    return result


def detail(record, now, *, viewer_id=None):
    result = summary(record, now, viewer_id=viewer_id)
    result.update(
        serverNow=timestamp(now),
        instructions=record["instructions"],
        publishedBy=str(record["published_by"]),
        questions=record["questions"],
        paper=paper_summary(
            {
                "id": record["paper_id"],
                "title": record["paper_title"],
                "subject": record["paper_subject"],
                "description": record["paper_description"],
                "grade_level": record.get("paper_grade_level"),
                "status": record["paper_status"],
                "created_at": record["paper_created_at"],
                "updated_at": record["paper_updated_at"],
            },
            count=record["question_count"],
            total=record["full_score"],
            task_refs=True,
        ),
    )
    return result


def collection_row(record):
    return {
        "taskStudentId": str(record["id"]),
        "student": {
            "studentId": str(record["student_id"]),
            "name": record["student_name_snapshot"],
            "number": record["student_number_snapshot"],
            "classId": str(record["class_id"]),
            "className": record["class_name_snapshot"],
            "schoolYear": record["school_year_snapshot"],
            "gradeLevel": record["grade_level_snapshot"],
        },
        "answerStatus": record["status"],
        "startedAt": None if record["started_at"] is None else timestamp(record["started_at"]),
        "savedAt": None if record["saved_at"] is None else timestamp(record["saved_at"]),
        "submittedAt": None
        if record["submitted_at"] is None
        else timestamp(record["submitted_at"]),
        "gradedCount": record["graded_count"] if record["status"] == "submitted" else 0,
        "questionCount": record["question_count"],
        "gradingStatus": record["grading_status"],
        "totalScore": float(record["answer_score"])
        if record["grading_status"] == "graded"
        else None,
    }


def validate_paper(conn, paper):
    items = paper_repository.list_items(conn, paper["id"], lock=True)
    if not items:
        raise ApiError("STATE_CONFLICT")
    if len(items) > 999 or [item["sort_order"] for item in items] != list(range(1, len(items) + 1)):
        raise ApiError("INVALID_QUESTION")
    images = set()
    for item in items:
        content = to_public(item["question_snapshot"])
        try:
            TypeAdapter(PaperContent).validate_python(writable(content))
        except ValidationError:
            raise ApiError("INVALID_QUESTION") from None
        validate_content(content)
        if content["subject"] != paper["subject"]:
            raise ApiError("INVALID_QUESTION")
        images.update(media_ids(content))
    if set(media_repository.lock_references(conn, images)) != images:
        raise ApiError("INVALID_QUESTION")


def recipient_scope(conn, actor_id, subject, class_ids):
    classes = repository.lock_classes(conn, class_ids)
    if set(classes) != set(class_ids):
        raise ApiError("RESOURCE_NOT_FOUND")
    memberships = repository.lock_memberships(conn, class_ids)
    students = repository.lock_students(
        conn, {member["user_id"] for member in memberships if member["subject"] is None}
    )
    now = utcnow()
    recipients, seen, years = [], set(), set()
    for class_id in sorted(class_ids):
        classroom = classes[class_id]
        members = [
            member
            for member in memberships
            if member["class_id"] == class_id and member["joined_at"] <= now
        ]
        own_teaching = [member for member in members if member["user_id"] == actor_id]
        if not own_teaching:
            raise ApiError("RESOURCE_NOT_FOUND")
        if classroom["status"] != "active":
            raise ApiError("STATE_CONFLICT")
        if not any(member["subject"] == subject for member in own_teaching):
            raise ApiError("FORBIDDEN")
        years.add(classroom["school_year"])
        selected = [
            students[member["user_id"]]
            for member in members
            if member["user_id"] in students and students[member["user_id"]]["status"] == "active"
        ]
        if not selected:
            raise ApiError("SCOPE_CONFLICT")
        for student in selected:
            if student["id"] in seen:
                raise ApiError("SCOPE_CONFLICT")
            seen.add(student["id"])
            recipients.append((student, classroom))
    if len(years) != 1:
        raise ApiError("SCOPE_CONFLICT")
    return sorted(recipients, key=lambda item: (item[1]["id"], item[0]["id"])), now


def chosen_recipients(recipients, student_ids):
    """Keep every requested student, or the whole eligible roster when none were named."""
    if student_ids is None:
        return recipients
    wanted = set(student_ids)
    selected = [item for item in recipients if item[0]["id"] in wanted]
    if len(selected) != len(wanted):
        raise ApiError("SCOPE_CONFLICT")
    return selected


def confirmed_classes(recipients, student_classes):
    """Reject when a student's current class is not the class the teacher confirmed."""
    if not student_classes:
        return
    expected = {item.studentId: item.classId for item in student_classes}
    for student, classroom in recipients:
        if expected.get(student["id"]) != classroom["id"]:
            raise ApiError("SCOPE_CONFLICT")


class TaskService:
    def __init__(self, auth):
        self.auth = auth

    def list(self, raw, filters):
        with self.auth.authorized(raw, teacher=True) as (conn, actor, _):
            total, records = repository.list_tasks(
                conn, actor["id"], filters, include_others=sees_others(actor, filters)
            )
            now = utcnow()
            return {
                "items": [summary(record, now, viewer_id=actor["id"]) for record in records],
                "page": filters.page,
                "pageSize": filters.pageSize,
                "total": total,
                "serverNow": timestamp(now),
            }

    def read(self, raw, task_id):
        with self.auth.authorized(raw, teacher=True) as (conn, actor, _):
            record = require_task(
                repository.read_task(
                    conn, actor["id"], task_id, include_others=is_admin(actor)
                )
            )
            return detail(record, utcnow(), viewer_id=actor["id"])

    @staticmethod
    def _replayed(conn, actor_id, task, model):
        if (
            task["published_by"] != actor_id
            or task["paper_id"] != model.paperId
            or task["title"] != model.title
            or task["instructions"] != model.instructions
            or (task["opens_at"], task["closes_at"], task["time_limit_minutes"])
            != input_timing(model)
            or task["recipient_mode"] != ("students" if model.studentIds is not None else "class")
            or repository.recipient_class_ids(conn, task["id"]) != set(model.classIds)
            or (
                model.studentIds is not None
                and repository.recipient_student_ids(conn, task["id"]) != set(model.studentIds)
            )
        ):
            raise ApiError("PUBLISH_REQUEST_CONFLICT")
        record = require_task(repository.read_task(conn, actor_id, task["id"]))
        return {"task": detail(record, utcnow()), "replayed": True}

    def publish(self, raw, csrf, model):
        try:
            return self._publish(raw, csrf, model)
        except UniqueViolation as error:
            if error.diag.constraint_name != "tasks_pkey":
                raise
            # The failed transaction, including a first lock of the paper, has ended.
            # Start a new snapshot rather than querying through an aborted transaction.
            return self._publish(raw, csrf, model, replay_only=True)

    def _publish(self, raw, csrf, model, *, replay_only=False):
        with self.auth.authorized(
            raw, csrf, check_write=True, teacher=True, management_write=True
        ) as (conn, actor, _):
            repository.lock_request(conn, model.requestId)
            existing = repository.find_task(conn, model.requestId, lock=True)
            if existing is not None:
                return self._replayed(conn, actor["id"], existing, model)
            if replay_only:
                raise ApiError("PUBLISH_REQUEST_CONFLICT")
            paper = repository.lock_paper(conn, model.paperId, actor["id"])
            if paper is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            opens_at, closes_at, time_limit_minutes = input_timing(model)
            # A refusal with this code certifies no task existed behind the
            # request lock. An existing successful task was already replayed above.
            if closes_at is not None and closes_at <= utcnow():
                raise ApiError("PUBLISH_WINDOW_EXPIRED")
            check_updated(paper, model.expectedPaperUpdatedAt)
            if paper["status"] not in {"draft", "locked"}:
                raise ApiError("STATE_CONFLICT")
            validate_paper(conn, paper)
            recipients, now = recipient_scope(
                conn, actor["id"], paper["subject"], set(model.classIds)
            )
            # Reject the whole request before locking the paper or inserting rows.
            recipients = chosen_recipients(recipients, model.studentIds)
            # Every submitted class must keep a selected student, or replay cannot
            # recover that class from task_students.
            if model.studentIds is not None and {
                classroom["id"] for _, classroom in recipients
            } != set(model.classIds):
                raise ApiError("SCOPE_CONFLICT")
            # A transfer between selected classes must not silently change per-class counts.
            confirmed_classes(recipients, model.studentClasses)
            # Waiting for roster/student locks can cross the deadline. This same
            # final decision instant is the task's actual published_at.
            if closes_at is not None and closes_at <= now:
                raise ApiError("PUBLISH_WINDOW_EXPIRED")
            if paper["status"] == "draft":
                repository.lock_paper_status(conn, paper["id"])
            repository.create_task(
                conn,
                model.requestId,
                model.paperId,
                model.title,
                model.instructions,
                actor["id"],
                now,
                opens_at=opens_at,
                closes_at=closes_at,
                time_limit_minutes=time_limit_minutes,
                recipient_mode="students" if model.studentIds is not None else "class",
            )
            for student, classroom in recipients:
                repository.create_recipient(conn, model.requestId, student, classroom)
            record = require_task(repository.read_task(conn, actor["id"], model.requestId))
            return {"task": detail(record, utcnow()), "replayed": False}

    def close(self, raw, csrf, task_id):
        with self.auth.authorized(raw, csrf, check_write=True, teacher=True) as (conn, actor, _):
            task = repository.find_task(conn, task_id, lock=True)
            if task is None or task["published_by"] != actor["id"]:
                raise ApiError("RESOURCE_NOT_FOUND")
            if task["status"] != "closed":
                cutoff = max(utcnow(), task["published_at"])
                finalize_for_close(conn, task, cutoff, clock=utcnow)
                task = repository.close_task(conn, task_id, cutoff)
            return {
                "taskId": str(task_id),
                "status": "closed",
                "closedAt": timestamp(task["closed_at"]),
            }

    def collection(self, raw, task_id, filters):
        with self.auth.authorized(raw, teacher=True) as (conn, actor, _):
            packet, records = repository.collection(
                conn, actor["id"], task_id, filters, include_others=is_admin(actor)
            )
            if packet["visible_task_id"] is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            if filters.classId is not None and not packet["scope_exists"]:
                raise ApiError("SCOPE_CONFLICT")
            return {
                "scope": {
                    "taskId": str(task_id),
                    "classId": None if filters.classId is None else str(filters.classId),
                },
                "items": [collection_row(record) for record in records],
                "page": filters.page,
                "pageSize": filters.pageSize,
                "total": packet["total"],
                "progress": packet["progress"],
            }
