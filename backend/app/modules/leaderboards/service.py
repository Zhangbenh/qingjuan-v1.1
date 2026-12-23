"""Assemble teacher and student leaderboards from one read-only snapshot."""

from datetime import UTC, datetime, timedelta, timezone

from ...access import is_admin
from ...errors import ApiError
from ...subjects import SUBJECTS
from ...taught_scope import taught_grade_levels
from ..auth.repository import current_class
from ..auth.service import timestamp
from . import repository
from .stats import (
    GENTLE_REMINDER,
    RULE,
    decline_board,
    excellence_board,
    find_rank,
    lagging_board,
    progress_board,
    public_student_item,
    public_teacher_item,
    student_metrics,
)

BEIJING = timezone(timedelta(hours=8))


def instant(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    return timestamp(value)


def date_window(days, now):
    if not days:
        return None, None
    local = now.astimezone(BEIJING)
    start = datetime(local.year, local.month, local.day, tzinfo=BEIJING) - timedelta(days=days - 1)
    end = datetime(local.year, local.month, local.day, tzinfo=BEIJING) + timedelta(days=1)
    return start, end


def _people(packet):
    grouped = {}
    for row in packet["submissions"]:
        grouped.setdefault(str(row["studentId"]), []).append(
            {
                "taskId": str(row["taskId"]),
                "title": row["title"],
                "publishedAt": instant(row["publishedAt"]),
                "gradingStatus": row["gradingStatus"],
                "fullScore": row["fullScore"],
                "totalScore": row["totalScore"],
            }
        )
    students = []
    for row in packet["roster"]:
        person = {
            "studentId": str(row["studentId"]),
            "studentName": row["studentName"],
            "studentNo": row["studentNo"] or "",
            "classId": str(row["classId"]),
            "className": row["className"],
        }
        students.append(student_metrics(person, grouped.get(person["studentId"], [])))
    return students


def _scope_label(scope, classroom, grade_level, subject, days):
    subject_label = subject or "全部学科"
    time_label = "全部时间" if not days else f"近{days}天"
    if scope == "grade":
        target = f"{grade_level}年级"
    else:
        target = classroom["name"] if classroom else "未选择班级"
    return f"{target} · {subject_label} · {time_label}"


class LeaderboardService:
    def __init__(self, auth):
        self.auth = auth

    def teacher_leaderboards(self, raw, filters):
        with self.auth.authorized(raw, teacher=True) as (conn, actor, _):
            conn.execute("SET LOCAL jit = off")
            admin = is_admin(actor)
            classes = repository.visible_classes(conn, actor["id"], admin)
            grades = repository.grade_options(conn)
            classroom = None
            class_ids = []
            grade_level = filters.gradeLevel
            if filters.scope == "class":
                classroom = self._resolve_class(conn, actor, admin, classes, filters.classId)
                if classroom is not None:
                    class_ids = [classroom["id"]]
            else:
                if grade_level is None:
                    taught = [
                        grade
                        for grade in taught_grade_levels(conn, actor["id"])
                        if grade in grades
                    ]
                    grade_level = taught[0] if taught else (grades[0] if grades else None)
                if grade_level is not None:
                    class_ids = [row["id"] for row in repository.active_classes_for_grade(conn, grade_level)]
            packet = (
                {"as_of": datetime.now(UTC), "roster": [], "submissions": []}
                if not class_ids
                else repository.leaderboard_packet(
                    conn,
                    class_ids,
                    filters.subject,
                    *date_window(filters.days, datetime.now(UTC)),
                )
            )
            students = _people(packet)
            limit = filters.limit
            excellence = [
                public_teacher_item(row, include_delta=False)
                for row in excellence_board(students, limit)
            ]
            progress = [
                public_teacher_item(row, include_delta=True)
                for row in progress_board(students, limit)
            ]
            decline = [
                public_teacher_item(row, include_delta=True)
                for row in decline_board(students, limit)
            ]
            lagging = [
                public_teacher_item(row, include_delta=False)
                for row in lagging_board(students, limit)
            ]
            return {
                "asOf": timestamp(packet["as_of"]),
                "rule": RULE,
                "scope": {
                    "scope": filters.scope,
                    "classId": None if classroom is None else str(classroom["id"]),
                    "className": None if classroom is None else classroom["name"],
                    "gradeLevel": grade_level if filters.scope == "grade" else (
                        None if classroom is None else classroom["grade_level"]
                    ),
                    "subject": filters.subject,
                    "days": filters.days,
                    "limit": limit,
                    "label": _scope_label(filters.scope, classroom, grade_level, filters.subject, filters.days),
                },
                "options": {
                    "subjects": list(SUBJECTS),
                    "classes": [
                        {
                            "classId": str(row["id"]),
                            "name": row["name"],
                            "schoolYear": row["school_year"],
                            "gradeLevel": row["grade_level"],
                            "status": row["status"],
                        }
                        for row in classes
                    ],
                    "grades": grades,
                },
                "excellence": excellence,
                "progress": progress,
                "decline": decline,
                "lagging": lagging,
            }

    def student_leaderboards(self, raw, filters):
        with self.auth.authorized(raw, student=True) as (conn, actor, _):
            conn.execute("SET LOCAL jit = off")
            classroom = current_class(conn, actor["id"])
            if classroom is None:
                return {
                    "asOf": timestamp(datetime.now(UTC)),
                    "className": None,
                    "rule": RULE,
                    "excellence": [],
                    "progress": [],
                    "mySummary": {
                        "avgScoreRate": None,
                        "latestScoreRate": None,
                        "delta": None,
                        "gradedCount": 0,
                        "recentScores": [],
                        "excellenceRank": None,
                        "progressRank": None,
                        "gentleReminder": None,
                    },
                }
            packet = repository.leaderboard_packet(
                conn,
                [classroom["id"]],
                filters.subject,
                *date_window(filters.days, datetime.now(UTC)),
            )
            students = _people(packet)
            self_id = str(actor["id"])
            excellence_full = excellence_board(students, 10_000)
            progress_full = progress_board(students, 10_000)
            mine = next((row for row in students if row["studentId"] == self_id), None)
            reminder = None
            if mine and mine["delta"] is not None and mine["delta"] < 0:
                reminder = dict(GENTLE_REMINDER)
            return {
                "asOf": timestamp(packet["as_of"]),
                "className": classroom["name"],
                "rule": RULE,
                "excellence": [
                    public_student_item(row, self_id, include_delta=False)
                    for row in excellence_full[: filters.limit]
                ],
                "progress": [
                    public_student_item(row, self_id, include_delta=True)
                    for row in progress_full[: filters.limit]
                ],
                "mySummary": {
                    "avgScoreRate": None if mine is None else mine["avgScoreRate"],
                    "latestScoreRate": None if mine is None else mine["latestScoreRate"],
                    "delta": None if mine is None else mine["delta"],
                    "gradedCount": 0 if mine is None else mine["gradedCount"],
                    "recentScores": [] if mine is None else mine["recentScores"],
                    "excellenceRank": find_rank(excellence_full, self_id),
                    "progressRank": find_rank(progress_full, self_id),
                    "gentleReminder": reminder,
                },
            }

    def _resolve_class(self, conn, actor, admin, classes, class_id):
        if class_id is None:
            taught = next(
                (
                    row
                    for row in classes
                    if row["status"] == "active" and row["is_teaching"]
                ),
                None,
            )
            preferred = next((row for row in classes if row["status"] == "active"), None)
            return taught or preferred or (classes[0] if classes else None)
        classroom = repository.class_access(conn, actor["id"], class_id)
        if classroom is None or not (admin or classroom["is_teaching"]):
            raise ApiError("RESOURCE_NOT_FOUND")
        return classroom
