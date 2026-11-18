"""HTTP/worker races use real transactions in a disposable verification database."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event

import pytest

from app.modules.student_tasks import service as student_service
from app.modules.student_tasks.worker import AutoSubmitWorker
from app.modules.tasks import repository as task_repository
from app.modules.tasks import service as task_service

from .roster_support import snapshot_rows
from .task_support import publication_rows
from .test_foundation_api import API, assert_contract, assert_error
from .test_roster_concurrency import race
from .test_student_tasks import (
    command,
    path,
    prepare,
    save,
    start,
    student_client,
    submit,
    versions,
)


def task_rows(database, task):
    return {
        "attempts": snapshot_rows(
            database,
            "SELECT * FROM public.task_students WHERE task_id=%s ORDER BY id",
            (task["taskId"],),
        ),
        "answers": snapshot_rows(
            database,
            "SELECT a.* FROM public.answer_records a JOIN public.task_students s "
            "ON s.id=a.task_student_id WHERE s.task_id=%s ORDER BY a.id",
            (task["taskId"],),
        ),
    }


def overlap_while_locked(first, second, entered, release):
    """The first callback is paused inside its real, uncommitted transaction."""
    second_started = Event()

    def concurrent_second():
        second_started.set()
        return second()

    with ThreadPoolExecutor(max_workers=2) as executor:
        first_future = executor.submit(first)
        try:
            assert entered.wait(timeout=5), "first request never reached the locked write"
            second_future = executor.submit(concurrent_second)
            assert second_started.wait(timeout=5)
            assert not first_future.done()
            assert not second_future.done()
        finally:
            release.set()
        return first_future.result(timeout=15), second_future.result(timeout=15)


def test_two_student_sessions_first_save_creates_one_answer_and_rejects_other_version_zero(
    client, records, settings, database
):
    task, paper = prepare(client, records, kinds=["essay"])
    with student_client(settings) as first, student_client(settings) as second:
        beginning = start(first, task)
        assert start(second, task)["startedAt"] == beginning["startedAt"]
        left, right = race(
            lambda: save(first, task, paper["items"][0], "第一个标签页的答案", 0),
            lambda: save(second, task, paper["items"][0], "第二个标签页的答案", 0),
        )
    assert sorted([left.status_code, right.status_code]) == [201, 409]
    accepted, rejected = (left, right) if left.status_code == 201 else (right, left)
    assert_contract(accepted, "SavedStudentAnswer")
    assert_error(rejected, 409, "VERSION_CONFLICT")
    assert rejected.json()["error"]["currentVersion"] == 1
    stored = task_rows(database, task)
    assert len(stored["answers"]) == 1
    assert stored["answers"][0]["answer_content"] == accepted.json()["answerContent"]
    assert stored["answers"][0]["version"] == 1
    assert stored["attempts"][0]["status"] == "draft"


@pytest.mark.parametrize("winner", ["save", "submit"])
def test_save_and_stale_version_submission_preserve_winner_and_other_task(
    client, records, settings, database, monkeypatch, winner
):
    task, paper = prepare(client, records, kinds=["essay"])
    control, control_paper = prepare(client, records, kinds=["essay"])
    item = paper["items"][0]
    with student_client(settings) as saver, student_client(settings) as submitter:
        start(saver, control)
        assert (
            save(saver, control, control_paper["items"][0], "另一任务的独立答案").status_code == 201
        )
        control_before = task_rows(database, control)
        start(saver, task)
        start(submitter, task)
        original = save(saver, task, item, "提交前已经保存的答案")
        assert original.status_code == 201
        stale_versions = versions(paper, {item["paperItemId"]: 1})
        entered, release = Event(), Event()
        operation = (
            student_service.repository.update_answer
            if winner == "save"
            else student_service.finalize_attempt
        )

        def hold_after_write(*args, **kwargs):
            result = operation(*args, **kwargs)
            entered.set()
            assert release.wait(timeout=5), "competing request was not released"
            return result

        monkeypatch.setattr(
            student_service.repository if winner == "save" else student_service,
            "update_answer" if winner == "save" else "finalize_attempt",
            hold_after_write,
        )
        saving = lambda: save(saver, task, item, "并发保存的新答案", 1)
        submitting = lambda: submit(submitter, task, stale_versions)
        if winner == "save":
            saved, submitted = overlap_while_locked(saving, submitting, entered, release)
            assert saved.status_code == 200, saved.text
            assert saved.json()["version"] == 2
            assert_error(submitted, 409, "VERSION_CONFLICT")
            assert submitted.json()["error"]["currentVersion"] == 2
            current = task_rows(database, task)
            assert current["attempts"][0]["status"] == "draft"
            assert current["answers"][0]["answer_content"] == "并发保存的新答案"
            completed = submit(submitter, task, versions(paper, {item["paperItemId"]: 2}))
            assert completed.status_code == 200, completed.text
        else:
            submitted, saved = overlap_while_locked(submitting, saving, entered, release)
            assert submitted.status_code == 200, submitted.text
            assert_contract(submitted, "StudentReceipt")
            assert_error(saved, 409, "STATE_CONFLICT")
        final = task_rows(database, task)
        assert final["attempts"][0]["status"] == "submitted"
        assert final["attempts"][0]["submission_source"] == "student"
        assert len(final["answers"]) == 1
        answer = final["answers"][0]
        assert str(answer["id"]) == original.json()["answerId"]
        assert answer["answer_content"] == (
            "并发保存的新答案" if winner == "save" else "提交前已经保存的答案"
        )
        assert answer["version"] == (2 if winner == "save" else 1)
        assert task_rows(database, control) == control_before


def test_teacher_close_racing_worker_finalizes_once_and_never_starts_absent_student(
    client, records, settings, database, monkeypatch
):
    task, paper = prepare(client, records, timing={"timeLimitMinutes": 1}, both=True)
    now = [datetime.now(UTC) + timedelta(seconds=2)]
    with student_client(settings, clock=lambda: now[0]) as student:
        begun = start(student, task)
        assert save(student, task, paper["items"][0], "A").status_code == 201
        now[0] += timedelta(minutes=2)
        monkeypatch.setattr(task_service, "utcnow", lambda: now[0])
        worker = AutoSubmitWorker(student.app.state.db, clock=lambda: now[0])
        closed, completed = race(
            lambda: command(client, f"/teacher/tasks/{task['taskId']}/close"), worker.run_batch
        )
        assert closed.status_code == 200, closed.text
        assert completed in {0, 1}
        received = student.get(API + path(task, "/receipt"))
        assert received.status_code == 200, received.text
        assert_contract(received, "StudentReceipt")
        assert received.json()["submissionSource"] == "timeout"
        assert received.json()["submittedAt"] == student_service.timestamp(now[0])
        before_retry = task_rows(database, task)
        assert worker.run_batch() == 0
        replay = command(client, f"/teacher/tasks/{task['taskId']}/close")
        assert replay.status_code == 200 and replay.json() == closed.json()
        assert student.get(API + path(task, "/receipt")).json() == received.json()
        assert task_rows(database, task) == before_retry
    attempts = {row["student_id"]: row for row in before_retry["attempts"]}
    submitted = attempts[records["student"]]
    absent = attempts[records["student_b"]]
    assert submitted["status"] == "submitted"
    assert (
        student_service.timestamp(submitted["effective_deadline_at"])
        == begun["effectiveDeadlineAt"]
    )
    assert absent["status"] == "not_started"
    assert absent["started_at"] is absent["submitted_at"] is absent["submission_source"] is None
    rows = snapshot_rows(
        database,
        "SELECT a.*,i.sort_order FROM public.answer_records a JOIN public.paper_items i "
        "ON i.id=a.paper_item_id WHERE a.task_student_id=%s ORDER BY i.sort_order",
        (submitted["id"],),
    )
    assert len(rows) == 5
    assert [row["version"] for row in rows] == [2, 2, 2, 1, 1]
    assert [row["score"] for row in rows] == [1, 0, 0, None, None]
    assert all(row["task_student_id"] == submitted["id"] for row in before_retry["answers"])


def test_close_failure_after_due_finalization_rolls_back_submission_and_retries_cleanly(
    client, records, settings, database, monkeypatch
):
    task, paper = prepare(client, records, timing={"timeLimitMinutes": 1}, both=True)
    now = [datetime.now(UTC) + timedelta(seconds=2)]
    with student_client(settings, clock=lambda: now[0]) as student:
        begun = start(student, task)
        assert save(student, task, paper["items"][4], "关闭失败时应保留的草稿").status_code == 201
        now[0] += timedelta(minutes=2)
        monkeypatch.setattr(task_service, "utcnow", lambda: now[0])
        before = publication_rows(database)
        original_close = task_repository.close_task
        observed = []

        def fail_after_close_sql(conn, task_id, closing):
            observed.append(
                conn.execute(
                    "SELECT s.status,s.submission_source,count(a.id) AS answers "
                    "FROM public.task_students s LEFT JOIN public.answer_records a "
                    "ON a.task_student_id=s.id WHERE s.id=%s GROUP BY s.id",
                    (begun["taskStudentId"],),
                ).fetchone()
            )
            original_close(conn, task_id, closing)
            raise RuntimeError("synthetic failure after finalized attempts and task close")

        monkeypatch.setattr(task_repository, "close_task", fail_after_close_sql)
        response = command(client, f"/teacher/tasks/{task['taskId']}/close")
        assert_error(response, 500, "INTERNAL_ERROR")
        assert observed == [{"status": "submitted", "submission_source": "timeout", "answers": 5}]
        assert publication_rows(database) == before
        monkeypatch.setattr(task_repository, "close_task", original_close)
        retried = command(client, f"/teacher/tasks/{task['taskId']}/close")
        assert retried.status_code == 200, retried.text
        received = student.get(API + path(task, "/receipt"))
        assert received.status_code == 200 and received.json()["submissionSource"] == "timeout"
    after = task_rows(database, task)
    assert len(after["answers"]) == 5
    assert sorted(row["status"] for row in after["attempts"]) == ["not_started", "submitted"]
