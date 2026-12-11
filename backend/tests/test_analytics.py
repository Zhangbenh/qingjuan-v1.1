"""Task analyses preserve frozen scopes, exact decimals and consistent pagination."""

from copy import deepcopy
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

from .grading_support import answer_detail, confirm_grade, discard_draft, save_draft
from .paper_support import create_paper, new_item
from .question_support import create_question, question_payload
from .roster_support import request_write, snapshot_rows
from .support import ORIGIN
from .task_support import add_students, publish_ok, seed_recipient_answers
from .test_foundation_api import API, assert_contract, assert_error, bootstrap, headers, login
from .test_student_tasks import save, start, student_client, submit, versions


def read(client, task, endpoint="analysis", **params):
    response = client.get(API + f"/teacher/tasks/{task['taskId']}/{endpoint}", params=params)
    assert response.status_code == 200, response.text
    assert_contract(response, "TaskAnalysis" if endpoint == "analysis" else "TaskResultsPage")
    return response.json()


def respondents_path(task_id, paper_item_id):
    return API + f"/teacher/tasks/{task_id}/analysis/questions/{paper_item_id}/respondents"


def read_respondents(client, task, item, **params):
    response = client.get(respondents_path(task["taskId"], item["paperItemId"]), params=params)
    assert response.status_code == 200, response.text
    assert_contract(response, "QuestionRespondentsPage")
    return response.json()


def published(client, records, *, scores=(5, 5, 5, 5, 5), both=True):
    login(client)
    kinds = ["single", "multiple", "judge", "blank", "essay"]
    paper = create_paper(
        client,
        [
            new_item(kind, order=i, score=score)
            for i, (kind, score) in enumerate(zip(kinds, scores, strict=True), 1)
        ],
    )["paper"]
    task, _ = publish_ok(
        client, paper, [records["class_a"], records["class_b"]] if both else [records["class_a"]]
    )
    return task, paper


def stable(data):
    return {key: value for key, value in data.items() if key != "asOf"}


def test_empty_packets_are_read_only_and_preserve_all_frozen_columns(client, records, database):
    task, paper = published(client, records)
    before = snapshot_rows(database, "SELECT * FROM public.task_students ORDER BY id")
    analysis = read(client, task)
    assert analysis["stats"] == {
        "expected": 2,
        "submitted": 0,
        "pending": 0,
        "graded": 0,
        "average": None,
        "min": None,
        "max": None,
        "fullScore": 25,
    }
    assert [band["count"] for band in analysis["distribution"]] == [0] * 5
    assert all(
        q["rate"] is None and q["average"] is None and q["gradedCount"] == 0
        for q in analysis["questions"]
    )
    assert analysis["questions"][0]["optionCounts"] == {"A": 0, "B": 0}
    matrix = read(client, task, "results")
    assert [q["paperItemId"] for q in matrix["questions"]] == [
        q["paperItemId"] for q in paper["items"]
    ]
    assert len(matrix["items"]) == 2
    for row in matrix["items"]:
        assert row["totalScore"] is None and row["gradingStatus"] == "not_submitted"
        assert all(
            cell["answerId"] is None
            and cell["score"] is None
            and cell["answerState"] == "not_submitted"
            for cell in row["cells"]
        )
    assert snapshot_rows(database, "SELECT * FROM public.task_students ORDER BY id") == before
    assert snapshot_rows(database, "SELECT * FROM public.answer_records") == []


