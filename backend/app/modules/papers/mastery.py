"""Read-only knowledge-point mastery rates for automatic paper assembly."""

from __future__ import annotations

from decimal import Decimal

from ...access import is_admin
from ...errors import ApiError
from ..analytics.service import number
from ..cohort_analysis.repository import class_access
from ..knowledge.snapshot import frozen_nodes
from .assembly import field_error, point_question_pools, resolve_points, unique_ids
from .recent import require_own_paper

WEAK_BELOW = Decimal(80)
CONSOLIDATE_THROUGH = Decimal(90)

LATEST_ANSWERS = """
SELECT DISTINCT ON (s.student_id, coalesce(i.source_question_id, i.id))
  s.student_id,
  coalesce(i.source_question_id, i.id) AS question_key,
  a.score,
  i.score AS full_score,
  i.question_snapshot->'knowledge_snapshot' AS knowledge
FROM public.task_students s
JOIN public.tasks t ON t.id = s.task_id
JOIN public.papers p ON p.id = t.paper_id
JOIN public.answer_records a ON a.task_student_id = s.id
JOIN public.paper_items i ON i.id = a.paper_item_id AND i.paper_id = t.paper_id
WHERE s.status = 'submitted'
  AND a.score IS NOT NULL
  AND p.subject = %s
  AND s.class_id = ANY(%s)
ORDER BY s.student_id, coalesce(i.source_question_id, i.id),
         s.submitted_at DESC NULLS LAST, a.id DESC
"""


def mastery_band(score_rate, tested_question_count):
    if tested_question_count <= 0 or score_rate is None:
        return "untested"
    if tested_question_count == 1 or Decimal(str(score_rate)) < WEAK_BELOW:
        return "weak"
    if Decimal(str(score_rate)) <= CONSOLIDATE_THROUGH:
        return "consolidate"
    return "strong"


def _class_ids(conn, actor, scope, class_id, grade_level):
    if scope == "class":
        if class_id is None:
            field_error("classId", "required", "请选择要统计的班级。")
        classroom = class_access(conn, actor["id"], class_id)
        if classroom is None or not (is_admin(actor) or classroom["is_teaching"]):
            raise ApiError("RESOURCE_NOT_FOUND")
        if classroom["grade_level"] != grade_level:
            field_error("classId", "wrong_grade", "所选班级不属于本试卷年级。")
        return [classroom["id"]]
    latest = conn.execute(
        """SELECT school_year FROM public.classes
           WHERE status='active' AND grade_level=%s
           ORDER BY school_year DESC LIMIT 1""",
        (grade_level,),
    ).fetchone()
    if latest is None:
        return []
    rows = conn.execute(
        """SELECT id FROM public.classes
           WHERE status='active' AND grade_level=%s AND school_year=%s""",
        (grade_level, latest["school_year"]),
    ).fetchall()
    return [row["id"] for row in rows]


def point_mastery(conn, subject, point_ids, class_ids):
    wanted = {str(point_id) for point_id in point_ids}
    totals = {
        point_id: {
            "scoreSum": Decimal(0),
            "fullSum": Decimal(0),
            "answerCount": 0,
            "questions": set(),
        }
        for point_id in wanted
    }
    if not class_ids:
        return totals
    rows = conn.execute(LATEST_ANSWERS, (subject, class_ids)).fetchall()
    for row in rows:
        full = Decimal(row["full_score"])
        if full <= 0:
            continue
        nodes = frozen_nodes(row["knowledge"])
        if nodes is None:
            continue
        score = Decimal(row["score"])
        for node_id, node in nodes.items():
            if node["nodeType"] != "point" or node_id not in totals:
                continue
            bucket = totals[node_id]
            bucket["scoreSum"] += score
            bucket["fullSum"] += full
            bucket["answerCount"] += 1
            bucket["questions"].add(row["question_key"])
    return totals


class MasteryService:
    def __init__(self, auth):
        self.auth = auth

    def mastery(self, raw, csrf, model):
        with self.auth.authorized(raw, csrf, check_write=True, teacher=True) as (conn, user, _):
            require_own_paper(conn, user["id"], model.exceptPaperId)
            points = resolve_points(conn, model.subject, model.pointIds, model.gradeLevel)
            exclude = unique_ids(model.excludeQuestionIds, "excludeQuestionIds", 999)
            pools, _ = point_question_pools(conn, model.subject, points, exclude)
            class_ids = _class_ids(conn, user, model.scope, model.classId, model.gradeLevel)
            totals = point_mastery(conn, model.subject, [row["id"] for row in points], class_ids)
            payload = []
            for row in points:
                key = str(row["id"])
                bucket = totals[key]
                tested = len(bucket["questions"])
                rate = None
                if bucket["fullSum"] > 0:
                    rate = number(bucket["scoreSum"] / bucket["fullSum"] * 100)
                payload.append(
                    {
                        "pointId": key,
                        "usableCount": len(pools[row["id"]]),
                        "questionIds": sorted(str(question_id) for question_id in pools[row["id"]]),
                        "scoreRate": rate,
                        "testedQuestionCount": tested,
                        "answerCount": bucket["answerCount"],
                        "band": mastery_band(rate, tested),
                    }
                )
            return {
                "scope": model.scope,
                "classId": None if model.classId is None else str(model.classId),
                "gradeLevel": model.gradeLevel,
                "subject": model.subject,
                "points": payload,
            }
