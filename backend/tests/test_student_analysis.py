"""Real cross-task student selection and formal-score analytics contracts."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

from .dashboard_support import historical_task
from .grading_support import answer_detail, confirm_grade, grading_rows, save_draft
from .knowledge_support import POINT_A, POINT_B, POINT_C, kid, seed_legacy_browser_paper
from .paper_support import create_paper, new_item
from .question_support import question_payload
from .student_analysis_support import BASE, RANGE, analysis, published, selection
from .support import ORIGIN
from .task_support import add_students, publish_ok, seed_recipient_answers, teach
from .test_foundation_api import API, assert_contract, assert_error, login
from .test_student_tasks import save, start, student_client, submit, versions


@pytest.fixture(autouse=True)
def teacher_a_reads_as_an_ordinary_teacher(database, records):
    """These cases describe a teaching teacher. Administrators see every class."""
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.users SET is_admin=true WHERE id=%s", (records["teacher_empty"],)
        )
        connection.execute(
            "UPDATE public.users SET is_admin=false WHERE id=%s", (records["teacher_a"],)
        )


def class_selection(client, **params):
    response = client.get(API + BASE, params={"view": "classes", **params})
    assert response.status_code == 200, response.text
    assert_contract(response, "LearningStudentClassPage")
    assert response.headers["cache-control"] == "no-store"
    return response.json()


def student_card(result, student_id):
    return next(
        card
        for group in result["groups"]
        for card in group["students"]
        if card["student"]["studentId"] == str(student_id)
    )


def test_class_view_pages_whole_classes_and_preserves_search_choices(client, records):
    login(client)
    first = class_selection(client, pageSize=1)
    second = class_selection(client, page=2, pageSize=1)
    assert first["total"] == second["total"] == 2
    assert len(first["groups"]) == len(second["groups"]) == 1
    groups = {group["class"]["classId"]: group for group in first["groups"] + second["groups"]}
    assert set(groups) == {str(records["class_a"]), str(records["class_b"])}
    assert {
        card["student"]["studentId"] for card in groups[str(records["class_a"])]["students"]
    } == {str(records["student"]), str(records["student_disabled"])}
    assert first["subject"] is None
    search = class_selection(client, classId=records["class_b"], keyword="FIXTURE-003")
    assert search["classes"] == first["classes"]
    assert search["total"] == 1 and len(search["groups"][0]["students"]) == 1
    assert student_card(search, records["student_b"])["recent"] == {
        "scoreRate": None,
        "gradedCount": 0,
        "status": "no_task",
    }


def test_class_view_orders_by_submissions_before_paging_and_search(client, records, database):
    login(client)
    active_student = add_students(database, records["class_b"], prefix="待阅学生")[0]
    classes = [records["class_a"], records["class_b"]]
    for scores in ({records["student"]: [5], active_student: [None]}, {active_student: [None]}):
        paper = create_paper(client, [new_item(score=5)])["paper"]
        task, _ = publish_ok(client, paper, classes)
        seed_recipient_answers(
            database, task, paper, draft_ids=(records["student_b"],), submitted_scores=scores
        )

    first = class_selection(client, pageSize=1)
    second = class_selection(client, page=2, pageSize=1)
    assert first["total"] == second["total"] == 2
    assert first["groups"][0]["class"]["classId"] == str(records["class_b"])
    assert second["groups"][0]["class"]["classId"] == str(records["class_a"])
    assert [card["student"]["studentId"] for card in first["groups"][0]["students"]] == [
        str(active_student),
        str(records["student_b"]),
    ]

    search = class_selection(client, keyword="FIXTURE", pageSize=1)
    assert search["total"] == 2
    assert search["groups"][0]["class"]["classId"] == str(records["class_b"])
    assert [card["student"]["studentId"] for card in search["groups"][0]["students"]] == [
        str(records["student_b"])
    ]


def test_class_view_colors_use_latest_three_complete_grades_from_selected_subject(
    client, records, database
):
    login(client)
    published(client, records, database, scores=[5])
    published(client, records, database, maxima=(100,), scores=[90])
    published(client, records, database, maxima=(20,), scores=[10])
    published(client, records, database, scores=[0])
    published(client, records, database, maxima=(5, 5), scores=[5, None])

    paper = create_paper(client, [new_item(subject="数学", score=5)], subject="数学")["paper"]
    task, _ = publish_ok(client, paper, [records["class_b"]])
    seed_recipient_answers(database, task, paper, submitted_scores={records["student_b"]: [0]})

    default = class_selection(client)
    assert default["subject"] == "数学"
    assert set(default["subjects"]) == {"科学", "数学"}
    assert student_card(default, records["student_b"])["recent"] == {
        "scoreRate": 0,
        "gradedCount": 1,
        "status": "graded",
    }
    science = class_selection(client, subject="科学")
    assert student_card(science, records["student"])["recent"] == {
        "scoreRate": 46.67,
        "gradedCount": 3,
        "status": "graded",
    }


def test_class_view_keeps_history_and_excludes_old_and_other_teachers_grades(
    client, records, database, settings
):
    login(client)
    old_paper = create_paper(client, [new_item(score=5)])["paper"]
    old_task = historical_task(
        database, records, old_paper, published_at=datetime.now(UTC) - timedelta(days=95)
    )
    seed_recipient_answers(
        database, old_task, old_paper, submitted_scores={records["student"]: [5]}
    )
    published(client, records, database, maxima=(5, 5), scores=[0, None])
    with database.connect() as conn:
        conn.execute(
            "UPDATE public.class_members SET left_at=clock_timestamp() WHERE class_id=%s AND left_at IS NULL",
            (records["class_a"],),
        )
        conn.execute(
            "UPDATE public.classes SET status='archived' WHERE id=%s", (records["class_a"],)
        )

    with TestClient(create_app(settings), base_url=ORIGIN) as teacher_b:
        login(teacher_b, "fixture.teacher.b")
        paper = create_paper(teacher_b, [new_item(score=5)])["paper"]
        task, _ = publish_ok(teacher_b, paper, [records["class_b"]])
        seed_recipient_answers(database, task, paper, submitted_scores={records["student_b"]: [5]})
        assert (
            student_card(class_selection(teacher_b), records["student_b"])["recent"]["scoreRate"]
            == 100
        )

    history = class_selection(client, classId=records["class_a"])
    assert history["total"] == 1
    group = history["groups"][0]
    assert group["class"]["classId"] == str(records["class_a"])
    assert group["class"]["historical"] and not group["class"]["current"]
    card = student_card(history, records["student"])
    assert card["student"]["identitySource"] == "history"
    assert card["recent"] == {"scoreRate": None, "gradedCount": 0, "status": "pending"}
    assert student_card(class_selection(client), records["student_b"])["recent"]["status"] == (
        "no_task"
    )

    paper = create_paper(client, [new_item(score=5)])["paper"]
    publish_ok(client, paper, [records["class_b"]])
    assert student_card(class_selection(client), records["student_b"])["recent"] == {
        "scoreRate": None,
        "gradedCount": 0,
        "status": "unsubmitted",
    }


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


def test_detail_recent_only_uses_six_complete_grades_independent_of_task_page(
    client, records, database
):
    login(client)
    student = records["student"]
    completed = [
        published(client, records, database, maxima=(maximum,), scores=[score])[0]
        for maximum, score in [(5, 5), (5, 4), (5, 3), (5, 2), (3, 2), (3, 2), (5, 0)]
    ]
    pending, _ = published(client, records, database, maxima=(5, 5), scores=[2, None])
    unsubmitted, _ = published(client, records, database)

    first = analysis(client, student, pageSize=1, includeRecent="true")
    second = analysis(client, student, page=2, pageSize=1, includeRecent="true")
    assert first["items"][0]["taskId"] == unsubmitted["taskId"]
    assert second["items"][0]["taskId"] == pending["taskId"]
    assert first["recent"] == second["recent"]
    assert first["recent"]["averageRate"] == 44.44
    scores = first["recent"]["items"]
    assert [item["taskId"] for item in scores] == [
        task["taskId"] for task in reversed(completed[-6:])
    ]
    assert scores[0] == {
        "taskId": completed[-1]["taskId"],
        "title": completed[-1]["title"],
        "publishedAt": completed[-1]["publishedAt"],
        "totalScore": 0,
        "fullScore": 5,
        "scoreRate": 0,
    }
    empty = analysis(client, student, subject="数学", includeRecent="true")
    assert empty["recent"] == {"averageRate": None, "items": []}
    assert "recent" not in analysis(client, student)


def item_for_points(*points, kind="essay", order=1, full_score=5):
    content = question_payload(kind)["content"]
    content["knowledgePointIds"] = [str(point) for point in points]
    return new_item(kind, order=order, score=full_score, content=content)


def point_answers(client, student, point, **params):
    url = API + BASE + f"/{student}/knowledge/{point}/answers"
    response = client.get(url, params=params)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert_contract(response, "StudentKnowledgeAnswersPage")
    return response.json()


def test_recent_loss_points_aggregate_frozen_points_in_scope_independent_of_task_page(
    client, records, database, settings
):
    login(client)
    student = records["student"]
    fourth, _ = published(client, records, database, items=[item_for_points(POINT_C)], scores=[0])
    published(client, records, database, items=[item_for_points(POINT_C)], scores=[5])
    partial, _ = published(
        client,
        records,
        database,
        items=[
            item_for_points(POINT_A),
            item_for_points(POINT_C, order=2),
            item_for_points(POINT_A, POINT_B, order=3),
        ],
        scores=[2, None, 0],
    )
    pending, _ = published(
        client, records, database, items=[item_for_points(POINT_C)], scores=[None]
    )
    pending_attempt = next(
        row for row in grading_rows(database, pending) if row["studentId"] == str(student)
    )
    draft = save_draft(client, pending, pending_attempt["answerIds"][0], score=0)
    assert draft.status_code == 200, draft.text
    unstarted, _ = published(client, records, database)

    paper = create_paper(
        client,
        [
            item_for_points(POINT_A, POINT_B, kind="single"),
            item_for_points(POINT_B, kind="single", order=2),
        ],
    )["paper"]
    recent = historical_task(database, records, paper, title="发布较早但最后交卷")
    with student_client(settings) as student_session:
        start(student_session, recent)
        item = paper["items"][0]
        saved = save(student_session, recent, item, "B")
        assert saved.status_code == 201, saved.text
        receipt = submit(student_session, recent, versions(paper, {item["paperItemId"]: 1}))
        assert receipt.status_code == 200, receipt.text

    old_paper = create_paper(client, [item_for_points(POINT_C)])["paper"]
    out_of_range = historical_task(
        database, records, old_paper, published_at=datetime(1999, 12, 1, tzinfo=UTC)
    )
    seed_recipient_answers(database, out_of_range, old_paper, submitted_scores={student: [0]})
    teach(database, records["teacher_a"], records["class_a"], subject="数学")
    math_paper = create_paper(client, [new_item(subject="数学", score=5)], subject="数学")["paper"]
    math_task, _ = publish_ok(client, math_paper, [records["class_a"]])
    seed_recipient_answers(database, math_task, math_paper, submitted_scores={student: [0]})
    teach(database, records["teacher_b"], records["class_a"])
    with TestClient(create_app(settings), base_url=ORIGIN) as other_teacher:
        login(other_teacher, "fixture.teacher.b")
        other_paper = create_paper(other_teacher, [item_for_points(POINT_C)])["paper"]
        other_task, _ = publish_ok(other_teacher, other_paper, [records["class_a"]])
        seed_recipient_answers(database, other_task, other_paper, submitted_scores={student: [0]})
        other_answers = point_answers(other_teacher, student, POINT_C, mode="all", subject="科学")
        assert [item["taskId"] for item in other_answers["items"]] == [other_task["taskId"]]

    first = analysis(client, student, pageSize=1, includeRecentLossPoints="true")
    last = analysis(client, student, page=6, pageSize=1, includeRecentLossPoints="true")
    assert first["items"][0]["taskId"] == unstarted["taskId"]
    assert last["items"][0]["taskId"] == recent["taskId"]
    assert first["recentLossPoints"] == last["recentLossPoints"]
    assert "recent" not in first
    assert first["recentLossPoints"] == [
        {"nodeId": str(POINT_B), "lossCount": 3, "lostScore": 15},
        {"nodeId": str(POINT_A), "lossCount": 3, "lostScore": 13},
    ]
    assert {row["nodeId"] for row in first["recentLossPoints"]} <= {
        node["nodeId"] for node in first["knowledge"] if node["nodeType"] == "point"
    }
    params = RANGE | {"mode": "recent-losses"}
    for point in first["recentLossPoints"]:
        answers = point_answers(client, student, point["nodeId"], **params)
        assert answers["total"] == point["lossCount"]
        assert (
            sum(item["fullScore"] - item["score"] for item in answers["items"])
            == (point["lostScore"])
        )
        assert answers["items"][0]["taskId"] == recent["taskId"]
        part = point_answers(client, student, point["nodeId"], **params, page=2, pageSize=1)
        assert part["items"] == answers["items"][1:2]
        assert part["total"] == answers["total"]
        assert part["revision"] == answers["revision"]
        if point["nodeId"] == str(POINT_B):
            assert any(not row["hasAnswer"] for row in answers["items"])
    assert point_answers(client, student, POINT_C, **params)["total"] == 0
    scoped_answers = point_answers(client, student, POINT_C, **RANGE, mode="all")
    all_answers = point_answers(client, student, POINT_C, mode="all", subject="科学")
    assert all_answers["total"] == scoped_answers["total"] + 1
    assert scoped_answers["total"] == 4
    assert all(item["hasAnswer"] for item in all_answers["items"])
    task_ids = {item["taskId"] for item in all_answers["items"]}
    assert {pending["taskId"], fourth["taskId"], out_of_range["taskId"]} <= task_ids
    assert not {math_task["taskId"], other_task["taskId"]} & task_ids
    assert any(item["score"] is None for item in all_answers["items"])
    disabled = analysis(client, student, includeRecent="true", includeRecentLossPoints="false")
    assert "recentLossPoints" not in disabled and "recent" in disabled
    assert (
        analysis(client, student, subject="语文", includeRecentLossPoints="true")[
            "recentLossPoints"
        ]
        == []
    )

    legacy = seed_legacy_browser_paper(database, records)
    legacy_paper = client.get(API + f"/teacher/papers/{legacy['paperId']}").json()
    legacy_task = historical_task(database, records, legacy_paper)
    seed_recipient_answers(database, legacy_task, legacy_paper, submitted_scores={student: [0]})
    with_legacy = analysis(client, student, includeRecentLossPoints="true")
    assert with_legacy["knowledgeCoverage"]["unclassifiedAnswers"] == 1
    assert with_legacy["recentLossPoints"] == first["recentLossPoints"]

    before = point_answers(client, student, POINT_A, **params)
    target = next(item for item in before["items"] if item["taskId"] == partial["taskId"])
    detail = answer_detail(client, partial, target["answerId"])
    changed = confirm_grade(client, partial, target["answerId"], 5, version=detail["version"])
    assert changed.status_code == 200, changed.text
    after = point_answers(client, student, POINT_A, **params)
    assert after["total"] == before["total"] - 1
    assert after["revision"] != before["revision"]


def test_knowledge_answer_permissions_and_filters(client, records, settings):
    def url(student):
        return API + BASE + f"/{student}/knowledge/{POINT_A}/answers"

    student = records["student"]
    params = {"subject": "科学", "mode": "all"}
    assert client.get(url(student), params=params).status_code == 401
    with student_client(settings) as student_session:
        assert student_session.get(url(student), params=params).status_code == 403

    login(client)
    assert client.get(url(uuid4()), params=params).status_code == 404
    for invalid in (
        params | {"mode": "recent-losses"},
        params | {"from": RANGE["from"]},
        params | {"to": RANGE["to"]},
        params | {"from": RANGE["to"], "to": RANGE["from"]},
        params | {"mode": "other"},
        params | {"pageSize": 101},
        params | {"answerId": str(uuid4())},
    ):
        assert client.get(url(student), params=invalid).status_code == 422
    empty = point_answers(client, student, POINT_A, **params)
    assert {key: value for key, value in empty.items() if key != "revision"} == {
        "items": [],
        "total": 0,
        "page": 1,
        "pageSize": 20,
    }


def test_recent_loss_points_keep_only_ten_ranked_distinct_points(client, records, database):
    login(client)
    points = sorted(kid(f"recent-loss-{index}") for index in range(12))
    biggest_loss, most_frequent = points[-2:]
    with database.connect() as conn:
        for index, point in enumerate(points):
            conn.execute(
                """INSERT INTO public.knowledge_nodes(id,node_type,parent_id,name,content_scope,
                description,boundary,source_refs,created_by,updated_by)
                VALUES(%s,'point',%s,%s,'textbook','验证内容','','[]',%s,%s)""",
                (
                    point,
                    kid("sciencelesson"),
                    f"验证考点{index}",
                    records["teacher_a"],
                    records["teacher_a"],
                ),
            )
    published(
        client,
        records,
        database,
        items=[
            item_for_points(*points[:-2], most_frequent),
            item_for_points(most_frequent, order=2),
            item_for_points(biggest_loss, order=3, full_score=10),
        ],
        scores=[0, 4, 0],
    )
    result = analysis(client, records["student"], includeRecentLossPoints="true")
    assert result["recentLossPoints"] == [
        {"nodeId": str(most_frequent), "lossCount": 2, "lostScore": 6},
        {"nodeId": str(biggest_loss), "lossCount": 1, "lostScore": 10},
        *[{"nodeId": str(point), "lossCount": 1, "lostScore": 5} for point in points[:8]],
    ]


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
        {"includeRecentLossPoints": "maybe"},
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