def test_partial_zero_and_full_grades_have_independent_denominators(client, records, database):
    extra = add_students(database, records["class_a"], count=3)
    task, paper = published(client, records)
    seed_recipient_answers(
        database,
        task,
        paper,
        draft_ids=[records["student_b"]],
        submitted_scores={
            records["student"]: [0, 5, 5, None, None],
            extra[0]: [0] * 5,
            extra[1]: [5] * 5,
        },
    )
    analysis = read(client, task)
    assert analysis["stats"] == {
        "expected": 5,
        "submitted": 3,
        "pending": 1,
        "graded": 2,
        "average": 12.5,
        "min": 0,
        "max": 25,
        "fullScore": 25,
    }
    question = analysis["questions"][0]
    assert (
        question["average"] == 1.67
        and question["rate"] == 33.33
        and question["correctRate"] == 33.33
    )
    assert question["gradedCount"] == 3 and question["optionCounts"] == {
        "A": 3,
        "B": 0,
    }
    assert analysis["questions"][1]["optionCounts"] == {"A": 3, "B": 3}
    assert analysis["questions"][2]["optionCounts"] == {"true": 0, "false": 3}
    assert analysis["questions"][3]["correctRate"] is None
    assert [band["count"] for band in analysis["distribution"]] == [1, 0, 0, 0, 1]
    matrix = read(client, task, "results")
    students = {row["student"]["studentId"]: row for row in matrix["items"]}
    assert students[str(extra[0])]["totalScore"] == 0
    assert students[str(records["student"])]["totalScore"] is None
    draft = students[str(records["student_b"])]
    assert draft["answerStatus"] == "draft" and all(
        cell["answerId"] is None for cell in draft["cells"]
    )
    scoped = read(client, task, classId=str(records["class_b"]))
    assert scoped["stats"]["expected"] == 1 and scoped["stats"]["submitted"] == 0
    scoped_matrix = read(client, task, "results", classId=str(records["class_b"]))
    assert scoped_matrix["total"] == 1 and len(scoped_matrix["items"]) == 1


def test_matrix_sorts_full_scope_before_pagination_with_stable_ties(client, records, database):
    zero, tied_a, tied_b, pending, _ = add_students(database, records["class_a"], count=5)
    task, paper = published(client, records)
    seed_recipient_answers(
        database,
        task,
        paper,
        submitted_scores={
            records["student"]: [4] * 5,
            records["student_b"]: [5] * 5,
            zero: [0] * 5,
            tied_a: [2] * 5,
            tied_b: [2] * 5,
            pending: [5, 5, 5, 5, None],
        },
    )
    default = read(client, task, "results")
    assert stable(read(client, task, "results", sort="number")) == stable(default)
    graded = [row for row in default["items"] if row["totalScore"] is not None]
    ungraded = [row for row in default["items"] if row["totalScore"] is None]
    assert {row["gradingStatus"] for row in ungraded} == {"pending", "not_submitted"}
    for sort in ("score_asc", "score_desc"):
        ranked = sorted(graded, key=lambda row: row["totalScore"], reverse=(sort == "score_desc"))
        actual = []
        for page in range(1, 5):
            packet = read(client, task, "results", sort=sort, pageSize=2, page=page)
            assert packet["total"] == default["total"]
            actual.extend(packet["items"])
        assert actual == ranked + ungraded

    scoped = read(
        client, task, "results", classId=records["class_a"], sort="score_desc", pageSize=1
    )
    assert scoped["total"] == 6 and scoped["items"][0]["totalScore"] == 20
    path = API + f"/teacher/tasks/{task['taskId']}/results"
    assert_error(client.get(path, params={"sort": "unknown"}), 422, "VALIDATION_ERROR")


def test_drafts_do_not_change_statistics_and_formal_regrade_does(client, records, database):
    task, paper = published(client, records, both=False)
    seed_recipient_answers(
        database, task, paper, submitted_scores={records["student"]: [5, 5, 5, 0, 0]}
    )
    before = read(client, task)
    matrix = read(client, task, "results")
    answer_id = matrix["items"][0]["cells"][4]["answerId"]
    answer = answer_detail(client, task, answer_id)
    saved = save_draft(client, task, answer_id, 5, "草稿不得影响统计", version=answer["version"])
    assert saved.status_code == 200, saved.text
    assert stable(read(client, task)) == stable(before)
    discarded = discard_draft(client, task, answer_id, version=saved.json()["answer"]["version"])
    assert discarded.status_code == 200, discarded.text
    assert stable(read(client, task)) == stable(before)
    response = confirm_grade(
        client, task, answer_id, 5, "正式复核", version=discarded.json()["answer"]["version"]
    )
    assert response.status_code == 200, response.text
    assert read(client, task)["stats"]["average"] == 20
    assert read(client, task, "results")["items"][0]["totalScore"] == 20
    closed = client.post(
        API + f"/teacher/tasks/{task['taskId']}/close",
        headers=headers(bootstrap(client)["csrfToken"]),
    )
    assert closed.status_code == 200, closed.text
    assert read(client, task)["stats"]["average"] == 20


