"""Assemble class and grade analytics from one read-only snapshot."""

from datetime import datetime
from decimal import Decimal

from ...access import is_admin
from ...errors import ApiError
from ..analytics.service import number, ratio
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
    weakness_kind,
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

    def grade_performance(self, raw, grade_level, filters):
        with self.auth.authorized(raw, teacher=True) as (conn, actor, _):
            if grade_level < 1 or grade_level > 12:
                raise ApiError("VALIDATION_ERROR")
            conn.execute("SET LOCAL jit = off")
            options = repository.grade_options(conn)
            packet = repository.grade_analysis(conn, actor["id"], grade_level, filters)
            return _grade(packet, options, filters, grade_level, is_admin(actor))


def _class_metrics(rows):
    grouped = {}
    for row in rows:
        grouped.setdefault(row["studentId"], []).append(row)
    averages = []
    attention = high = 0
    for student_rows in grouped.values():
        ordered = sorted(student_rows, key=lambda row: (str(row["publishedAt"]), row["taskId"]))
        graded = [row for row in ordered if row["gradingStatus"] == "graded"]
        rates = [value for row in graded if (value := rate(row["totalScore"], row["fullScore"])) is not None]
        average = mean(rates)
        flags = student_flags(
            average,
            len(graded),
            len(ordered),
            sum(row["gradingStatus"] == "not_submitted" for row in ordered),
            task_halves(rates),
        )
        attention += "attention" in flags
        if average is None:
            continue
        averages.append(average)
        high += Decimal(str(average)) >= Decimal(80)
    tasks = {}
    for row in rows:
        tasks.setdefault(row["taskId"], []).append(row)
    submitted = sum(row["status"] == "submitted" for row in rows)
    return {
        "averageScoreRate": mean(averages),
        "gradedTaskCount": sum(any(row["gradingStatus"] == "graded" for row in task_rows) for task_rows in tasks.values()),
        "submissionRate": submission_rate(submitted, len(rows)),
        "highScoreRate": ratio(high, len(averages)),
        "attentionCount": attention,
        "scoreBands": score_bands(averages),
        "submitted": submitted,
        "assigned": len(rows),
        "gradedSubmissions": sum(row["gradingStatus"] == "graded" for row in rows),
        "averages": averages,
    }


def _common_papers(submissions):
    completed, classes_with_data = {}, set()
    for row in submissions:
        if row["gradingStatus"] != "graded":
            continue
        classes_with_data.add(row["classId"])
        completed.setdefault(row["paperId"], set()).add(row["classId"])
    if len(classes_with_data) >= 2:
        shared = {paper for paper, classes in completed.items() if classes_with_data <= classes}
        if shared:
            return shared, "all-classes-with-data", len(classes_with_data)
    shared = {paper for paper, classes in completed.items() if len(classes) >= 2}
    if shared:
        return shared, "at-least-two", len(classes_with_data)
    return set(), "none", len(classes_with_data)


def _grade_tasks(rows):
    grouped = {}
    for row in rows:
        grouped.setdefault(row["taskId"], []).append(row)
    tasks = []
    for task_id, task_rows in grouped.items():
        first = task_rows[0]
        graded = [row for row in task_rows if row["gradingStatus"] == "graded"]
        submitted = sum(row["status"] == "submitted" for row in task_rows)
        tasks.append(
            {
                "taskId": task_id,
                "title": first["title"],
                "paperId": first["paperId"],
                "paperTitle": first["paperTitle"],
                "publishedAt": instant(first["publishedAt"]),
                "classCount": len({row["classId"] for row in task_rows}),
                "gradedClassCount": len({row["classId"] for row in graded}),
                "averageScoreRate": mean(
                    value for row in graded if (value := rate(row["totalScore"], row["fullScore"])) is not None
                ),
                "submissionRate": submission_rate(submitted, len(task_rows)),
                "gradedCount": len(graded),
                "assignedCount": len(task_rows),
            }
        )
    tasks.sort(key=lambda row: (row["publishedAt"], row["taskId"]))
    return tasks


def _grade_knowledge(items, classrooms):
    by_class, merged = {}, []
    for item in items:
        by_class.setdefault(item["classId"], []).append(item)
        merged.append(item)
    trees = {class_id: {node["nodeId"]: node for node in cohort_knowledge(class_items)[0]} for class_id, class_items in by_class.items()}
    nodes, coverage = cohort_knowledge(merged)
    for node in nodes:
        rates = []
        for room in classrooms:
            found = trees.get(room["classId"], {}).get(node["nodeId"])
            rates.append(
                {
                    "classId": room["classId"],
                    "className": room["className"],
                    "rate": None if found is None else found["rate"],
                    "answerCount": 0 if found is None else found["answerCount"],
                    "studentCount": 0 if found is None else found["studentCount"],
                }
            )
        node["classRates"] = rates
        node["weakness"] = weakness_kind(node["rate"], [item["rate"] for item in rates])
    return nodes, coverage


