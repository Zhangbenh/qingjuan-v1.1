"""Every student-analysis response remains one MVCC business snapshot."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event

import psycopg
import pytest

from app.modules.student_tasks.worker import AutoSubmitWorker

from .student_analysis_support import analysis, stable
from .test_student_tasks import prepare, save, start, student_client, submit, versions


@pytest.mark.parametrize("source", ["student", "timeout"])
def test_analysis_packet_is_coherent_during_submission(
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
        for item, value in zip(paper["items"], ["A", ["A", "B"], "true"], strict=True):
            response = save(student, task, item, value)
            assert response.status_code == 201, response.text
        before = analysis(client, records["student"])
        packet_read, release = Event(), Event()
        original, held = psycopg.Connection.execute, []

        def hold_packet(connection, query, params=None, *args, **kwargs):
            cursor = original(connection, query, params, *args, **kwargs)
            text = query if isinstance(query, str) else query.as_string(connection)
            if not held and "knowledge_items AS (" in text:
                held.append(True)
                packet_read.set()
                assert release.wait(timeout=10)
            return cursor

        monkeypatch.setattr(psycopg.Connection, "execute", hold_packet)
        with ThreadPoolExecutor(max_workers=1) as executor:
            pending = executor.submit(analysis, client, records["student"])
            try:
                assert packet_read.wait(timeout=5), "student analytics never reached its snapshot"
                if source == "student":
                    result = submit(
                        student,
                        task,
                        versions(paper, {i["paperItemId"]: 1 for i in paper["items"]}),
                    )
                    assert result.status_code == 200, result.text
                else:
                    now[0] += timedelta(minutes=2)
                    assert (
                        AutoSubmitWorker(student.app.state.db, clock=lambda: now[0]).run_batch()
                        == 1
                    )
                assert not pending.done()
            finally:
                release.set()
            during = pending.result(timeout=15)
        assert held == [True]
        assert stable(during) == stable(before)
        after = analysis(client, records["student"])
        assert before["stats"] == {
            "assigned": 1,
            "submitted": 0,
            "pending": 0,
            "graded": 0,
            "averageRate": None,
        }
        assert after["stats"] == {
            "assigned": 1,
            "submitted": 1,
            "pending": 0,
            "graded": 1,
            "averageRate": 100,
        }
        assert before["items"][0]["gradingStatus"] == "not_submitted"
        assert after["items"][0]["totalScore"] == 6
        assert after["knowledgeCoverage"]["gradedAnswers"] == 3
        assert all(row["answerCount"] == 3 for row in after["knowledge"])
