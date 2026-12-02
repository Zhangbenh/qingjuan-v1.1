"""Student-only projections and one finalizer for manual and timed submission."""

from ...errors import ApiError
from ..auth.service import timestamp, utcnow
from ..knowledge.snapshot import frozen_nodes
from ..tasks.timing import availability
from . import repository
from .policies import (
    auto_submit_pending,
    blank_answer,
    can_read_questions,
    can_write_answers,
    effective_deadline,
    open_window,
    valid_answer,
)


def nullable_timestamp(value):
    return None if value is None else timestamp(value)


def attempt_from_record(record):
    return {
        "id": record["task_student_id"],
        "status": record["answer_status"],
        "started_at": record["started_at"],
        "saved_at": record["saved_at"],
        "submitted_at": record["submitted_at"],
        "effective_deadline_at": record["effective_deadline_at"],
        "submission_source": record["submission_source"],
    }


def receipt(task, attempt):
    return {
        "taskId": str(task["id"]),
        "taskStudentId": str(attempt["id"]),
        "title": task["title"],
        "status": "submitted",
        "submittedAt": timestamp(attempt["submitted_at"]),
        "submissionSource": attempt["submission_source"],
    }


def task_summary(record, now, *, include_instructions=False):
    attempt = attempt_from_record(record)
    summary = {
        "taskId": str(record["id"]),
        "taskStudentId": str(record["task_student_id"]),
        "title": record["title"],
        "paperTitle": record["paper_title"],
        "subject": record["paper_subject"],
        "taskStatus": record["status"],
        "answerStatus": record["answer_status"],
        "publishedAt": timestamp(record["published_at"]),
        "questionCount": record["question_count"],
        "fullScore": float(record["full_score"]),
        "submittedAt": nullable_timestamp(record["submitted_at"]),
        "opensAt": nullable_timestamp(record["opens_at"]),
        "closesAt": nullable_timestamp(record["closes_at"]),
        "timeLimitMinutes": record["time_limit_minutes"],
        "availability": availability(record, now),
        "effectiveDeadlineAt": nullable_timestamp(record["effective_deadline_at"]),
        "autoSubmitPending": auto_submit_pending(record, attempt, now),
    }
    if include_instructions:
        summary["instructions"] = record["instructions"]
    return summary


def public_blocks(blocks):
    return [
        {"type": "text", "text": block["text"]}
        if block["type"] == "text"
        else {"type": "image", "mediaId": block["media_id"], "alt": block.get("alt", "")}
        for block in blocks
    ]


def public_question(item):
    return {
        "paperItemId": item["paper_item_id"],
        "order": item["sort_order"],
        "questionType": item["question_type"],
        "stem": public_blocks(item["stem"]),
        "options": [
            {"id": option["id"], "content": public_blocks(option["content"])}
            for option in item["options"]
        ],
        "blankCount": item["blank_count"],
        "score": item["score"],
    }


def review_knowledge_points(snapshot, *, include_path=False):
    nodes = frozen_nodes(snapshot) or {}
    points = []
    for point in nodes.values():
        if point["nodeType"] != "point":
            continue
        lesson = nodes[point["parentId"]]
        item = {
            "id": point["nodeId"],
            "name": point["name"],
            "lessonName": lesson["name"],
        }
        if include_path:
            unit = nodes[lesson["parentId"]]
            item["path"] = {
                "unitId": unit["nodeId"],
                "unitName": unit["name"],
                "unitOrder": unit["sortOrder"],
                "lessonId": lesson["nodeId"],
                "lessonOrder": lesson["sortOrder"],
                "pointOrder": point["sortOrder"],
            }
        points.append(item)
    return points


def task_view(record, now):
    attempt = attempt_from_record(record)
    base = {
        "taskId": str(record["id"]),
        "taskStudentId": str(record["task_student_id"]),
        "title": record["title"],
        "taskStatus": record["status"],
        "answerStatus": record["answer_status"],
        "canStart": False,
        "canSave": False,
        "canSubmit": False,
        "readOnly": True,
        "serverNow": timestamp(now),
        "availability": availability(record, now),
        "effectiveDeadlineAt": nullable_timestamp(record["effective_deadline_at"]),
        "autoSubmitPending": auto_submit_pending(record, attempt, now),
    }
    if attempt["status"] == "submitted":
        return {**base, "receipt": receipt(record, attempt)}
    base.update(
        paperTitle=record["paper_title"],
        subject=record["paper_subject"],
        instructions=record["instructions"],
        publishedAt=timestamp(record["published_at"]),
        questionCount=record["question_count"],
        fullScore=float(record["full_score"]),
        opensAt=nullable_timestamp(record["opens_at"]),
        closesAt=nullable_timestamp(record["closes_at"]),
        timeLimitMinutes=record["time_limit_minutes"],
        startedAt=nullable_timestamp(record["started_at"]),
        savedAt=nullable_timestamp(record["saved_at"]),
        questions=[],
        answers=[],
    )
    if can_read_questions(record, attempt, now):
        for item in record["items"]:
            base["questions"].append(public_question(item))
            base["answers"].append(
                {
                    "paperItemId": item["paper_item_id"],
                    "answerId": item["answer_id"],
                    "answerContent": item["answer_content"]
                    if item["answer_id"] is not None
                    else blank_answer(item),
                    "version": item["version"] if item["answer_id"] is not None else 0,
                }
            )
    if attempt["status"] == "not_started":
        base["canStart"] = open_window(record, now)
    else:
        writable = can_write_answers(record, attempt, now)
        base.update(canSave=writable, canSubmit=writable, readOnly=not writable)
    return base


