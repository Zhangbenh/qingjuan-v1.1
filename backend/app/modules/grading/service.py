from datetime import datetime

from ...access import is_admin
from ...errors import ApiError
from ..auth.service import timestamp, utcnow
from ..questions.content import to_public
from ..tasks import repository as task_repository
from . import cursor, repository


def student_snapshot(row):
    return {
        "studentId": str(row["student_id"]),
        "name": row["student_name_snapshot"],
        "number": row["student_number_snapshot"],
        "classId": str(row["class_id"]),
        "className": row["class_name_snapshot"],
        "schoolYear": row["school_year_snapshot"],
        "gradeLevel": row["grade_level_snapshot"],
    }


def answer_view(row):
    draft = row["grading_draft"]
    return {
        "answerId": str(row["answer_id"]),
        "taskId": str(row["task_id"]),
        "taskStudentId": str(row["task_student_id"]),
        "paperItemId": str(row["paper_item_id"]),
        "student": student_snapshot(row),
        "order": row["sort_order"],
        "question": to_public(row["question_snapshot"]),
        "fullScore": float(row["full_score"]),
        "answerContent": row["answer_content"],
        "version": row["version"],
        "score": None if row["score"] is None else float(row["score"]),
        "comment": row["comment"],
        "gradedBy": None if row["graded_by"] is None else str(row["graded_by"]),
        "gradedAt": None if row["graded_at"] is None else timestamp(row["graded_at"]),
        "gradingSource": row["grading_source"],
        "gradingDraft": None
        if draft is None
        else {
            "score": draft["score"],
            "comment": draft["comment"],
            "authorId": draft["author_id"],
            "savedAt": timestamp(datetime.fromisoformat(draft["saved_at"])),
        },
        "updatedAt": timestamp(row["updated_at"]),
    }


def queue_item(row, mode):
    student = {
        key: row[key]
        for key in [
            "studentId",
            "name",
            "number",
            "classId",
            "className",
            "schoolYear",
            "gradeLevel",
        ]
    }
    common = {
        "taskStudentId": row["taskStudentId"],
        "student": student,
        "submittedAt": timestamp(datetime.fromisoformat(row["submittedAt"])),
    }
    keys = (
        ["questionCount", "gradedQuestionCount", "pendingQuestionCount", "totalScore"]
        if mode == "student"
        else ["answerId", "paperItemId", "score", "hasConfirmedGrade", "hasDraft", "version"]
    )
    return {**common, **{key: row[key] for key in keys}}


