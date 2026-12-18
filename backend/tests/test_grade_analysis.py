"""Grade analysis is an aggregate view: untaught classes expose no student records."""

import json

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

from .knowledge_support import POINT_A
from .paper_support import create_paper, new_item
from .support import ORIGIN
from .task_support import add_students, publish_ok, seed_recipient_answers, teach
from .test_foundation_api import API, PASSWORD, assert_error, login
from .test_student_tasks import student_client

BASE = "/teacher/learning/grades/5"
RANGE = {
    "schoolYear": "2026-2027",
    "subject": "科学",
    "from": "2000-01-01T00:00:00Z",
    "to": "2100-01-01T00:00:00Z",
}


@pytest.fixture(autouse=True)
def teacher_a_reads_as_an_ordinary_teacher(database, records):
    with database.connect() as connection:
        connection.execute("UPDATE public.users SET is_admin=true WHERE id=%s", (records["teacher_empty"],))
        connection.execute("UPDATE public.users SET is_admin=false WHERE id=%s", (records["teacher_a"],))


def read(client, grade=5, **params):
    response = client.get(API + f"/teacher/learning/grades/{grade}", params=RANGE | params)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    return response.json()


def publish_pairs(client, paper, pairs, title):
    classes = list(dict.fromkeys(class_id for _, class_id in pairs))
    task, _ = publish_ok(
        client,
        paper,
        classes,
        title=title,
        studentIds=[str(student) for student, _ in pairs],
        studentClasses=[{"studentId": str(student), "classId": str(class_id)} for student, class_id in pairs],
    )
    return task


def assert_aggregate(body, forbidden):
    text = json.dumps(body, ensure_ascii=False)
    for secret in forbidden:
        assert secret not in text

    def walk(node):
        if isinstance(node, dict):
            assert "studentId" not in node and "students" not in node
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(body)


def test_grade_compares_classes_without_leaking_untaught_students(client, records, database, settings):
    login(client)
    graded_a, pending_a = add_students(database, records["class_a"], count=2, prefix="甲班已阅")
    graded_b, pending_b = add_students(database, records["class_b"], count=2, prefix="乙班已阅")
    secret_name = "未任教隐私甲"
    secret = add_students(database, records["class_a"], prefix=secret_name)[0]
    shared = create_paper(client, [new_item(score=10)], title="共同卷")["paper"]
    shared_task = publish_pairs(
        client,
        shared,
        [(graded_a, records["class_a"]), (pending_a, records["class_a"]), (graded_b, records["class_b"]), (pending_b, records["class_b"])],
        "2026-2027第一学期五年级第一单元微小世界复测卷",
    )
    seed_recipient_answers(database, shared_task, shared, submitted_scores={graded_a: [9], pending_a: [None], graded_b: [4], pending_b: [None]})
    exclusive = create_paper(client, [new_item(score=10)], title="一班独有卷")["paper"]
    exclusive_task = publish_pairs(client, exclusive, [(graded_a, records["class_a"])], "一班独有卷")
    seed_recipient_answers(database, exclusive_task, exclusive, submitted_scores={graded_a: [0]})
    forbidden = [
        secret_name, str(secret), str(graded_a), str(graded_b), str(pending_a), str(pending_b),
        "甲班已阅", "乙班已阅", "验证学生", "验证停用学生", "FIXTURE-001", "FIXTURE-003",
    ]

    with TestClient(create_app(settings), base_url=ORIGIN) as teacher_b:
        login(teacher_b, "fixture.teacher.b", PASSWORD)
        _assert_grade_privacy(teacher_b, forbidden)


def _assert_grade_privacy(client, forbidden):
    body = read(client)
    assert_aggregate(body, forbidden)
    classes = {row["className"]: row for row in body["classes"]}
    assert set(classes) == {"验证一班", "验证二班", "独立三班"}
    assert classes["验证一班"]["canViewClassAnalysis"] is False
    assert classes["验证二班"]["canViewClassAnalysis"] is True
    assert classes["独立三班"]["canViewClassAnalysis"] is False
    assert classes["验证一班"]["averageScoreRate"] == 45
    assert classes["验证二班"]["averageScoreRate"] == 40
    assert classes["独立三班"]["averageScoreRate"] is None
    assert classes["验证二班"]["highScoreRate"] == 0
    assert classes["验证二班"]["attentionCount"] == 1
    assert body["coverage"]["averageScoreRate"] == 42.5
    assert body["coverage"]["gradedSubmissionCount"] == 3
    assert classes["验证一班"]["deltaFromGrade"] == 2.5
    point = next(node for node in body["knowledge"] if node["nodeId"] == str(POINT_A))
    assert point["weakness"] == "grade-wide"
    assert {item["className"]: item["rate"] for item in point["classRates"] if item["rate"] is not None} == {"验证一班": 45, "验证二班": 40}

    shared_only = read(client, commonPapersOnly="true")
    assert_aggregate(shared_only, forbidden)
    assert shared_only["coverage"]["commonPaperRule"] == "all-classes-with-data"
    assert shared_only["coverage"]["commonPaperCount"] == 1
    assert shared_only["coverage"]["classesWithData"] == 2
    compared = {row["className"]: row["averageScoreRate"] for row in shared_only["classes"]}
    assert compared["验证一班"] == 90 and compared["验证二班"] == 40
    assert shared_only["coverage"]["averageScoreRate"] == 65
    assert "一班独有卷" not in json.dumps(shared_only, ensure_ascii=False)
    assert any("微小世界复测卷" in task["title"] for task in shared_only["tasks"])
    assert "验证一班、验证二班、独立三班" in shared_only["coverage"]["summary"]
    narrowed = next(node for node in shared_only["knowledge"] if node["nodeId"] == str(POINT_A))
    assert narrowed["rate"] == 65 and narrowed["weakness"] == "class-specific"
    assert "没有试卷被全部有数据的班级共同完成" not in shared_only["coverage"]["summary"]
    assert "都已完成阅卷的试卷，共 1 套" in shared_only["coverage"]["summary"]


