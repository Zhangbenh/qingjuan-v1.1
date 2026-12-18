"""Class analysis reads formal scores only and stays inside the class a teacher may see."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

from .knowledge_support import POINT_A, seed_legacy_browser_paper
from .paper_support import create_paper, new_item
from .support import ORIGIN
from .task_support import add_students, publish_ok, seed_recipient_answers
from .test_foundation_api import API, assert_error, login
from .test_student_tasks import student_client

BASE = "/teacher/learning/classes"
RANGE = {"subject": "科学", "from": "2000-01-01T00:00:00Z", "to": "2100-01-01T00:00:00Z"}


@pytest.fixture(autouse=True)
def teacher_a_reads_as_an_ordinary_teacher(database, records):
    with database.connect() as connection:
        connection.execute("UPDATE public.users SET is_admin=true WHERE id=%s", (records["teacher_empty"],))
        connection.execute("UPDATE public.users SET is_admin=false WHERE id=%s", (records["teacher_a"],))


def read(client, class_id, **params):
    response = client.get(API + f"{BASE}/{class_id}", params=RANGE | params)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    return response.json()


def test_pending_scores_are_excluded_and_students_are_tiered(client, records, database):
    login(client)
    first, second, missing = add_students(database, records["class_a"], count=3, prefix="班级学生")
    recipients = [str(first), str(second), str(missing)]
    early = create_paper(client, [new_item(score=10)], title="第一次")["paper"]
    early_task, _ = publish_ok(client, early, [records["class_a"]], title="第一次", studentIds=recipients)
    seed_recipient_answers(database, early_task, early, submitted_scores={first: [8], second: [None]})
    later = create_paper(client, [new_item(score=10)], title="第二次")["paper"]
    later_task, _ = publish_ok(client, later, [records["class_a"]], title="第二次", studentIds=recipients)
    seed_recipient_answers(database, later_task, later, submitted_scores={first: [4]})

    body = read(client, records["class_a"])
    assert body["classroom"]["classId"] == str(records["class_a"])
    assert body["coverage"]["taskCount"] == 2
    assert body["coverage"]["graded"] == 2
    assert body["coverage"]["pending"] == 1
    assert body["coverage"]["averageScoreRate"] == 60
    assert body["coverage"]["scoreBands"][3]["count"] == 1
    assert sum(band["count"] for band in body["coverage"]["scoreBands"]) == 1
    students = {row["number"]: row for row in body["students"] if row["name"].startswith("班级学生")}
    assert len(students) == 3
    graded = next(row for row in students.values() if row["gradedTaskCount"] == 2)
    assert graded["averageScoreRate"] == 60
    assert graded["delta"] == -40
    assert "attention" in graded["flags"] and "declining" in graded["flags"]
    assert "low-average" not in graded["flags"]
    absent = next(row for row in students.values() if row["unsubmittedCount"] == 2)
    assert absent["averageScoreRate"] is None
    assert absent["flags"] == ["attention", "missing"]
    pending = next(row for row in students.values() if row["pendingCount"] == 1)
    assert pending["averageScoreRate"] is None and pending["gradedTaskCount"] == 0
    assert [row["averageScoreRate"] for row in body["tasks"]] == [80, 40]
    point = next(node for node in body["knowledge"] if node["nodeId"] == str(POINT_A))
    assert point["nodeType"] == "point" and point["rate"] == 60 and point["answerCount"] == 2
    unit = next(node for node in body["knowledge"] if node["nodeType"] == "unit")
    lesson = next(node for node in body["knowledge"] if node["nodeType"] == "lesson")
    assert unit["rate"] == lesson["rate"] == point["rate"]
    assert body["knowledgeCoverage"]["unclassifiedAnswers"] == 0

    detail = read(client, records["class_a"], pointId=POINT_A)["knowledgeDetail"]
    assert detail["pointId"] == str(POINT_A)
    assert detail["students"][0]["studentId"] == graded["studentId"]
    assert detail["students"][0]["rate"] == 60
    assert sum(question["answerCount"] for question in detail["questions"]) == 2
    assert [question["rate"] for question in detail["questions"]] == [40, 80]


def test_empty_range_and_unclassified_answers_stay_separate(client, records, database):
    login(client)
    from .dashboard_support import historical_task

    student = add_students(database, records["class_a"], prefix="空范围")[0]
    legacy = seed_legacy_browser_paper(database, records)
    legacy_paper = client.get(API + f"/teacher/papers/{legacy['paperId']}").json()
    legacy_task = historical_task(database, records, legacy_paper, title="未归类卷")
    seed_recipient_answers(database, legacy_task, legacy_paper, submitted_scores={student: [1.5]})
    body = read(client, records["class_a"])
    assert body["knowledge"] == []
    assert body["knowledgeCoverage"]["unclassifiedAnswers"] == 1
    assert body["knowledgeCoverage"]["classifiedAnswers"] == 0
    assert body["coverage"]["averageScoreRate"] == 50
    empty = read(
        client,
        records["class_a"],
        **{"from": "2099-01-01T00:00:00Z", "to": "2099-02-01T00:00:00Z"},
    )
    assert empty["coverage"]["taskCount"] == 0
    assert empty["coverage"]["averageScoreRate"] is None
    assert empty["coverage"]["averageSubmissionRate"] is None
    assert empty["tasks"] == [] and empty["knowledge"] == []
    assert all(band["count"] == 0 for band in empty["coverage"]["scoreBands"])
    assert all(row["averageScoreRate"] is None for row in empty["students"])
    assert empty["coverage"]["ungradedStudentCount"] == len(empty["students"]) > 0


def test_partial_credit_counts_for_knowledge_but_not_as_a_task_zero(client, records, database):
    login(client)
    student = add_students(database, records["class_a"], prefix="部分阅卷")[0]
    paper = create_paper(client, [new_item(order=1, score=10), new_item(order=2, score=10)], title="两题")["paper"]
    task, _ = publish_ok(
        client, paper, [records["class_a"]], title="两题", studentIds=[str(student)]
    )
    seed_recipient_answers(database, task, paper, submitted_scores={student: [0, None]})
    body = read(client, records["class_a"])
    assert body["coverage"]["graded"] == 0
    assert body["coverage"]["pending"] == 1
    assert body["coverage"]["averageScoreRate"] is None
    point = next(node for node in body["knowledge"] if node["nodeId"] == str(POINT_A))
    assert point["rate"] == 0 and point["answerCount"] == 1


def test_permissions_match_class_visibility(client, records, database, settings):
    assert_error(client.get(API + f"{BASE}/{records['class_a']}", params=RANGE), 401, "SESSION_REQUIRED")
    login(client)
    assert_error(client.get(API + f"{BASE}/{uuid4()}", params=RANGE), 404, "RESOURCE_NOT_FOUND")
    assert_error(
        client.get(API + f"{BASE}/{records['class_a']}", params={**RANGE, "extra": "1"}),
        422,
        "VALIDATION_ERROR",
    )
    assert_error(
        client.get(API + f"{BASE}/{records['class_private']}", params=RANGE),
        404,
        "RESOURCE_NOT_FOUND",
    )
    assert_error(
        client.get(API + f"{BASE}/{records['class_archived']}", params=RANGE),
        404,
        "RESOURCE_NOT_FOUND",
    )
    with TestClient(create_app(settings), base_url=ORIGIN) as teacher_b:
        login(teacher_b, "fixture.teacher.b")
        assert_error(
            teacher_b.get(API + f"{BASE}/{records['class_a']}", params=RANGE),
            404,
            "RESOURCE_NOT_FOUND",
        )
        own = read(teacher_b, records["class_b"])
        assert own["classroom"]["name"] == "验证二班"
        assert own["students"]
    with TestClient(create_app(settings), base_url=ORIGIN) as admin:
        login(admin, "fixture.teacher.empty")
        archived = read(admin, records["class_archived"])
        assert archived["classroom"]["status"] == "archived"
        private = read(admin, records["class_private"])
        assert private["classroom"]["classId"] == str(records["class_private"])
    with student_client(settings) as student:
        assert_error(student.get(API + f"{BASE}/{records['class_a']}", params=RANGE), 403, "FORBIDDEN")