def _summary(classrooms, graded_tasks, enabled, rule, paper_count, classes_with_data):
    names = "、".join(room["className"] for room in classrooms) or "暂无班级"
    base = f"当前覆盖 {len(classrooms)} 个班（{names}），共 {graded_tasks} 次已阅任务"
    if not enabled:
        return base + "。当前统计该年级范围内的全部任务，未限制为共同试卷。"
    if rule == "all-classes-with-data":
        detail = f"共同试卷是有数据的全部 {classes_with_data} 个班都已完成阅卷的试卷，共 {paper_count} 套"
    elif rule == "at-least-two":
        detail = f"没有试卷被全部有数据的 {classes_with_data} 个班共同完成，已改为至少 2 个班共同完成的试卷，共 {paper_count} 套"
    else:
        detail = "没有至少 2 个班共同完成的试卷，本次对比没有计入任务"
    return f"{base}。仅对比同卷模式下，{detail}。"


def _grade(packet, options, filters, grade_level, admin):
    classrooms = [
        {
            "classId": str(row["classId"]),
            "className": row["className"],
            "classNumber": row["classNumber"],
            "canViewClassAnalysis": bool(admin or row["isTeaching"]),
            "activeStudentCount": row["activeStudentCount"],
        }
        for row in packet["classrooms"]
    ]
    submissions = [
        {
            "classId": str(row["classId"]),
            "taskId": str(row["taskId"]),
            "title": row["title"],
            "paperId": str(row["paperId"]),
            "paperTitle": row["paperTitle"],
            "publishedAt": row["publishedAt"],
            "studentId": str(row["studentId"]),
            "status": row["status"],
            "gradingStatus": row["gradingStatus"],
            "fullScore": row["fullScore"],
            "totalScore": row["totalScore"],
        }
        for row in packet["submissions"]
    ]
    items = [
        {
            "classId": str(row["classId"]),
            "paperId": str(row["paperId"]),
            "knowledge": row["knowledge"],
            "answerCount": row["answerCount"],
            "scoreSum": row["scoreSum"],
            "fullScoreSum": row["fullScoreSum"],
            "taskIds": [str(value) for value in row["taskIds"] or []],
            "studentIds": [str(value) for value in row["studentIds"] or []],
        }
        for row in packet["knowledge_items"]
    ]
    rule = classes_with_data = None
    if filters.commonPapersOnly:
        papers, rule, classes_with_data = _common_papers(submissions)
        submissions = [row for row in submissions if row["paperId"] in papers]
        items = [row for row in items if row["paperId"] in papers]
    metrics = {room["classId"]: _class_metrics([row for row in submissions if row["classId"] == room["classId"]]) for room in classrooms}
    grade_average = mean(row["averageScoreRate"] for row in metrics.values() if row["averageScoreRate"] is not None)
    classes = []
    for room in classrooms:
        row = metrics[room["classId"]]
        classes.append(
            {
                **room,
                "gradedTaskCount": row["gradedTaskCount"],
                "submissionRate": row["submissionRate"],
                "averageScoreRate": row["averageScoreRate"],
                "highScoreRate": row["highScoreRate"],
                "attentionCount": row["attentionCount"],
                "deltaFromGrade": None
                if row["averageScoreRate"] is None or grade_average is None
                else number(Decimal(str(row["averageScoreRate"])) - Decimal(str(grade_average))),
                "scoreBands": row["scoreBands"],
            }
        )
    tasks = _grade_tasks(submissions)
    knowledge, knowledge_coverage = _grade_knowledge(items, classrooms)
    paper_count = len({row["paperId"] for row in tasks})
    graded_tasks = sum(task["gradedCount"] > 0 for task in tasks)
    submitted = sum(row["submitted"] for row in metrics.values())
    assigned = sum(row["assigned"] for row in metrics.values())
    pooled = [value for row in metrics.values() for value in row["averages"]]
    return {
        "options": options,
        "scope": {
            "schoolYear": filters.schoolYear,
            "gradeLevel": grade_level,
            "subject": filters.subject,
            "from": filters.from_,
            "to": filters.to,
            "commonPapersOnly": filters.commonPapersOnly,
        },
        "asOf": timestamp(packet["as_of"]),
        "coverage": {
            "summary": _summary(classrooms, graded_tasks, filters.commonPapersOnly, rule, paper_count, classes_with_data),
            "classes": [
                {
                    "classId": room["classId"],
                    "className": room["className"],
                    "classNumber": room["classNumber"],
                    "canViewClassAnalysis": room["canViewClassAnalysis"],
                    "activeStudentCount": room["activeStudentCount"],
                }
                for room in classrooms
            ],
            "taskCount": len(tasks),
            "gradedTaskCount": graded_tasks,
            "paperCount": paper_count,
            "commonPaperCount": paper_count if filters.commonPapersOnly else None,
            "commonPaperRule": rule,
            "classesWithData": classes_with_data if filters.commonPapersOnly else None,
            "gradedSubmissionCount": sum(row["gradedSubmissions"] for row in metrics.values()),
            "assigned": assigned,
            "submitted": submitted,
            "averageSubmissionRate": submission_rate(submitted, assigned),
            "averageScoreRate": grade_average,
            "scoreBands": score_bands(pooled),
        },
        "knowledgeCoverage": knowledge_coverage,
        "knowledge": knowledge,
        "classes": classes,
        "tasks": tasks,
    }
