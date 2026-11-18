"""A05 counts all owner history; bounded queues never define the global totals."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

from .dashboard_support import historical_task, read_dashboard, stable_dashboard
from .grading_support import answer_detail, confirm_grade, discard_draft, save_draft
from .paper_support import create_paper, new_item
from .roster_support import snapshot_rows
from .support import ORIGIN
from .task_support import add_students, publication_rows, publish_ok, seed_recipient_answers
from .test_foundation_api import API, assert_error, login
from .test_student_tasks import prepare, start, student_client, submit, versions


def test_empty_teacher_and_security_scope(client, records, settings):
    path = API + "/teacher/dashboard"
    assert_error(client.get(path), 401, "SESSION_REQUIRED")
    login(client)
    empty = read_dashboard(client)
    assert stable_dashboard(empty) == {
        "openTasks": 0,
        "pendingSubmissions": 0,
        "submittedSubmissions": 0,
        "gradedSubmissions": 0,
        "recentTasks": [],
        "pendingTasks": [],
    }
    paper = create_paper(client, [new_item()])["paper"]
    publish_ok(client, paper, [records["class_a"]])
    assert read_dashboard(client)["openTasks"] == 1
    with TestClient(create_app(settings), base_url=ORIGIN) as other:
        login(other, "fixture.teacher.b")
        assert stable_dashboard(read_dashboard(other)) == stable_dashboard(empty)
    with student_client(settings) as student:
        assert_error(student.get(path), 403, "FORBIDDEN")


@pytest.mark.parametrize("field", ["recentLimit", "pendingLimit"])
@pytest.mark.parametrize("value", ["0", "21", "-1", "1.1", "2e0", "true", "", "+1", " 1"])
def test_limits_reject_non_integer_and_out_of_range(client, field, value):
    login(client)
    assert_error(
        client.get(API + "/teacher/dashboard", params={field: value}), 422, "VALIDATION_ERROR"
    )


def test_query_and_request_boundaries(client):
    login(client)
    for value in (1, 20):
        read_dashboard(client, recentLimit=value, pendingLimit=value)
    for params in (
        [("recentLimit", "1"), ("recentLimit", "2")],
        [("pendingLimit", "1"), ("pendingLimit", "2")],
        {"unexpected": 1},
    ):
        assert_error(client.get(API + "/teacher/dashboard", params=params), 422, "VALIDATION_ERROR")
    assert_error(
        client.request("GET", API + "/teacher/dashboard", content=b"{}"),
        422,
        "VALIDATION_ERROR",
    )


def test_formal_zero_partial_draft_and_regrade_counts(client, records, database):
    extra = add_students(database, records["class_a"], count=3)
    login(client)
    paper = create_paper(
        client, [new_item("blank", order=1, score=5), new_item("essay", order=2, score=5)]
    )["paper"]
    task, _ = publish_ok(client, paper, [records["class_a"], records["class_b"]])
    seed_recipient_answers(
        database,
        task,
        paper,
        draft_ids=[records["student_b"]],
        submitted_scores={records["student"]: [0, None], extra[0]: [0, 0], extra[1]: [5, 5]},
    )
    first = read_dashboard(client)
    assert [
        first[key]
        for key in ("openTasks", "pendingSubmissions", "submittedSubmissions", "gradedSubmissions")
    ] == [1, 1, 3, 2]
    assert first["pendingTasks"][0]["progress"]["expected"] == 5
    row = snapshot_rows(
        database,
        "SELECT a.id FROM public.answer_records a JOIN public.task_students s ON s.id=a.task_student_id "
        "WHERE s.task_id=%s AND s.student_id=%s AND a.score IS NULL",
        (task["taskId"], records["student"]),
    )[0]
    answer_id = str(row["id"])
    detail = answer_detail(client, task, answer_id)
    saved = save_draft(client, task, answer_id, 0, "未确认草稿", version=detail["version"])
    assert saved.status_code == 200, saved.text
    assert stable_dashboard(read_dashboard(client)) == stable_dashboard(first)
    discarded = discard_draft(client, task, answer_id, version=saved.json()["answer"]["version"])
    assert discarded.status_code == 200, discarded.text
    assert stable_dashboard(read_dashboard(client)) == stable_dashboard(first)
    confirmed = confirm_grade(
        client, task, answer_id, 0, version=discarded.json()["answer"]["version"]
    )
    assert confirmed.status_code == 200, confirmed.text
    fully_graded = read_dashboard(client)
    assert fully_graded["pendingSubmissions"] == 0 and fully_graded["gradedSubmissions"] == 3
    assert fully_graded["pendingTasks"] == []
    draft = save_draft(client, task, answer_id, 5, version=confirmed.json()["answer"]["version"])
    assert draft.status_code == 200, draft.text
    assert stable_dashboard(read_dashboard(client)) == stable_dashboard(fully_graded)


def test_automatic_zero_score_is_graded_and_repeated_student_counts_per_task(
    client, records, settings
):
    for _ in range(2):
        task, paper = prepare(client, records, kinds=["single", "multiple", "judge"])
        with student_client(settings) as student:
            start(student, task)
            response = submit(student, task, versions(paper))
            assert response.status_code == 200, response.text
    result = read_dashboard(client)
    assert result["submittedSubmissions"] == result["gradedSubmissions"] == 2
    assert result["pendingSubmissions"] == 0 and result["pendingTasks"] == []


def test_oldest_pending_queue_is_independent_stable_and_replaces_completed_task(
    client, records, database
):
    login(client)
    paper = create_paper(client, [new_item("essay", score=5)])["paper"]
    now = datetime.now(UTC)
    tasks = []
    for index in range(8):
        task = historical_task(
            database, records, paper, published_at=now - timedelta(days=8 - index // 2)
        )
        seed_recipient_answers(database, task, paper, submitted_scores={records["student"]: [None]})
        tasks.append(task)
    with database.connect() as conn:
        conn.execute(
            "UPDATE public.tasks SET status='closed',closed_at=clock_timestamp() WHERE id=%s",
            (tasks[0]["taskId"],),
        )
    sorted_rows = snapshot_rows(database, "SELECT id FROM public.tasks ORDER BY published_at,id")
    pending_order = [str(row["id"]) for row in sorted_rows]
    recent_order = [
        str(row["id"])
        for row in snapshot_rows(
            database, "SELECT id FROM public.tasks ORDER BY published_at DESC,id"
        )
    ]
    result = read_dashboard(client)
    assert result["openTasks"] == 7
    assert result["pendingSubmissions"] == result["submittedSubmissions"] == 8
    assert [row["taskId"] for row in result["pendingTasks"]] == pending_order[:5]
    assert [row["taskId"] for row in result["recentTasks"]] == recent_order[:5]
    assert set(pending_order[:5]) & set(recent_order[:5])
    bounded = read_dashboard(client, recentLimit=1, pendingLimit=2)
    assert len(bounded["recentTasks"]) == 1 and len(bounded["pendingTasks"]) == 2
    assert bounded["pendingSubmissions"] == 8
    answer = snapshot_rows(
        database,
        "SELECT a.id,a.version FROM public.answer_records a JOIN public.task_students s "
        "ON s.id=a.task_student_id WHERE s.task_id=%s",
        (pending_order[0],),
    )[0]
    graded = confirm_grade(
        client, pending_order[0], str(answer["id"]), 0, version=answer["version"]
    )
    assert graded.status_code == 200, graded.text
    refreshed = read_dashboard(client)
    assert refreshed["pendingSubmissions"] == 7 and refreshed["gradedSubmissions"] == 1
    assert [row["taskId"] for row in refreshed["pendingTasks"]] == pending_order[1:6]


def test_availability_uses_one_server_time_and_reads_never_finalize(client, records, database):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    now = datetime.now(UTC)
    active = historical_task(database, records, paper)
    scheduled = historical_task(database, records, paper, opens_at=now + timedelta(days=1))
    expired = historical_task(database, records, paper, closes_at=now - timedelta(days=1))
    closed = historical_task(database, records, paper, closes_at=now - timedelta(days=1))
    with database.connect() as conn:
        conn.execute(
            "UPDATE public.tasks SET status='closed',closed_at=clock_timestamp() WHERE id=%s",
            (closed["taskId"],),
        )
        conn.execute(
            """UPDATE public.task_students SET status='draft',started_at=%s,
            effective_deadline_at=%s WHERE task_id=%s""",
            (now - timedelta(days=2), now - timedelta(days=1), expired["taskId"]),
        )
    before = publication_rows(database)
    result = read_dashboard(client)
    states = {row["taskId"]: row["availability"] for row in result["recentTasks"]}
    assert states == {
        active["taskId"]: "active",
        scheduled["taskId"]: "scheduled",
        expired["taskId"]: "expired",
        closed["taskId"]: "closed",
    }
    assert result["openTasks"] == 3 and result["submittedSubmissions"] == 0
    assert publication_rows(database) == before
    as_of = datetime.fromisoformat(result["asOf"])
    assert now <= as_of <= datetime.now(UTC)


def test_history_permissions_survive_membership_and_name_changes(client, records, database):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    task, _ = publish_ok(client, paper, [records["class_a"]])
    seed_recipient_answers(database, task, paper, submitted_scores={records["student"]: [None]})
    before = read_dashboard(client)
    with database.connect() as conn:
        conn.execute("UPDATE public.users SET name='新姓名' WHERE id=%s", (records["student"],))
        conn.execute(
            "UPDATE public.class_members SET left_at=clock_timestamp() WHERE user_id=ANY(%s)",
            ([records["student"], records["teacher_a"]],),
        )
        conn.execute(
            "UPDATE public.classes SET status='archived' WHERE id=%s", (records["class_a"],)
        )
    assert stable_dashboard(read_dashboard(client)) == stable_dashboard(before)