class GradingService:
    def __init__(self, auth):
        self.auth = auth

    def queue(self, raw, task_id, filters):
        with self.auth.authorized(raw, teacher=True) as (conn, actor, _):
            binding = cursor.scope(actor["id"], task_id, filters)
            position = cursor.decode(filters.cursor, binding)
            result = repository.queue(
                conn, actor["id"], task_id, filters, position, include_others=is_admin(actor)
            )
            if not result["visible_task"]:
                raise ApiError("RESOURCE_NOT_FOUND")
            if not result["scope_exists"] or not result["item_exists"]:
                raise ApiError("SCOPE_CONFLICT")
            if not result["cursor_valid"]:
                raise ApiError("INVALID_CURSOR")
            if not result["anchor_exists"]:
                raise ApiError("RESOURCE_NOT_FOUND")
            rows = result["items"][: filters.pageSize]
            next_cursor = None
            if len(result["items"]) > filters.pageSize:
                last = rows[-1]
                next_cursor = cursor.encode(binding, last["sortNumber"], last["entryId"])
            body = {
                "mode": filters.mode,
                "scope": {
                    "taskId": str(task_id),
                    "classId": None if filters.classId is None else str(filters.classId),
                    "paperItemId": None
                    if filters.paperItemId is None
                    else str(filters.paperItemId),
                    "reviewStatus": filters.reviewStatus,
                },
                "counts": {
                    "submittedStudents": result["submitted_students"],
                    "pendingStudents": result["pending_students"],
                    "gradedStudents": result["graded_students"],
                    "pendingAnswers": result["pending_answers"],
                    "gradedAnswers": result["graded_answers"],
                },
                "totalItems": result["total_items"],
                "nextCursor": next_cursor,
                "items": [queue_item(row, filters.mode) for row in rows],
            }
            if result["published_by"] != actor["id"]:
                body["readOnly"] = True
                body["publishedByName"] = result["published_by_name"] or ""
            return body

    def submission(self, raw, task_id, attempt_id):
        with self.auth.authorized(raw, teacher=True) as (conn, actor, _):
            rows = repository.read_submission(
                conn, actor["id"], task_id, attempt_id, include_others=is_admin(actor)
            )
            if not rows or rows[0]["task_student_id"] is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            if rows[0]["answer_status"] != "submitted":
                raise ApiError("NOT_SUBMITTED")
            if any(row["answer_id"] is None for row in rows):
                raise ApiError("INTERNAL_ERROR")
            graded = sum(row["score"] is not None for row in rows)
            body = {
                "taskId": str(task_id),
                "taskStudentId": str(attempt_id),
                "student": student_snapshot(rows[0]),
                "submittedAt": timestamp(rows[0]["submitted_at"]),
                "fullScore": float(sum(row["full_score"] for row in rows)),
                "questionCount": len(rows),
                "gradedCount": graded,
                "gradingStatus": "graded" if graded == len(rows) else "pending",
                "totalScore": float(sum(row["score"] for row in rows))
                if graded == len(rows)
                else None,
                "answers": [answer_view(row) for row in rows],
            }
            if rows[0]["published_by"] != actor["id"]:
                body["readOnly"] = True
                body["publishedByName"] = rows[0]["published_by_name"] or ""
            return body

    def answer(self, raw, task_id, answer_id, *, include_explanation=False):
        with self.auth.authorized(raw, teacher=True) as (conn, actor, _):
            row = repository.read_answer(
                conn, actor["id"], task_id, answer_id, include_others=is_admin(actor)
            )
            if row is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            if row["answer_status"] != "submitted":
                raise ApiError("NOT_SUBMITTED")
            result = answer_view(row)
            if row["published_by"] != actor["id"]:
                result["readOnly"] = True
                result["publishedByName"] = row["published_by_name"] or ""
            if include_explanation:
                explanation = row["question_snapshot"].get("explanation")
                result["explanation"] = (
                    explanation if isinstance(explanation, str) and explanation.strip() else ""
                )
            return result

    def _write(self, raw, csrf, task_id, answer_id, version, *, action, model=None):
        with self.auth.authorized(raw, csrf, check_write=True, teacher=True) as (conn, actor, _):
            task, attempt, answer = repository.lock_answer(conn, actor["id"], task_id, answer_id)
            if task is None or attempt is None or answer is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            if attempt["status"] != "submitted":
                raise ApiError("NOT_SUBMITTED")
            if answer["version"] != version:
                raise ApiError("VERSION_CONFLICT", current_version=answer["version"])
            if model is not None and model.score is not None and model.score > answer["full_score"]:
                raise ApiError("SCORE_OUT_OF_RANGE")
            now = utcnow()
            if action == "draft":
                draft = {
                    "score": None if model.score is None else float(model.score),
                    "comment": model.comment,
                    "author_id": str(actor["id"]),
                    "saved_at": timestamp(now),
                }
                updated = repository.save_draft(conn, answer_id, version, draft)
            elif action == "discard":
                updated = repository.discard_draft(conn, answer_id, version)
            else:
                updated = repository.confirm_grade(
                    conn, answer_id, version, model.score, model.comment, actor["id"], now
                )
            if updated is None:
                current = repository.read_answer(conn, actor["id"], task_id, answer_id)
                raise ApiError("VERSION_CONFLICT", current_version=current["version"])
            return {
                "answer": answer_view(
                    repository.read_answer(conn, actor["id"], task_id, answer_id)
                ),
                "progress": task_repository.read_task(conn, actor["id"], task_id)["progress"],
            }

    def save_draft(self, raw, csrf, task_id, answer_id, model):
        return self._write(
            raw, csrf, task_id, answer_id, model.expectedVersion, action="draft", model=model
        )

    def discard_draft(self, raw, csrf, task_id, answer_id, expected_version):
        return self._write(raw, csrf, task_id, answer_id, expected_version, action="discard")

    def confirm(self, raw, csrf, task_id, answer_id, model):
        return self._write(
            raw, csrf, task_id, answer_id, model.expectedVersion, action="confirm", model=model
        )
