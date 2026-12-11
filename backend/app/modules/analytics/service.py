from decimal import ROUND_HALF_UP, Decimal

from ...access import is_admin
from ...errors import ApiError
from ..auth.service import timestamp
from ..questions.content import to_public
from . import repository


def number(value):
    return None if value is None else float(Decimal(value).quantize(Decimal(".01"), ROUND_HALF_UP))


def ratio(value, denominator):
    return None if not denominator else number(Decimal(value) / Decimal(denominator) * 100)


def score_label(value):
    return format(value.normalize(), "f")


def readonly_fields(packet, actor_id):
    if packet.get("published_by") in (None, actor_id):
        return {}
    return {"readOnly": True, "publishedByName": packet.get("published_by_name") or ""}


def require_scope(packet, filters):
    if packet["visible_task_id"] is None:
        raise ApiError("RESOURCE_NOT_FOUND")
    if filters.classId is not None and not packet["scope_exists"]:
        raise ApiError("SCOPE_CONFLICT")


def question_view(row):
    content = to_public(row["snapshot"])
    count, full = row["gradedCount"], Decimal(row["fullScore"])
    return {
        "paperItemId": row["id"],
        "order": row["order"],
        "questionType": content["questionType"],
        "stem": content["stem"],
        "fullScore": number(full),
        "gradedCount": count,
        "average": None if not count else number(Decimal(row["scoreSum"]) / count),
        "rate": None if not count else ratio(row["scoreSum"], full * count),
        "correctRate": ratio(row["fullCount"], count)
        if content["questionType"] in {"single", "multiple", "judge"}
        else None,
        "unanswered": row["unanswered"],
        "optionCounts": row["optionCounts"],
    }


class AnalyticsService:
    def __init__(self, auth):
        self.auth = auth

    def analysis(self, raw, task_id, filters):
        with self.auth.authorized(raw, teacher=True) as (conn, actor, _):
            # JIT compilation of the 999-question aggregate exceeds the 5s statement cap.
            conn.execute("SET LOCAL jit = off")
            packet = repository.analysis(
                conn, actor["id"], task_id, filters, include_others=is_admin(actor)
            )
            require_scope(packet, filters)
            full = packet["full_score"]
            return {
                **readonly_fields(packet, actor["id"]),
                "scope": {
                    "taskId": str(task_id),
                    "classId": None if filters.classId is None else str(filters.classId),
                },
                "asOf": timestamp(packet["as_of"]),
                "stats": {
                    "expected": packet["expected"],
                    "submitted": packet["submitted"],
                    "pending": packet["submitted"] - packet["graded"],
                    "graded": packet["graded"],
                    "average": number(packet["average"]),
                    "max": number(packet["maximum"]),
                    "min": number(packet["minimum"]),
                    "fullScore": number(full),
                },
                "questions": [question_view(row) for row in packet["questions"]],
                "distribution": [
                    {
                        "label": f"{score_label(full * band / 5)}—{score_label(full * (band + 1) / 5)}分"
                        + ("（含满分）" if band == 4 else "（不含上限）"),
                        "lowerRate": band * 20,
                        "upperRate": (band + 1) * 20,
                        "upperInclusive": band == 4,
                        "count": count,
                    }
                    for band, count in enumerate(packet["distribution"])
                ],
            }

    def results(self, raw, task_id, filters):
        with self.auth.authorized(raw, teacher=True) as (conn, actor, _):
            conn.execute("SET LOCAL jit = off")
            packet = repository.results(
                conn, actor["id"], task_id, filters, include_others=is_admin(actor)
            )
            require_scope(packet, filters)
            questions, students = packet["questions"], packet["students"]
            for question in questions:
                question["fullScore"] = number(question["fullScore"])
            for student in students:
                student["totalScore"] = number(student["totalScore"])
                for cell in student["cells"]:
                    cell["score"] = number(cell["score"])
            return {
                **readonly_fields(packet, actor["id"]),
                "scope": {
                    "taskId": str(task_id),
                    "classId": None if filters.classId is None else str(filters.classId),
                },
                "asOf": timestamp(packet["as_of"]),
                "questions": questions,
                "items": students,
                "page": filters.page,
                "pageSize": filters.pageSize,
                "total": packet["total"],
            }

    def respondents(self, raw, task_id, paper_item_id, filters):
        with self.auth.authorized(raw, teacher=True) as (conn, actor, _):
            conn.execute("SET LOCAL jit = off")
            packet = repository.respondents(
                conn,
                actor["id"],
                task_id,
                paper_item_id,
                filters,
                include_others=is_admin(actor),
            )
            require_scope(packet, filters)
            if not packet["item_exists"] or not packet["option_exists"]:
                raise ApiError("SCOPE_CONFLICT")
            return {
                **readonly_fields(packet, actor["id"]),
                "scope": {
                    "taskId": str(task_id),
                    "classId": None if filters.classId is None else str(filters.classId),
                    "paperItemId": str(paper_item_id),
                    "group": filters.group,
                    "optionId": filters.optionId,
                },
                "asOf": timestamp(packet["as_of"]),
                "page": filters.page,
                "pageSize": filters.pageSize,
                "total": packet["total"],
                "items": packet["students"],
            }
