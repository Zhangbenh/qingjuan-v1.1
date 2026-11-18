"""Statistics stay coherent while real student/worker submissions commit."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event

import psycopg
import pytest

from app.modules.student_tasks.worker import AutoSubmitWorker

from .test_analytics import read, stable
from .test_student_tasks import prepare, save, start, student_client, submit, versions


@pytest.mark.parametrize("endpoint", ["analysis", "results"])
@pytest.mark.parametrize("source", ["student", "timeout"])
def test_read_packet_keeps_one_snapshot_while_submission_commits(
    client, records, settings, monkeypatch, endpoint, source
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
            response = save(student, task, item, answer)
            assert response.status_code == 201, response.text

        before = read(client, task, endpoint)
        snapshot_read, release = Event(), Event()
        original = psycopg.Connection.execute
        held = []

        def hold_packet(connection, query, params=None, *args, **kwargs):
            cursor = original(connection, query, params, *args, **kwargs)
            text = query if isinstance(query, str) else query.as_string(connection)
            if not held and "statement_timestamp() AS as_of" in text:
                # The database has produced this complete MVCC packet. Hold its
                # response while another transaction commits, without row locks.
                held.append(True)
                snapshot_read.set()
                assert release.wait(timeout=10)
            return cursor

        monkeypatch.setattr(psycopg.Connection, "execute", hold_packet)
        with ThreadPoolExecutor(max_workers=1) as executor:
            pending_read = executor.submit(read, client, task, endpoint)
            try:
                assert snapshot_read.wait(timeout=5), "analysis never reached its snapshot read"
                if source == "student":
                    submitted = submit(
                        student,
                        task,
                        versions(paper, {item["paperItemId"]: 1 for item in paper["items"]}),
                    )
                    assert submitted.status_code == 200, submitted.text
                else:
                    now[0] += timedelta(minutes=2)
                    worker = AutoSubmitWorker(student.app.state.db, clock=lambda: now[0])
                    assert worker.run_batch() == 1
                assert not pending_read.done()
            finally:
                release.set()
            during = pending_read.result(timeout=15)

        assert held == [True]
        assert stable(during) == stable(before)
        after = read(client, task, endpoint)
        if endpoint == "analysis":
            assert before["stats"]["submitted"] == 0
            assert after["stats"] == {
                "expected": 1,
                "submitted": 1,
                "pending": 0,
                "graded": 1,
                "average": 6,
                "min": 6,
                "max": 6,
                "fullScore": 6,
            }
            assert [q["gradedCount"] for q in after["questions"]] == [1, 1, 1]
            assert [band["count"] for band in after["distribution"]] == [0, 0, 0, 0, 1]
        else:
            assert before["items"][0]["answerStatus"] == "draft"
            assert all(cell["answerId"] is None for cell in before["items"][0]["cells"])
            row = after["items"][0]
            assert row["answerStatus"] == "submitted" and row["gradingStatus"] == "graded"
            assert row["totalScore"] == 6
            assert [cell["score"] for cell in row["cells"]] == [1, 2, 3]
            assert all(cell["answerId"] is not None for cell in row["cells"])
