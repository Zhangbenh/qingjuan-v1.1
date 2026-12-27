"""Mastery rates for assembly use formal scores and the latest attempt of each question."""

from uuid import uuid4

from .knowledge_support import POINT_A, POINT_B, POINT_C
from .paper_support import create_paper, new_item
from .question_support import create_question, question_payload
from .roster_support import request_write, snapshot_rows
from .task_support import add_students, publish_ok, seed_recipient_answers
from .test_foundation_api import API, assert_contract, assert_error, bootstrap, headers, login
from .test_paper_assembly import make_question


def mastery(client, **changes):
    body = {
        "subject": "科学",
        "pointIds": [str(POINT_A), str(POINT_B), str(POINT_C)],
        "gradeLevel": 5,
        "scope": "grade",
        **changes,
    }
    return request_write(client, "POST", "/teacher/papers/auto-assembly/mastery", body)


def essay(client, stem, point):
    payload = question_payload("essay")
    payload["content"]["stem"] = [{"type": "text", "text": stem}]
    payload["content"]["knowledgePointIds"] = [str(point)]
    return create_question(client, payload)


def graded_paper(client, database, records, question, score, *, class_id=None, title="掌握情况"):
    paper = create_paper(
        client,
        [new_item("essay", score=10, source=question["id"], content=question["content"])],
        title=title,
    )["paper"]
    student = records["student"]
    task, _ = publish_ok(
        client,
        paper,
        [class_id or records["class_a"]],
        title=title,
        studentIds=[str(student)],
    )
    seed_recipient_answers(database, task, paper, submitted_scores={student: [score]})
    return paper


def point_row(body, point_id):
    return next(item for item in body["points"] if item["pointId"] == str(point_id))


def test_mastery_bands_use_latest_attempt_and_one_question_is_weak(client, records, database):
    login(client)
    once = essay(client, "只考过一次", POINT_A)
    weak_a = essay(client, "薄弱甲", POINT_B)
    weak_b = essay(client, "薄弱乙", POINT_B)
    mid_a = essay(client, "巩固甲", POINT_C)
    mid_b = essay(client, "巩固乙", POINT_C)
    graded_paper(client, database, records, once, 10, title="一次满分")
    graded_paper(client, database, records, weak_a, 7, title="薄弱一")
    graded_paper(client, database, records, weak_b, 8, title="薄弱二")
    graded_paper(client, database, records, mid_a, 8, title="巩固一")
    graded_paper(client, database, records, mid_b, 9, title="巩固二")

    again = create_paper(
        client,
        [new_item("essay", score=10, source=once["id"], content=once["content"])],
        title="再考一次",
    )["paper"]
    task, _ = publish_ok(client, again, [records["class_a"]], title="再考一次", studentIds=[str(records["student"])])
    seed_recipient_answers(database, task, again, submitted_scores={records["student"]: [0]})

    response = mastery(client)
    assert response.status_code == 200, response.text
    assert_contract(response, "AutoAssemblyMastery")
    body = response.json()
    once_row = point_row(body, POINT_A)
    assert once_row["scoreRate"] == 0
    assert once_row["testedQuestionCount"] == 1
    assert once_row["band"] == "weak"
    weak = point_row(body, POINT_B)
    assert weak["scoreRate"] == 75
    assert weak["testedQuestionCount"] == 2
    assert weak["band"] == "weak"
    mid = point_row(body, POINT_C)
    assert mid["scoreRate"] == 85
    assert mid["band"] == "consolidate"


def test_strong_point_stays_above_ninety_and_untested_has_no_rate(client, records, database):
    login(client)
    first = essay(client, "掌握甲", POINT_A)
    second = essay(client, "掌握乙", POINT_A)
    graded_paper(client, database, records, first, 10, title="掌握一")
    graded_paper(client, database, records, second, 9, title="掌握二")
    body = mastery(client).json()
    strong = point_row(body, POINT_A)
    assert strong["scoreRate"] == 95
    assert strong["band"] == "strong"
    empty = point_row(body, POINT_C)
    assert empty["scoreRate"] is None
    assert empty["testedQuestionCount"] == 0
    assert empty["band"] == "untested"
    assert empty["usableCount"] == 0
    assert empty["questionIds"] == []
    assert strong["questionIds"]


def test_class_scope_ignores_other_classes_and_grade_scope_combines(client, records, database):
    login(client)
    question = essay(client, "分班题", POINT_A)
    other = essay(client, "分班对照", POINT_A)
    graded_paper(client, database, records, question, 4, title="一班低分")
    graded_paper(client, database, records, other, 6, title="一班对照")
    class_b_student = add_students(database, records["class_b"], count=1, prefix="二班学生")[0]
    paper = create_paper(
        client,
        [
            new_item("essay", order=1, score=10, source=question["id"], content=question["content"]),
            new_item("essay", order=2, score=10, source=other["id"], content=other["content"]),
        ],
        title="二班高分",
    )["paper"]
    task, _ = publish_ok(
        client, paper, [records["class_b"]], title="二班高分", studentIds=[str(class_b_student)]
    )
    seed_recipient_answers(database, task, paper, submitted_scores={class_b_student: [10, 10]})

    class_a = mastery(client, scope="class", classId=str(records["class_a"])).json()
    assert point_row(class_a, POINT_A)["scoreRate"] == 50
    class_b = mastery(client, scope="class", classId=str(records["class_b"])).json()
    assert point_row(class_b, POINT_A)["scoreRate"] == 100
    grade = mastery(client, scope="grade").json()
    assert point_row(grade, POINT_A)["scoreRate"] == 75


def test_mastery_is_read_only_and_hides_classes_the_teacher_cannot_analyze(client, records, database):
    login(client)
    question = make_question(client, "只读题", [POINT_A])
    before = {
        name: snapshot_rows(database, f"SELECT * FROM public.{name} ORDER BY id")
        for name in ("papers", "paper_items", "tasks", "answer_records", "questions")
    }
    assert mastery(client).status_code == 200
    after = {
        name: snapshot_rows(database, f"SELECT * FROM public.{name} ORDER BY id")
        for name in before
    }
    assert after == before
    client.post(API + "/auth/logout", headers=headers(bootstrap(client)["csrfToken"]))
    login(client, "fixture.teacher.b")
    hidden = mastery(client, scope="class", classId=str(records["class_a"]))
    assert_error(hidden, 404, "RESOURCE_NOT_FOUND")
    client.post(API + "/auth/logout", headers=headers(bootstrap(client)["csrfToken"]))
    login(client, "fixture.student")
    denied = client.post(
        API + "/teacher/papers/auto-assembly/mastery",
        headers=headers(bootstrap(client)["csrfToken"]),
        json={
            "subject": "科学",
            "pointIds": [str(POINT_A)],
            "gradeLevel": 5,
            "scope": "grade",
        },
    )
    assert_error(denied, 403, "FORBIDDEN")
    assert question["id"]
    assert uuid4()
