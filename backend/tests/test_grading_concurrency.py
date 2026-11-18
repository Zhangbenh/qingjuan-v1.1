"""Grading CAS, discard fences and rollback verified through real isolated HTTP."""

from contextlib import contextmanager
from decimal import Decimal
from threading import Event

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.main import create_app

from .grading_support import confirm_grade, discard_draft, prepare_grading, save_draft
from .roster_support import snapshot_rows
from .support import ORIGIN
from .task_support import publication_rows
from .test_foundation_api import assert_contract, assert_error, login
from .test_roster_concurrency import race
from .test_student_concurrency import overlap_while_locked
from .test_student_tasks import command, student_client, submit, versions


@contextmanager
def other_teacher(settings):
    with TestClient(create_app(settings), base_url=ORIGIN, raise_server_exceptions=False) as client:
        login(client)
        yield client


def answer_row(database, answer_id):
    database.require_disposable()
    return snapshot_rows(database, "SELECT * FROM public.answer_records WHERE id=%s", (answer_id,))[
        0
    ]


def after_answer_write(monkeypatch, answer_id, callback):
    """Pause/fail after an actual SQL write, independent of repository naming."""
    original = psycopg.Connection.execute
    calls = []

    def execute(connection, query, params=None, *args, **kwargs):
        result = original(connection, query, params, *args, **kwargs)
        text = query if isinstance(query, str) else query.as_string(connection)
        normalized = " ".join(text.lower().split())
        values = params.values() if isinstance(params, dict) else params or ()
        matches = (
            "update public.answer_records " in normalized or "update answer_records " in normalized
        )
        if (
            not calls
            and matches
            and result.rowcount > 0
            and any(str(value) == str(answer_id) for value in values)
        ):
            calls.append(True)
            callback()
        return result

    monkeypatch.setattr(psycopg.Connection, "execute", execute)
    return calls


@pytest.mark.parametrize("winner", ["draft", "confirm"])
def test_draft_and_confirmation_using_same_version_have_one_winner(
    client, records, database, settings, monkeypatch, winner
):
    task, _paper, attempts = prepare_grading(client, records, database, settings)
    answer_id = attempts[0]["answerIds"][4]
    before = answer_row(database, answer_id)
    unrelated = answer_row(database, attempts[1]["answerIds"][4])
    entered, release = Event(), Event()

    def held():
        entered.set()
        assert release.wait(timeout=5)

    with other_teacher(settings) as other:
        calls = after_answer_write(monkeypatch, answer_id, held)
        drafting = lambda: save_draft(client, task, answer_id, 2, "草稿修改", before["version"])
        confirming = lambda: confirm_grade(other, task, answer_id, 4, "明确确认", before["version"])
        if winner == "draft":
            saved, confirmed = overlap_while_locked(drafting, confirming, entered, release)
            assert saved.status_code == 200, saved.text
            assert_error(confirmed, 409, "VERSION_CONFLICT")
        else:
            confirmed, saved = overlap_while_locked(confirming, drafting, entered, release)
            assert confirmed.status_code == 200, confirmed.text
            assert_error(saved, 409, "VERSION_CONFLICT")
        assert calls == [True]
    actual = answer_row(database, answer_id)
    assert actual["version"] == before["version"] + 1
    assert actual["answer_content"] == before["answer_content"]
    if winner == "draft":
        assert actual["score"] is None and actual["grading_draft"]["score"] == 2
        assert actual["comment"] == "" and actual["graded_at"] is None
    else:
        assert actual["score"] == 4 and actual["grading_draft"] is None
        assert actual["comment"] == "明确确认" and actual["grading_source"] == "teacher"
    assert answer_row(database, attempts[1]["answerIds"][4]) == unrelated