def test_common_papers_fall_back_to_two_classes_and_can_match_nothing(client, records, database):
    login(client)
    student_a = add_students(database, records["class_a"], prefix="共同甲")[0]
    student_b = add_students(database, records["class_b"], prefix="共同乙")[0]
    student_c = add_students(database, records["class_private"], prefix="共同丙")[0]
    teach(database, records["teacher_a"], records["class_private"])
    pairs = {
        "甲乙共同卷": [(student_a, records["class_a"]), (student_b, records["class_b"])],
        "甲丙共同卷": [(student_a, records["class_a"]), (student_c, records["class_private"])],
        "只有甲班卷": [(student_a, records["class_a"])],
    }
    for title, chosen in pairs.items():
        paper = create_paper(client, [new_item(score=10)], title=title)["paper"]
        task = publish_pairs(client, paper, chosen, title)
        seed_recipient_answers(database, task, paper, submitted_scores={student: [8] for student, _ in chosen})
    body = read(client, commonPapersOnly="true")
    assert body["coverage"]["commonPaperRule"] == "at-least-two"
    assert body["coverage"]["commonPaperCount"] == 2
    assert body["coverage"]["classesWithData"] == 3
    titles = {task["title"] for task in body["tasks"]}
    assert titles == {"甲乙共同卷", "甲丙共同卷"}
    assert "至少 2 个班共同完成的试卷，共 2 套" in body["coverage"]["summary"]
    assert_aggregate(body, ["共同甲", "共同乙", "共同丙", str(student_a), str(student_b), str(student_c)])

    none = read(client, **{"from": "2099-01-01T00:00:00Z", "to": "2099-02-01T00:00:00Z", "commonPapersOnly": "true"})
    assert none["coverage"]["taskCount"] == 0
    assert none["coverage"]["averageScoreRate"] is None
    assert none["coverage"]["commonPaperRule"] == "none"
    assert none["coverage"]["commonPaperCount"] == 0
    assert none["knowledge"] == []
    assert all(band["count"] == 0 for band in none["coverage"]["scoreBands"])
    assert "没有至少 2 个班共同完成的试卷" in none["coverage"]["summary"]
    assert {row["className"] for row in none["classes"]} == {"验证一班", "验证二班", "独立三班"}


def test_grade_permissions_and_empty_options(client, records, settings):
    assert_error(client.get(API + BASE, params=RANGE), 401, "SESSION_REQUIRED")
    with student_client(settings) as pupil:
        assert_error(pupil.get(API + BASE, params=RANGE), 403, "FORBIDDEN")
    login(client)
    assert_error(client.get(API + "/teacher/learning/grades/0", params=RANGE), 422, "VALIDATION_ERROR")
    assert_error(client.get(API + "/teacher/learning/grades/13", params=RANGE), 422, "VALIDATION_ERROR")
    assert_error(client.get(API + BASE, params=RANGE | {"schoolYear": "2026-2028"}), 422, "VALIDATION_ERROR")
    assert_error(client.get(API + BASE, params=RANGE | {"commonPapersOnly": "yes"}), 422, "VALIDATION_ERROR")
    assert_error(client.get(API + BASE, params=RANGE | {"extra": "1"}), 422, "VALIDATION_ERROR")
    unknown = read(client, schoolYear="2030-2031")
    assert unknown["classes"] == []
    assert unknown["coverage"]["averageScoreRate"] is None
    assert "2026-2027" in unknown["options"]["schoolYears"]
    assert 5 in unknown["options"]["gradesByYear"]["2026-2027"]
    with TestClient(create_app(settings), base_url=ORIGIN) as admin_client:
        login(admin_client, "fixture.teacher.empty", PASSWORD)
        admin = read(admin_client)
    assert admin["classes"] and all(row["canViewClassAnalysis"] for row in admin["classes"])