def test_unanswered_partial_blank_and_false_use_answer_content_only(
    client, records, database, settings
):
    task, paper = published(client, records)
    seed_recipient_answers(database, task, paper, draft_ids=[records["student_b"]])
    with student_client(settings) as student:
        start(student, task)
        current = {}
        for item, value in zip(
            paper["items"], ["", [], "false", ["", "部分"], " \n\t\u3000\u00a0"], strict=True
        ):
            response = save(student, task, item, value)
            assert response.status_code == 201, response.text
            current[item["paperItemId"]] = response.json()["version"]
        response = submit(student, task, versions(paper, current))
        assert response.status_code == 200, response.text
    analysis = read(client, task)
    assert [q["unanswered"] for q in analysis["questions"]] == [1, 1, 0, 0, 1]
    row = next(
        row for row in read(client, task, "results")["items"] if row["answerStatus"] == "submitted"
    )
    cells = row["cells"]
    assert [cell["answerState"] for cell in cells] == [
        "unanswered",
        "unanswered",
        "answered",
        "answered",
        "unanswered",
    ]
    assert cells[0]["gradingState"] == "graded" and cells[0]["score"] == 0
    assert cells[4]["gradingState"] == "pending" and cells[4]["score"] is None
    for item, question in zip(paper["items"], analysis["questions"], strict=True):
        for group, count in (
            ("unanswered", question["unanswered"]),
            ("answered", analysis["stats"]["submitted"] - question["unanswered"]),
        ):
            page = read_respondents(client, task, item, group=group)
            assert page["total"] == count
            assert [student["taskStudentId"] for student in page["items"]] == [
                row["taskStudentId"]
            ] * count
            assert page["scope"]["optionId"] is None


def test_respondents_option_membership_and_frozen_scope_paginate_before_returning_names(
    client, records, database, settings
):
    first, draft = add_students(database, records["class_a"], count=2)
    task, paper = published(client, records)
    seed_recipient_answers(
        database,
        task,
        paper,
        draft_ids=[draft],
        submitted_scores={records["student"]: [5, 5, 0, None, None], first: [5, 5, 0, 0, 0]},
    )
    with student_client(settings, name="fixture.student.b") as student:
        start(student, task)
        current = {}
        for item, value in zip(paper["items"], ["B", ["B"], "true", ["", ""], ""], strict=True):
            response = save(student, task, item, value)
            assert response.status_code == 201, response.text
            current[item["paperItemId"]] = response.json()["version"]
        response = submit(student, task, versions(paper, current))
        assert response.status_code == 200, response.text

    names = {
        row["student"]["studentId"]: {
            "taskStudentId": row["taskStudentId"],
            **{
                key: row["student"][key]
                for key in ["studentId", "name", "number", "classId", "className"]
            },
        }
        for row in read(client, task, "results")["items"]
    }
    class_a = str(records["class_a"])
    a_students = [names[str(student)] for student in [records["student"], first]]
    b_student = names[str(records["student_b"])]

    def sort_key(row):
        return row["className"], row["number"], row["taskStudentId"]

    expected_all = sorted([*a_students, b_student], key=sort_key)
    single, multiple, judge, _, _ = paper["items"]

    scoped_analysis = read(client, task, classId=class_a)
    analysis = read(client, task)
    multiple_a = read_respondents(client, task, multiple, group="option", optionId="A")
    assert multiple_a["total"] == analysis["questions"][1]["optionCounts"]["A"] == 2
    assert multiple_a["items"] == sorted(a_students, key=sort_key)
    assert multiple_a["scope"] == {
        "taskId": task["taskId"],
        "classId": None,
        "paperItemId": multiple["paperItemId"],
        "group": "option",
        "optionId": "A",
    }
    assert (multiple_a["page"], multiple_a["pageSize"]) == (1, 20)

    pages = [
        read_respondents(
            client, task, multiple, group="option", optionId="B", page=page, pageSize=1
        )
        for page in (1, 2, 3, 4)
    ]
    assert all(
        page["total"] == analysis["questions"][1]["optionCounts"]["B"] == 3 for page in pages
    )
    assert [row for page in pages for row in page["items"]] == expected_all
    assert pages[-1]["items"] == []
    assert pages[-1]["page"] == 4 and pages[-1]["pageSize"] == 1

    scoped = read_respondents(client, task, multiple, group="option", optionId="B", classId=class_a)
    assert scoped["scope"]["classId"] == class_a
    assert scoped["total"] == scoped_analysis["questions"][1]["optionCounts"]["B"] == 2
    assert scoped["items"] == sorted(a_students, key=sort_key)
    empty = read_respondents(client, task, single, group="option", optionId="B", classId=class_a)
    assert empty["total"] == scoped_analysis["questions"][0]["optionCounts"]["B"] == 0
    assert empty["items"] == []
    false = read_respondents(client, task, judge, group="option", optionId="false")
    assert false["total"] == analysis["questions"][2]["optionCounts"]["false"] == 2
    assert false["items"] == sorted(a_students, key=sort_key)