@pytest.mark.parametrize("winner", ["draft", "discard"])
def test_inflight_draft_and_discard_including_empty_fence_never_resurrect_old_draft(
    client, records, database, settings, monkeypatch, winner
):
    task, _paper, attempts = prepare_grading(client, records, database, settings)
    answer_id = attempts[0]["answerIds"][4]
    initial = answer_row(database, answer_id)
    confirmed = confirm_grade(client, task, answer_id, 0, "已确认的零分", initial["version"])
    assert confirmed.status_code == 200, confirmed.text
    original = answer_row(database, answer_id)
    assert original["grading_draft"] is None
    entered, release = Event(), Event()

    def held():
        entered.set()
        assert release.wait(timeout=5)

    with other_teacher(settings) as other:
        after_answer_write(monkeypatch, answer_id, held)
        drafting = lambda: save_draft(
            client, task, answer_id, 3, "迟到的旧草稿", original["version"]
        )
        discarding = lambda: discard_draft(other, task, answer_id, original["version"])
        if winner == "draft":
            saved, discarded = overlap_while_locked(drafting, discarding, entered, release)
            assert saved.status_code == 200, saved.text
            assert_error(discarded, 409, "VERSION_CONFLICT")
            latest = answer_row(database, answer_id)
            assert latest["grading_draft"]["comment"] == "迟到的旧草稿"
            cleared = discard_draft(other, task, answer_id, latest["version"])
            assert cleared.status_code == 200, cleared.text
        else:
            discarded, saved = overlap_while_locked(discarding, drafting, entered, release)
            assert discarded.status_code == 200, discarded.text
            assert_contract(discarded, "GradeSaveResult")
            assert discarded.json()["progress"] == confirmed.json()["progress"]
            assert discarded.json()["answer"]["version"] == original["version"] + 1
            assert_error(saved, 409, "VERSION_CONFLICT")
        cleared_row = answer_row(database, answer_id)
        assert cleared_row["grading_draft"] is None
        assert cleared_row["version"] == original["version"] + (2 if winner == "draft" else 1)
        late = save_draft(client, task, answer_id, 3, "迟到的旧草稿", original["version"])
        assert_error(late, 409, "VERSION_CONFLICT")
        assert answer_row(database, answer_id) == cleared_row
        assert cleared_row["score"] == original["score"]
        assert cleared_row["answer_content"] == original["answer_content"]
        for field in ("comment", "graded_by", "graded_at", "grading_source"):
            assert cleared_row[field] == original[field]


def test_manual_close_and_confirmation_both_succeed_without_parent_lock_deadlock(
    client, records, database, settings
):
    task, _paper, attempts = prepare_grading(client, records, database, settings)
    answer_id = attempts[0]["answerIds"][4]
    before = answer_row(database, answer_id)
    with other_teacher(settings) as other:
        closed, confirmed = race(
            lambda: command(client, f"/teacher/tasks/{task['taskId']}/close"),
            lambda: confirm_grade(other, task, answer_id, 3.25, "关闭仍可阅卷", before["version"]),
        )
    assert closed.status_code == 200, closed.text
    assert confirmed.status_code == 200, confirmed.text
    assert_contract(confirmed, "GradeSaveResult")
    assert (
        snapshot_rows(database, "SELECT status FROM public.tasks WHERE id=%s", (task["taskId"],))[
            0
        ]["status"]
        == "closed"
    )
    actual = answer_row(database, answer_id)
    assert actual["score"] == Decimal("3.25")
    assert actual["version"] == before["version"] + 1
    assert actual["answer_content"] == before["answer_content"]


def test_new_student_submission_and_other_student_confirmation_share_parent_lock_safely(
    client, records, database, settings
):
    task, paper, attempts = prepare_grading(
        client, records, database, settings, draft_student_ids=(records["student_b"],)
    )
    assert attempts[1]["status"] == "draft"
    answer_id = attempts[0]["answerIds"][4]
    before = answer_row(database, answer_id)
    current = {row["paperItemId"]: row["version"] for row in attempts[1]["answers"]}
    with student_client(settings, name="fixture.student.b") as student:
        confirmed, submitted = race(
            lambda: confirm_grade(
                client, task, answer_id, 4, "另一学生新交卷时评分", before["version"]
            ),
            lambda: submit(student, task, versions(paper, current)),
        )
    assert confirmed.status_code == submitted.status_code == 200
    assert_contract(confirmed, "GradeSaveResult")
    assert_contract(submitted, "StudentReceipt")
    actual = answer_row(database, answer_id)
    assert actual["score"] == 4 and actual["grading_source"] == "teacher"
    assert actual["answer_content"] == before["answer_content"]
    statuses = snapshot_rows(
        database, "SELECT status FROM public.task_students WHERE task_id=%s", (task["taskId"],)
    )
    assert len(statuses) == 2 and all(row["status"] == "submitted" for row in statuses)


@pytest.mark.parametrize("operation", ["draft", "discard", "confirm"])
def test_grading_write_failure_after_sql_rolls_back_score_draft_version_and_progress(
    client, records, database, settings, monkeypatch, operation
):
    task, _paper, attempts = prepare_grading(client, records, database, settings)
    answer_id = attempts[0]["answerIds"][4]
    if operation == "discard":
        response = save_draft(client, task, answer_id, 2, "原有草稿", 1)
        assert response.status_code == 200, response.text
    current = answer_row(database, answer_id)
    before = publication_rows(database)

    def fail():
        raise RuntimeError("synthetic grading failure after real SQL update")

    with monkeypatch.context() as patch:
        calls = after_answer_write(patch, answer_id, fail)
        if operation == "draft":
            response = save_draft(client, task, answer_id, 3, "未提交的新草稿", current["version"])
        elif operation == "discard":
            response = discard_draft(client, task, answer_id, current["version"])
        else:
            response = confirm_grade(
                client, task, answer_id, 5, "未提交的正式分数", current["version"]
            )
    assert calls == [True]
    assert_error(response, 500, "INTERNAL_ERROR")
    assert publication_rows(database) == before