def finalize_attempt(conn, task, attempt, *, now, source, clock=None):
    """Caller owns task then attempt locks. No identity/session lock is acquired."""
    if attempt["status"] == "submitted":
        return attempt
    if task["status"] != "open" or attempt["status"] != "draft":
        raise ApiError("TASK_CLOSED")
    items = repository.items(conn, task["paper_id"])
    answers = {
        row["paper_item_id"]: row for row in repository.answers(conn, attempt["id"], lock=True)
    }
    for item in items:
        if item["id"] not in answers:
            answers[item["id"]] = repository.insert_answer(
                conn, attempt["id"], item["id"], blank_answer(item["question_snapshot"])
            )
    now = now if clock is None else clock()
    if (
        source == "student"
        and attempt["effective_deadline_at"] is not None
        and now >= attempt["effective_deadline_at"]
    ):
        source = "timeout"
    completed = conn.execute(
        "UPDATE public.task_students SET status='submitted',submitted_at=%s,submission_source=%s "
        "WHERE id=%s RETURNING *",
        (now, source, attempt["id"]),
    ).fetchone()
    for item in items:
        content, answer = item["question_snapshot"], answers[item["id"]]
        kind = content["question_type"]
        if kind not in {"single", "multiple", "judge"}:
            continue
        actual, reference = answer["answer_content"], content["reference_answer"]
        correct = set(actual) == set(reference) if kind == "multiple" else actual == reference
        conn.execute(
            "UPDATE public.answer_records SET score=%s,comment='',graded_by=NULL,graded_at=%s,"
            "grading_source='auto',grading_draft=NULL,version=version+1 WHERE id=%s",
            (item["score"] if correct else 0, now, answer["id"]),
        )
    return completed


def finalize_for_close(conn, task, cutoff, *, clock):
    """收取所有已开始的答卷。调用方持有仍开放的任务锁。"""
    drafts = conn.execute(
        "SELECT * FROM public.task_students WHERE task_id=%s AND status='draft' "
        "ORDER BY id FOR UPDATE",
        (task["id"],),
    ).fetchall()
    for attempt in drafts:
        deadline = attempt["effective_deadline_at"]
        if deadline is not None and deadline <= cutoff:
            finalize_attempt(conn, task, attempt, now=cutoff, source="timeout", clock=clock)
        else:
            finalize_attempt(conn, task, attempt, now=cutoff, source="teacher_close")