def test_respondents_rejects_outside_scope_and_invalid_filters(client, records, settings):
    task, paper = published(client, records)
    path = respondents_path(task["taskId"], paper["items"][0]["paperItemId"])
    valid = {"group": "answered"}
    assert_error(
        client.get(path, params={**valid, "classId": str(records["class_private"])}),
        409,
        "SCOPE_CONFLICT",
    )
    assert_error(
        client.get(respondents_path(task["taskId"], uuid4()), params=valid), 409, "SCOPE_CONFLICT"
    )
    assert_error(
        client.get(respondents_path(uuid4(), paper["items"][0]["paperItemId"]), params=valid),
        404,
        "RESOURCE_NOT_FOUND",
    )
    option = {"group": "option", "optionId": "A"}
    assert_error(
        client.get(
            respondents_path(task["taskId"], paper["items"][3]["paperItemId"]), params=option
        ),
        409,
        "SCOPE_CONFLICT",
    )
    assert_error(
        client.get(path, params={"group": "option", "optionId": "Z"}), 409, "SCOPE_CONFLICT"
    )
    for params in (
        {},
        {"group": "option"},
        {"group": "unanswered", "optionId": "A"},
        {"group": "other"},
        {"group": "option", "optionId": ""},
        {"group": "option", "optionId": "A B"},
        {**valid, "page": 0},
        {**valid, "pageSize": 101},
    ):
        assert_error(client.get(path, params=params), 422, "VALIDATION_ERROR")
    with TestClient(create_app(settings), base_url=ORIGIN) as other:
        assert_error(other.get(path, params=valid), 401, "SESSION_REQUIRED")
        login(other, "fixture.teacher.b")
        assert_error(other.get(path, params=valid), 404, "RESOURCE_NOT_FOUND")
    with student_client(settings) as student:
        assert_error(student.get(path, params=valid), 403, "FORBIDDEN")


def test_five_bands_use_unrounded_rates_and_include_full_score(client, records, database):
    extra = add_students(database, records["class_a"], count=4)
    login(client)
    paper = create_paper(client, [new_item("essay", score=10)])["paper"]
    task, _ = publish_ok(client, paper, [records["class_a"], records["class_b"]])
    students = [records["student"], records["student_b"], *extra]
    seed_recipient_answers(
        database,
        task,
        paper,
        submitted_scores=dict(zip(students, [[v] for v in [0, 2, 4, 6, 8, 10]], strict=True)),
    )
    data = read(client, task)
    assert [band["count"] for band in data["distribution"]] == [1, 1, 1, 1, 2]
    assert data["stats"]["average"] == 5


def test_tiny_score_labels_preserve_precision_and_half_up_average(client, records, database):
    login(client)
    paper = create_paper(client, [new_item("essay", score=0.01)])["paper"]
    task, _ = publish_ok(client, paper, [records["class_a"], records["class_b"]])
    seed_recipient_answers(
        database,
        task,
        paper,
        submitted_scores={records["student"]: [0], records["student_b"]: [Decimal(".01")]},
    )
    data = read(client, task)
    assert data["stats"]["average"] == 0.01
    assert "0.002" in data["distribution"][0]["label"]
    assert [band["count"] for band in data["distribution"]] == [1, 0, 0, 0, 1]


@pytest.mark.parametrize("endpoint", ["analysis", "results"])
def test_scope_and_auth_do_not_expose_other_publisher_or_student(
    client, records, database, settings, endpoint
):
    task, _paper = published(client, records)
    path = API + f"/teacher/tasks/{task['taskId']}/{endpoint}"
    assert_error(client.get(path, params={"classId": str(uuid4())}), 409, "SCOPE_CONFLICT")
    assert_error(client.get(path, params={"classId": "invalid"}), 422, "VALIDATION_ERROR")
    assert_error(client.get(path, params={"unexpected": "true"}), 422, "VALIDATION_ERROR")
    with TestClient(create_app(settings), base_url=ORIGIN) as other:
        assert_error(other.get(path), 401, "SESSION_REQUIRED")
        login(other, "fixture.teacher.b")
        assert_error(other.get(path), 404, "RESOURCE_NOT_FOUND")
    with student_client(settings) as student:
        assert_error(student.get(path), 403, "FORBIDDEN")


