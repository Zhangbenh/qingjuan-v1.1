"""Real cross-task student selection and formal-score analytics contracts."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

from .student_analysis_support import BASE, RANGE, analysis, published, selection
from .support import ORIGIN
from .task_support import add_students
from .test_foundation_api import API, assert_error, login
from .test_student_tasks import student_client


def test_selection_current_students_minimal_fields_and_empty_performance(client, records):
    login(client)
    result = selection(client)
    assert result["total"] == 3
    assert len(result["classes"]) == 2 and result["subjects"] == []
    assert {row["studentId"] for row in result["items"]} == {
        str(records[name]) for name in ("student", "student_b", "student_disabled")
    }
    assert all(row["identitySource"] == "current" for row in result["items"])
    assert all(row["historicalClass"] is None for row in result["items"])
    empty = analysis(client, records["student"])
    assert empty["stats"] == {
        "assigned": 0,
        "submitted": 0,
        "pending": 0,
        "graded": 0,
        "averageRate": None,
    }
    assert empty["items"] == empty["knowledge"] == []
    assert empty["knowledgeCoverage"] == {
        "gradedAnswers": 0,
        "classifiedAnswers": 0,
        "unclassifiedAnswers": 0,
        "unclassifiedTasks": 0,
    }


def test_security_and_unrelated_student_do_not_expand_current_roster_permissions(
    client, records, settings
):
    for path in [BASE, BASE + f"/{records['student']}"]:
        assert_error(
            client.get(API + path, params=RANGE if path != BASE else {}), 401, "SESSION_REQUIRED"
        )
    login(client)
    assert_error(client.get(API + BASE + f"/{uuid4()}", params=RANGE), 404, "RESOURCE_NOT_FOUND")
    with TestClient(create_app(settings), base_url=ORIGIN) as teacher_b:
        login(teacher_b, "fixture.teacher.b")
        assert_error(
            teacher_b.get(API + BASE + f"/{records['student']}", params=RANGE),
            404,
            "RESOURCE_NOT_FOUND",
        )
    with student_client(settings) as student:
        assert_error(student.get(API + BASE), 403, "FORBIDDEN")
        assert_error(
            student.get(API + BASE + f"/{records['student']}", params=RANGE), 403, "FORBIDDEN"
        )


def test_equal_task_weight_zero_and_page_scope(client, records, database):
    login(client)
    published(client, records, database, maxima=(100,), scores=[90])
    published(client, records, database, maxima=(20,), scores=[10])
    result = analysis(client, records["student"])
    assert result["stats"]["averageRate"] == 70
    assert sorted(item["scoreRate"] for item in result["items"]) == [50, 90]
    first = analysis(client, records["student"], page=1, pageSize=1)
    second = analysis(client, records["student"], page=2, pageSize=1)
    assert first["stats"] == second["stats"] == result["stats"]
    assert first["knowledge"] == second["knowledge"] == result["knowledge"]
    assert first["items"][0]["taskId"] != second["items"][0]["taskId"]
    published(client, records, database, maxima=(5,), scores=[0])
    result = analysis(client, records["student"])
    assert result["stats"] == {
        "assigned": 3,
        "submitted": 3,
        "pending": 0,
        "graded": 3,
        "averageRate": 46.67,
    }
    assert result["knowledgeCoverage"]["classifiedAnswers"] == 3


def test_class_keyword_and_literal_search_keep_choices_independent(client, records):
    login(client)
    result = selection(client, classId=records["class_b"], keyword="FIXTURE-003", pageSize=1)
    assert result["total"] == 1 and result["items"][0]["studentId"] == str(records["student_b"])
    assert len(result["classes"]) == 2
    assert selection(client, keyword="%_")["total"] == 0
    first = selection(client, pageSize=1)
    second = selection(client, page=2, pageSize=1)
    assert first["total"] == second["total"] == 3
    assert first["items"][0]["studentId"] != second["items"][0]["studentId"]


def test_selection_second_default_page_is_bounded_and_has_stable_global_total(
    client, records, database
):
    add_students(database, records["class_a"], count=22)
    login(client)
    first = selection(client)
    second = selection(client, page=2)
    assert first["total"] == second["total"] == 25
    assert len(first["items"]) == 20 and len(second["items"]) == 5
    assert not {row["studentId"] for row in first["items"]}.intersection(
        row["studentId"] for row in second["items"]
    )


@pytest.mark.parametrize(
    "params",
    [
        {"page": "0"},
        {"page": "1.5"},
        {"pageSize": "101"},
        {"pageSize": "true"},
        {"classId": "invalid"},
        {"extra": "x"},
        [("page", "1"), ("page", "2")],
    ],
)
def test_selection_query_boundaries(client, params):
    login(client)
    assert_error(client.get(API + BASE, params=params), 422, "VALIDATION_ERROR")


@pytest.mark.parametrize(
    "params",
    [
        {"subject": ""},
        {"subject": " "},
        {"from": "2026-01-01"},
        {"from": "2026-02-30T00:00:00Z"},
        {"from": RANGE["to"]},
        {"to": RANGE["from"]},
        {"from": "2026-01-01T08:00:00+08:00"},
        {"pageSize": "0"},
        {"page": "-1"},
        {"page": "1e0"},
        {"extra": "x"},
    ],
)
def test_detail_query_boundaries(client, records, params):
    login(client)
    assert_error(
        client.get(API + BASE + f"/{records['student']}", params=RANGE | params),
        422,
        "VALIDATION_ERROR",
    )
