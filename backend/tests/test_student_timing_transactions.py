"""Deadline boundaries and real concurrent finalization, using isolated databases."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from threading import Barrier
from time import monotonic, sleep
from uuid import UUID

from fastapi.testclient import TestClient

from app.main import create_app
from app.modules.student_tasks import service as student_service
from app.modules.student_tasks import worker as worker_module
from app.modules.student_tasks.worker import AutoSubmitWorker
from app.modules.tasks import service as task_service

from .roster_support import snapshot_rows
from .support import ORIGIN
from .task_support import add_students, seed_recipient_answers
from .test_foundation_api import assert_error
from .test_student_tasks import (
    command,
    path,
    prepare,
    save,
    start,
    student_client,
    submit,
    versions,
    view,
)


def test_answer_length_limit_and_write_crossing_deadline_roll_back(
    client, records, settings, database, monkeypatch
):
    task, paper = prepare(client, records, timing={"timeLimitMinutes": 1})
    now = [datetime.now(UTC)]
    with student_client(settings, clock=lambda: now[0]) as student:
        started = start(student, task)
        item = paper["items"][4]
        assert save(student, task, item, "字" * 20000).status_code == 201
        assert_error(save(student, task, item, "字" * 20001, 1), 422, "VALIDATION_ERROR")
        previous = snapshot_rows(database, "SELECT * FROM public.answer_records ORDER BY id")
        deadline = datetime.fromisoformat(started["effectiveDeadlineAt"])
        real_update = student_service.repository.update_answer

        def delayed_update(*args):
            result = real_update(*args)
            now[0] = deadline
            return result

        monkeypatch.setattr(student_service.repository, "update_answer", delayed_update)
        assert_error(save(student, task, item, "不能进入超时答卷的迟到内容", 1), 409, "TASK_CLOSED")
        assert (
            snapshot_rows(database, "SELECT * FROM public.answer_records ORDER BY id") == previous
        )
        worker = AutoSubmitWorker(student.app.state.db, clock=lambda: now[0])
        assert worker.run_batch() == 1
        row = snapshot_rows(
            database, "SELECT * FROM public.answer_records WHERE id=%s", (previous[0]["id"],)
        )[0]
        assert row["answer_content"] == "字" * 20000


def test_submission_crossing_deadline_while_filling_blanks_uses_timeout_source(
    client, records, settings, monkeypatch
):
    task, paper = prepare(client, records, timing={"timeLimitMinutes": 1})
    now = [datetime.now(UTC)]
    with student_client(settings, clock=lambda: now[0]) as student:
        started = start(student, task)
        deadline = datetime.fromisoformat(started["effectiveDeadlineAt"])
        original = student_service.repository.insert_answer

        def filling_crosses_boundary(*args):
            result = original(*args)
            now[0] = deadline + timedelta(seconds=1)
            return result

        monkeypatch.setattr(student_service.repository, "insert_answer", filling_crosses_boundary)
        response = submit(student, task, versions(paper))
        assert response.status_code == 200, response.text
        assert response.json()["submissionSource"] == "timeout"
        assert response.json()["submittedAt"] == student_service.timestamp(now[0])


def test_startup_compensation_drains_backlog_without_waiting_for_periodic_interval(
    client, records, settings, database
):
    task, _paper = prepare(client, records, timing={"timeLimitMinutes": 1}, both=True)
    now = [datetime.now(UTC)]
    with (
        student_client(settings, clock=lambda: now[0]) as one,
        student_client(settings, clock=lambda: now[0], name="fixture.student.b") as two,
    ):
        start(one, task)
        start(two, task)
    now[0] += timedelta(minutes=2)
    resumed = create_app(
        replace(
            settings,
            auto_submit_enabled=True,
            auto_submit_interval_seconds=60,
            auto_submit_batch_size=1,
        )
    )
    resumed.state.auto_submit.clock = lambda: now[0]
    with TestClient(resumed, base_url=ORIGIN, raise_server_exceptions=False):
        until = monotonic() + 3
        while monotonic() < until:
            rows = snapshot_rows(
                database, "SELECT status,submission_source FROM public.task_students"
            )
            if len(rows) == 2 and all(row["status"] == "submitted" for row in rows):
                break
            sleep(0.02)
        assert len(rows) == 2 and all(row["submission_source"] == "timeout" for row in rows)


def test_failed_prefix_is_deferred_across_batches_so_later_student_is_not_starved(
    client, records, settings, database, monkeypatch
):
    extra = add_students(database, records["class_a"])[0]
    task, paper = prepare(client, records, timing={"timeLimitMinutes": 1}, both=True)
    now = [datetime.now(UTC)]
    with (
        student_client(settings, clock=lambda: now[0]) as one,
        student_client(settings, clock=lambda: now[0], name="fixture.student.b") as two,
    ):
        a, b = start(one, task), start(two, task)
        seed_recipient_answers(database, task, paper, draft_ids=[extra])
        now[0] += timedelta(minutes=2)
        poisoned = {UUID(a["taskStudentId"]), UUID(b["taskStudentId"])}
        original = worker_module.finalize_attempt

        def reject_prefix(conn, task_row, attempt, **kwargs):
            if attempt["id"] in poisoned:
                raise RuntimeError("synthetic finalization failure")
            return original(conn, task_row, attempt, **kwargs)

        monkeypatch.setattr(worker_module, "finalize_attempt", reject_prefix)
        worker = AutoSubmitWorker(
            one.app.state.db, batch_size=1, interval_seconds=60, clock=lambda: now[0]
        )
        assert worker.run_batch() == 0
        assert worker.last_metrics["failed"] == 2 and worker.last_metrics["scanLimited"]
        assert worker.run_batch() == 1
        rows = snapshot_rows(database, "SELECT student_id,status FROM public.task_students")
        assert {row["student_id"]: row["status"] for row in rows}[extra] == "submitted"


def test_concurrent_first_save_has_one_winner_and_returns_real_current_version(
    client, records, settings, database
):
    task, paper = prepare(client, records)
    with student_client(settings) as one, student_client(settings) as two:
        start(one, task)
        barrier = Barrier(2)

        def send(peer, answer):
            barrier.wait(timeout=3)
            return save(peer, task, paper["items"][4], answer)

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(
                pool.map(lambda pair: send(*pair), [(one, "甲页面答案"), (two, "乙页面答案")])
            )
        assert sorted(response.status_code for response in responses) == [201, 409]
        loser = next(response for response in responses if response.status_code == 409)
        assert loser.json()["error"]["code"] == "VERSION_CONFLICT"
        assert loser.json()["error"]["currentVersion"] == 1
        rows = snapshot_rows(database, "SELECT version FROM public.answer_records")
        assert len(rows) == 1 and rows[0]["version"] == 1


def test_student_timeout_submit_racing_worker_finalizes_only_once(
    client, records, settings, database
):
    task, paper = prepare(client, records, timing={"timeLimitMinutes": 1})
    now = [datetime.now(UTC)]
    with student_client(settings, clock=lambda: now[0]) as student:
        start(student, task)
        now[0] += timedelta(minutes=2)
        worker = AutoSubmitWorker(student.app.state.db, clock=lambda: now[0])
        barrier = Barrier(2)

        def finish_request():
            barrier.wait(timeout=3)
            return submit(student, task, versions(paper))

        def finish_worker():
            barrier.wait(timeout=3)
            return worker.run_batch()

        with ThreadPoolExecutor(max_workers=2) as pool:
            response_future = pool.submit(finish_request)
            worker_future = pool.submit(finish_worker)
            response, count = response_future.result(timeout=10), worker_future.result(timeout=10)
        assert response.status_code == 200, response.text
        assert count in {0, 1} and response.json()["submissionSource"] == "timeout"
        rows = snapshot_rows(
            database,
            "SELECT a.version,i.question_snapshot->>'question_type' AS kind FROM public.answer_records a JOIN public.paper_items i ON i.id=a.paper_item_id",
        )
        assert len(rows) == 5
        assert all(
            row["version"] == (2 if row["kind"] in {"single", "multiple", "judge"} else 1)
            for row in rows
        )


def test_manual_close_preserves_the_submission_reason_for_each_deadline(
    client, records, settings, database, monkeypatch
):
    task, _paper = prepare(client, records, timing={"timeLimitMinutes": 1}, both=True)
    now = [datetime.now(UTC)]
    with (
        student_client(settings, clock=lambda: now[0]) as first,
        student_client(settings, clock=lambda: now[0], name="fixture.student.b") as second,
    ):
        a = start(first, task)
        now[0] += timedelta(seconds=30)
        b = start(second, task)
        now[0] += timedelta(seconds=35)
        monkeypatch.setattr(task_service, "utcnow", lambda: now[0])
        closed = command(client, f"/teacher/tasks/{task['taskId']}/close")
        assert closed.status_code == 200, closed.text
        first_receipt = first.get("/api/v1" + path(task, "/receipt"))
        assert first_receipt.status_code == 200
        assert first_receipt.json()["submissionSource"] == "timeout"
        assert first_receipt.json()["submittedAt"] == student_service.timestamp(now[0])
        collected = view(second, task)
        assert collected["answerStatus"] == "submitted" and collected["readOnly"]
        assert not collected["autoSubmitPending"]
        assert collected["receipt"]["submissionSource"] == "teacher_close"
        assert collected["receipt"]["submittedAt"] == closed.json()["closedAt"]
        assert a["effectiveDeadlineAt"] < b["effectiveDeadlineAt"]
        before = snapshot_rows(database, "SELECT * FROM public.answer_records ORDER BY id")
        now[0] += timedelta(minutes=5)
        worker = AutoSubmitWorker(first.app.state.db, clock=lambda: now[0])
        assert worker.run_batch() == 0
        assert snapshot_rows(database, "SELECT * FROM public.answer_records ORDER BY id") == before
        repeat = command(client, f"/teacher/tasks/{task['taskId']}/close")
        assert repeat.json() == closed.json()