@pytest.mark.parametrize(
    "params", [{"page": 0}, {"page": "1.1"}, {"pageSize": 101}, {"pageSize": "2e1"}]
)
def test_matrix_rejects_invalid_pagination(client, records, params):
    task, _paper = published(client, records)
    assert_error(
        client.get(API + f"/teacher/tasks/{task['taskId']}/results", params=params),
        422,
        "VALIDATION_ERROR",
    )


def test_matrix_stable_pages_and_history_ignore_current_identity(client, records, database):
    add_students(database, records["class_a"], count=22)
    task, _paper = published(client, records)
    first = read(client, task, "results", pageSize=20)
    second = read(client, task, "results", page=2, pageSize=20)
    assert first["total"] == second["total"] == 24
    assert len(first["items"]) == 20 and len(second["items"]) == 4
    keys = [
        (row["student"]["number"], row["taskStudentId"]) for row in first["items"] + second["items"]
    ]
    assert keys == sorted(keys) and len(set(keys)) == 24
    before = deepcopy(stable(first))
    with database.connect() as conn:
        conn.execute(
            "UPDATE public.users SET name='改名后',identity_number='CHANGED-1' WHERE id=%s",
            (records["student"],),
        )
        conn.execute(
            "UPDATE public.class_members SET left_at=clock_timestamp() WHERE user_id=%s AND subject IS NOT NULL",
            (records["teacher_a"],),
        )
    assert stable(read(client, task, "results", pageSize=20)) == before
    assert read(client, task, "results", page=999)["items"] == []


def test_large_matrix_only_builds_current_page_with_all_999_headers(client, records, database):
    add_students(database, records["class_a"], count=100)
    login(client)
    paper = create_paper(client, [new_item("essay", order=i, score=0.01) for i in range(1, 1000)])[
        "paper"
    ]
    task, _ = publish_ok(client, paper, [records["class_a"]])
    matrix = read(client, task, "results", pageSize=100)
    assert matrix["total"] == 101 and len(matrix["items"]) == 100
    assert len(matrix["questions"]) == 999
    assert all(
        len(row["cells"]) == 999 and all(cell["answerId"] is None for cell in row["cells"])
        for row in matrix["items"]
    )
    last = read(client, task, "results", pageSize=100, page=2)
    assert len(last["items"]) == 1


def test_repeated_source_items_are_independent_and_bank_edits_do_not_change_analysis(
    client, records, database
):
    login(client)
    source = create_question(client)
    paper = create_paper(
        client,
        [
            new_item("single", order=1, score=5, source=source["id"]),
            new_item("single", order=2, score=5, source=source["id"]),
        ],
    )["paper"]
    task, _ = publish_ok(client, paper, [records["class_a"]])
    seed_recipient_answers(database, task, paper, submitted_scores={records["student"]: [1, 5]})
    before = read(client, task)
    assert [q["average"] for q in before["questions"]] == [1, 5]
    assert len({q["paperItemId"] for q in before["questions"]}) == 2
    payload = question_payload()
    payload["content"]["stem"] = [{"type": "text", "text": "新题库题面，不应影响历史分析"}]
    payload["content"]["referenceAnswer"] = "B"
    changed = request_write(
        client,
        "PUT",
        f"/teacher/questions/{source['id']}",
        {
            **payload,
            "expectedUpdatedAt": source["updatedAt"],
        },
    )
    assert changed.status_code == 200, changed.text
    archived = request_write(
        client,
        "PATCH",
        f"/teacher/questions/{source['id']}/status",
        {
            "status": "archived",
            "expectedUpdatedAt": changed.json()["updatedAt"],
        },
    )
    assert archived.status_code == 200, archived.text
    assert stable(read(client, task)) == stable(before)
    matrix = read(client, task, "results")
    assert [cell["score"] for cell in matrix["items"][0]["cells"]] == [1, 5]
