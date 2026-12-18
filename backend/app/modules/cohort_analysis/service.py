"""Assemble class and grade analytics from one read-only snapshot."""

from datetime import datetime
from decimal import Decimal

from ...access import is_admin
from ...errors import ApiError
from ..auth.service import timestamp
from ..knowledge.snapshot import frozen_nodes
from . import repository
from .stats import (
    cohort_knowledge,
    mean,
    rate,
    score_bands,
    student_flags,
    submission_rate,
    task_halves,
)


def instant(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    return timestamp(value)


def _people(packet):
    people = {
        row["studentId"]: {
            "studentId": row["studentId"],
            "name": row["name"],
            "number": row["number"],
        }
        for row in packet["roster"]
    }
    for row in packet["submissions"]:
        people.setdefault(
            row["studentId"],
            {"studentId": row["studentId"], "name": row["name"], "number": row["number"]},
        )
    return people


def _students(packet):
    grouped = {}
    for row in packet["submissions"]:
        grouped.setdefault(row["studentId"], []).append(row)
    students = []
    for person in _people(packet).values():
        rows = sorted(grouped.get(person["studentId"], []), key=lambda row: (row["publishedAt"], row["taskId"]))
        graded = [row for row in rows if row["gradingStatus"] == "graded"]
        rates = [value for row in graded if (value := rate(row["totalScore"], row["fullScore"])) is not None]
        average = mean(rates)
        delta = task_halves(rates)
        assigned = len(rows)
        unsubmitted = sum(row["gradingStatus"] == "not_submitted" for row in rows)
        students.append(
            {
                **person,
                "averageScoreRate": average,
                "gradedTaskCount": len(graded),
                "assignedCount": assigned,
                "submittedCount": sum(row["status"] == "submitted" for row in rows),
                "pendingCount": sum(row["gradingStatus"] == "pending" for row in rows),
                "unsubmittedCount": unsubmitted,
                "delta": delta,
                "flags": student_flags(average, len(graded), assigned, unsubmitted, delta),
            }
        )
    students.sort(
        key=lambda row: (
            row["averageScoreRate"] is None,
            row["averageScoreRate"] if row["averageScoreRate"] is not None else 0,
            row["number"],
            row["studentId"],
        )
    )
    return students


def _tasks(packet):
    grouped = {}
    for row in packet["submissions"]:
        grouped.setdefault(row["taskId"], []).append(row)
    tasks = []
    for task_id, rows in grouped.items():
        first = rows[0]
        graded = [row for row in rows if row["gradingStatus"] == "graded"]
        submitted = sum(row["status"] == "submitted" for row in rows)
        tasks.append(
            {
                "taskId": task_id,
                "title": first["title"],
                "paperId": first["paperId"],
                "paperTitle": first["paperTitle"],
                "publishedAt": instant(first["publishedAt"]),
                "averageScoreRate": mean(
                    value
                    for row in graded
                    if (value := rate(row["totalScore"], row["fullScore"])) is not None
                ),
                "submissionRate": submission_rate(submitted, len(rows)),
                "gradedCount": len(graded),
                "submittedCount": submitted,
                "assignedCount": len(rows),
            }
        )
    tasks.sort(key=lambda row: (row["publishedAt"], row["taskId"]))
    return tasks


def _point_detail(rows, point_id, people):
    key = str(point_id)
    questions, students = {}, {}
    for row in rows:
        node = (frozen_nodes(row["knowledge"]) or {}).get(key)
        if node is None or node["nodeType"] != "point":
            continue
        question = questions.setdefault(
            row["paperItemId"],
            {
                "paperItemId": row["paperItemId"],
                "order": row["order"],
                "stem": row["stem"][:120],
                "score": Decimal(0),
                "full": Decimal(0),
                "answerCount": 0,
                "missCount": 0,
            },
        )
        score, full = Decimal(row["score"]), Decimal(row["fullScore"])
        question["score"] += score
        question["full"] += full
        question["answerCount"] += 1
        question["missCount"] += score < full
        student = students.setdefault(
            row["studentId"],
            {"studentId": row["studentId"], "score": Decimal(0), "full": Decimal(0), "answerCount": 0},
        )
        student["score"] += score
        student["full"] += full
        student["answerCount"] += 1

    def project(row):
        return {
            **{key: row[key] for key in row if key not in {"score", "full"}},
            "rate": mean([rate(row["score"], row["full"])]),
        }

    question_rows = sorted(
        (project(row) for row in questions.values()),
        key=lambda row: (row["rate"] is None, row["rate"] or 0, -row["missCount"], row["order"]),
    )[:8]
    student_rows = []
    for row in students.values():
        person = people.get(row["studentId"], {})
        student_rows.append(
            {
                "studentId": row["studentId"],
                "name": person.get("name", ""),
                "number": person.get("number", ""),
                "rate": mean([rate(row["score"], row["full"])]),
                "answerCount": row["answerCount"],
            }
        )
    student_rows.sort(key=lambda row: (row["rate"] is None, row["rate"] or 0, row["number"], row["studentId"]))
    return {"pointId": key, "questions": question_rows, "students": student_rows[:12]}


class CohortAnalysisService:
    def __init__(self, auth):
        self.auth = auth

    def class_performance(self, raw, class_id, filters):
        with self.auth.authorized(raw, teacher=True) as (conn, actor, _):
            conn.execute("SET LOCAL jit = off")
            admin = is_admin(actor)
            classroom = repository.class_access(conn, actor["id"], class_id)
            if classroom is None or not (admin or classroom["is_teaching"]):
                raise ApiError("RESOURCE_NOT_FOUND")
            packet = repository.class_analysis(
                conn, actor["id"], class_id, filters, is_admin=admin
            )
            if not packet["class_exists"] or not packet["visible"]:
                raise ApiError("RESOURCE_NOT_FOUND")
            students = _students(packet)
            tasks = _tasks(packet)
            knowledge, coverage = cohort_knowledge(packet["knowledge_items"])
            graded_students = [
                row["averageScoreRate"] for row in students if row["gradedTaskCount"] and row["averageScoreRate"] is not None
            ]
            assigned = sum(row["assignedCount"] for row in tasks)
            submitted = sum(row["submittedCount"] for row in tasks)
            people = _people(packet)
            return {
                "classroom": {
                    "classId": str(classroom["id"]),
                    "name": classroom["name"],
                    "schoolYear": classroom["school_year"],
                    "gradeLevel": classroom["grade_level"],
                    "classNumber": classroom["class_number"],
                    "status": classroom["status"],
                    "studentCount": classroom["student_count"],
                },
                "scope": {
                    "classId": str(class_id),
                    "subject": filters.subject,
                    "from": filters.from_,
                    "to": filters.to,
                },
                "asOf": timestamp(packet["as_of"]),
                "coverage": {
                    "taskCount": len(tasks),
                    "assigned": assigned,
                    "submitted": submitted,
                    "pending": sum(row["pendingCount"] for row in students),
                    "graded": sum(row["gradedCount"] for row in tasks),
                    "averageSubmissionRate": submission_rate(submitted, assigned),
                    "averageScoreRate": mean(graded_students),
                    "scoreBands": score_bands(graded_students),
                    "ungradedStudentCount": sum(row["gradedTaskCount"] == 0 for row in students),
                },
                "knowledgeCoverage": coverage,
                "knowledge": knowledge,
                "knowledgeDetail": None
                if filters.pointId is None
                else _point_detail(packet["point_rows"], filters.pointId, people),
                "students": students,
                "tasks": tasks,
            }