class StudentTaskService:
    def __init__(self, auth, *, clock=None):
        self.auth = auth
        self.clock = clock or (lambda: utcnow())

    @staticmethod
    def require_context(conn, actor_id, task_id):
        task, attempt = repository.lock_context(conn, actor_id, task_id)
        if task is None or attempt is None:
            raise ApiError("RESOURCE_NOT_FOUND")
        return task, attempt

    def list(self, raw, filters):
        with self.auth.authorized(raw, student=True) as (conn, actor, _):
            now = self.clock()
            total, records = repository.list_tasks(conn, actor["id"], filters)
            return {
                "items": [
                    task_summary(row, now, include_instructions=filters.includeInstructions)
                    for row in records
                ],
                "page": filters.page,
                "pageSize": filters.pageSize,
                "total": total,
                "serverNow": timestamp(now),
            }

    def read(self, raw, task_id):
        with self.auth.authorized(raw, student=True) as (conn, actor, _):
            record = repository.read_task(conn, actor["id"], task_id)
            if record is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            return task_view(record, self.clock())

    def start(self, raw, csrf, task_id):
        with self.auth.authorized(raw, csrf, check_write=True, student=True) as (conn, actor, _):
            task, attempt = self.require_context(conn, actor["id"], task_id)
            if attempt["status"] != "submitted":
                now = self.clock()
                if not open_window(task, now):
                    raise ApiError(
                        "STATE_CONFLICT"
                        if availability(task, now) == "scheduled"
                        else "TASK_CLOSED"
                    )
                if attempt["status"] == "not_started":
                    conn.execute(
                        "UPDATE public.task_students SET status='draft',started_at=%s,"
                        "effective_deadline_at=%s WHERE id=%s",
                        (now, effective_deadline(task, now), attempt["id"]),
                    )
                elif not can_write_answers(task, attempt, now):
                    raise ApiError("TASK_CLOSED")
            return task_view(repository.read_task(conn, actor["id"], task_id), self.clock())

    def save(self, raw, csrf, task_id, item_id, model):
        with self.auth.authorized(raw, csrf, check_write=True, student=True) as (conn, actor, _):
            task, attempt = self.require_context(conn, actor["id"], task_id)
            if attempt["status"] == "submitted":
                raise ApiError("STATE_CONFLICT")
            item = next(
                (
                    item
                    for item in repository.items(conn, task["paper_id"])
                    if item["id"] == item_id
                ),
                None,
            )
            if item is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            if not valid_answer(model.answerContent, item["question_snapshot"]):
                raise ApiError("INVALID_ANSWER")
            previous = {
                row["paper_item_id"]: row
                for row in repository.answers(conn, attempt["id"], lock=True)
            }.get(item_id)
            now = self.clock()
            if not open_window(task, now) or auto_submit_pending(task, attempt, now):
                raise ApiError("TASK_CLOSED")
            if attempt["status"] != "draft":
                raise ApiError("STATE_CONFLICT")
            version = 0 if previous is None else previous["version"]
            if model.expectedVersion != version:
                raise ApiError("VERSION_CONFLICT", current_version=version)
            created = previous is None
            saved = (
                repository.insert_answer(conn, attempt["id"], item_id, model.answerContent)
                if created
                else repository.update_answer(conn, previous["id"], version, model.answerContent)
            )
            if saved is None:
                latest = next(
                    row
                    for row in repository.answers(conn, attempt["id"])
                    if row["paper_item_id"] == item_id
                )
                raise ApiError("VERSION_CONFLICT", current_version=latest["version"])
            now = self.clock()
            if not can_write_answers(task, attempt, now):
                # A slow insert/update can cross the hard deadline. Raising
                # here rolls that write back rather than admitting late content.
                raise ApiError("TASK_CLOSED")
            conn.execute(
                "UPDATE public.task_students SET saved_at=%s WHERE id=%s", (now, attempt["id"])
            )
            return {
                "answerId": str(saved["id"]),
                "paperItemId": str(item_id),
                "answerContent": saved["answer_content"],
                "version": saved["version"],
                "savedAt": timestamp(now),
            }, created

    def submit(self, raw, csrf, task_id, model):
        with self.auth.authorized(raw, csrf, check_write=True, student=True) as (conn, actor, _):
            task, attempt = self.require_context(conn, actor["id"], task_id)
            if attempt["status"] == "submitted":
                return receipt(task, attempt)
            if task["status"] != "open":
                raise ApiError("TASK_CLOSED")
            if attempt["status"] != "draft":
                raise ApiError("STATE_CONFLICT")
            items = repository.items(conn, task["paper_id"])
            answers = repository.answers(conn, attempt["id"], lock=True)
            now = self.clock()
            if auto_submit_pending(task, attempt, now):
                return receipt(
                    task,
                    finalize_attempt(
                        conn, task, attempt, now=now, source="timeout", clock=self.clock
                    ),
                )
            if not open_window(task, now):
                raise ApiError("TASK_CLOSED")
            versions = {row.paperItemId: row.version for row in model.answerVersions}
            if len(versions) != len(model.answerVersions) or set(versions) != {
                item["id"] for item in items
            }:
                raise ApiError("INVALID_VERSION_SET")
            current = {row["paper_item_id"]: row["version"] for row in answers}
            for item_id, expected in versions.items():
                if expected != current.get(item_id, 0):
                    raise ApiError("VERSION_CONFLICT", current_version=current.get(item_id, 0))
            now = self.clock()
            source = "timeout" if auto_submit_pending(task, attempt, now) else "student"
            return receipt(
                task,
                finalize_attempt(conn, task, attempt, now=now, source=source, clock=self.clock),
            )

    def submission_status(self, raw, task_id):
        with self.auth.authorized(raw, student=True, touch=False) as (conn, actor, _):
            record = repository.read_receipt(
                conn, actor["id"], task_id, include_result=False, include_review=False
            )
            if record is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            if record["answer_status"] != "submitted":
                return {"receipt": None}
            return {"receipt": receipt(record, attempt_from_record(record))}

    def receipt(
        self, raw, task_id, *, include_result=False, include_review=False, include_review_path=False
    ):
        include_result = include_result or include_review
        with self.auth.authorized(raw, student=True) as (conn, actor, _):
            record = repository.read_receipt(
                conn,
                actor["id"],
                task_id,
                include_result=include_result,
                include_review=include_review,
            )
            if record is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            if record["answer_status"] != "submitted":
                raise ApiError("NOT_SUBMITTED")
            submission = receipt(record, attempt_from_record(record))
            if not include_result:
                return submission
            payload = {"receipt": submission, "result": {"status": "grading"}}
            graded = 0 < record["question_count"] == record["graded_count"]
            if graded:
                payload["result"] = {
                    "status": "graded",
                    "totalScore": float(record["total_score"]),
                    "fullScore": float(record["full_score"]),
                }
            if include_review:
                payload["review"] = (
                    [
                        {
                            "question": public_question(item),
                            "answerContent": item["answer_content"],
                            "referenceAnswer": item["reference_answer"],
                            "score": item["earned_score"],
                            "knowledgePoints": review_knowledge_points(
                                item["knowledge_snapshot"], include_path=include_review_path
                            ),
                            "explanation": item["explanation"],
                        }
                        for item in record["review"]
                    ]
                    if graded
                    else None
                )
            return payload
