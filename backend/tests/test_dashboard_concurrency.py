"""The workbench has one business snapshot while submissions and teacher writes compete."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.modules.student_tasks.worker import AutoSubmitWorker

from .dashboard_support import read_dashboard, stable_dashboard
from .roster_support import snapshot_rows
from .support import ORIGIN
from .task_support import publish_body, seed_recipient_answers
from .test_foundation_api import API, bootstrap, headers, login
from .test_student_tasks import prepare, save, start, student_client, submit, versions


def hold_dashboard_packet(monkeypatch):
    snapshot_read, release = Event(), Event()
    original, held = psycopg.Connection.execute, []

    def hold(connection, query, params=None, *args, **kwargs):
        cursor = original(connection, query, params, *args, **kwargs)
        text = query if isinstance(query, str) else query.as_string(connection)
        if not held and "statement_timestamp() AS as_of,selected.*" in text:
            held.append(True)
            snapshot_read.set()
            assert release.wait(timeout=15)
        return cursor

    monkeypatch.setattr(psycopg.Connection, "execute", hold)
    return snapshot_read, release


@pytest.mark.parametrize("source", ["student", "timeout"])
def test_one_snapshot_does_not_block_concurrent_student_or_worker_submission(
    client, records, settings, monkeypatch, source
):
    task, paper = prepare(
        client,
        records,
        kinds=["single", "multiple", "judge"],
        timing={"timeLimitMinutes": 1} if source == "timeout" else None,
    )
    now = [datetime.now(UTC) + timedelta(seconds=2)]
    with student_client(settings, clock=lambda: now[0]) as student:
        start(student, task)
        for item, answer in zip(paper["items"], ["A", ["A", "B"], "true"], strict=True):
            saved = save(student, task, item, answer)
            assert saved.status_code == 201, saved.text
        before = read_dashboard(client)
        snapshot_read, release = hold_dashboard_packet(monkeypatch)
        with ThreadPoolExecutor(max_workers=1) as executor:
            pending_read = executor.submit(read_dashboard, client)
            try:
                assert snapshot_read.wait(timeout=5)
                if source == "student":
                    response = submit(
                        student,
                        task,
                        versions(paper, {item["paperItemId"]: 1 for item in paper["items"]}),
                    )
                    assert response.status_code == 200, response.text
                else:
                    now[0] += timedelta(minutes=2)
                    assert (
                        AutoSubmitWorker(student.app.state.db, clock=lambda: now[0]).run_batch()
                        == 1
                    )
                # The submission committed while dashboard still holds its read
                # packet. No new task/attempt/answer lock is held by A05.
                assert not pending_read.done()
            finally:
                release.set()
            during = pending_read.result(timeout=15)
        assert stable_dashboard(during) == stable_dashboard(before)
        after = read_dashboard(client)
        assert after["submittedSubmissions"] == after["gradedSubmissions"] == 1
        assert after["pendingSubmissions"] == 0 and after["pendingTasks"] == []
        assert after["recentTasks"][0]["progress"]["graded"] == 1


@pytest.mark.parametrize("action", ["publish", "last_grade", "close"])
def test_teacher_identity_lock_serializes_writes_without_mixing_dashboard_packet(
    client, records, settings, database, monkeypatch, action
):
    task, paper = prepare(client, records, kinds=["essay"])
    if action == "last_grade":
        seed_recipient_answers(database, task, paper, submitted_scores={records["student"]: [None]})
        answer = snapshot_rows(database, "SELECT id,version FROM public.answer_records")[0]
    before = read_dashboard(client)
    with TestClient(
        create_app(settings), base_url=ORIGIN, raise_server_exceptions=False
    ) as teacher:
        login(teacher)
        csrf_headers = headers(bootstrap(teacher)["csrfToken"])
        if action == "publish":
            paper_response = teacher.get(API + f"/teacher/papers/{paper['id']}")
            assert paper_response.status_code == 200, paper_response.text
            path, method = "/teacher/tasks", "POST"
            payload = publish_body(paper_response.json(), [records["class_a"]])
        elif action == "last_grade":
            path = f"/teacher/tasks/{task['taskId']}/answers/{answer['id']}/grade"
            method, payload = (
                "PUT",
                {"score": 0, "comment": "确认最后一题", "expectedVersion": answer["version"]},
            )
        else:
            path, method, payload = f"/teacher/tasks/{task['taskId']}/close", "POST", None
        snapshot_read, release = hold_dashboard_packet(monkeypatch)
        writer_started, writer_done = Event(), Event()

        def write():
            writer_started.set()
            kwargs = {"headers": csrf_headers}
            if payload is not None:
                kwargs["json"] = payload
            response = teacher.request(method, API + path, **kwargs)
            writer_done.set()
            return response

        with ThreadPoolExecutor(max_workers=2) as executor:
            read_future = executor.submit(read_dashboard, client)
            try:
                assert snapshot_read.wait(timeout=5)
                write_future = executor.submit(write)
                assert writer_started.wait(timeout=5)
                # Existing authorization locks the same teacher identity. This
                # normal serialization is preserved; A05 adds no business locks.
                assert not writer_done.wait(timeout=0.05)
            finally:
                release.set()
            during = read_future.result(timeout=15)
            response = write_future.result(timeout=15)
        assert response.status_code in {200, 201}, response.text
        assert stable_dashboard(during) == stable_dashboard(before)
        after = read_dashboard(client)
        if action == "publish":
            assert after["openTasks"] == 2 and len(after["recentTasks"]) == 2
        elif action == "last_grade":
            assert after["gradedSubmissions"] == 1 and after["pendingSubmissions"] == 0
            assert after["pendingTasks"] == []
        else:
            assert after["openTasks"] == 0
            assert after["recentTasks"][0]["availability"] == "closed"
