"""Bounded detail pages must not restrict full-history student statistics."""

from datetime import UTC, datetime, timedelta
from time import perf_counter

import psycopg

from .dashboard_support import historical_task
from .paper_support import create_paper, new_item
from .student_analysis_support import analysis, selection
from .test_foundation_api import login


def test_200_historical_tasks_10000_formal_answers_under_real_sql_budget(
    client, records, database, monkeypatch
):
    database.require_disposable()
    login(client)
    paper = create_paper(client, [new_item("essay", order=i, score=1) for i in range(1, 51)])[
        "paper"
    ]
    now = datetime.now(UTC)
    tasks = [
        historical_task(database, records, paper, published_at=now - timedelta(days=201 - index))
        for index in range(200)
    ]
    with database.connect() as conn:
        conn.execute("UPDATE public.task_students SET status='draft',started_at=clock_timestamp()")
        conn.execute("""INSERT INTO public.answer_records(task_student_id,paper_item_id,answer_content)
            SELECT s.id,i.id,to_jsonb('学生历史容量答案'::text) FROM public.task_students s
            JOIN public.tasks t ON t.id=s.task_id JOIN public.paper_items i ON i.paper_id=t.paper_id""")
        conn.execute("""UPDATE public.task_students SET status='submitted',submission_source='student',
            submitted_at=greatest(clock_timestamp(),started_at)""")
        conn.execute(
            """UPDATE public.answer_records SET score=1,comment='',graded_at=clock_timestamp(),
            grading_source='teacher',graded_by=%s,version=version+1""",
            (records["teacher_a"],),
        )
        assert (
            conn.execute("SELECT count(*) AS n FROM public.answer_records").fetchone()["n"] == 10000
        )
    original, reads = psycopg.Connection.execute, []

    def observe(connection, query, params=None, *args, **kwargs):
        text = query if isinstance(query, str) else query.as_string(connection)
        if "knowledge_items AS (" in text:
            assert (
                original(connection, "SHOW statement_timeout").fetchone()["statement_timeout"]
                == "5s"
            )
            reads.append(text)
        return original(connection, query, params, *args, **kwargs)

    monkeypatch.setattr(psycopg.Connection, "execute", observe)
    began = perf_counter()
    result = analysis(client, records["student"])
    elapsed = perf_counter() - began
    assert len(reads) == 1
    assert result["stats"] == {
        "assigned": 200,
        "submitted": 200,
        "pending": 0,
        "graded": 200,
        "averageRate": 100,
    }
    assert result["total"] == 200 and len(result["items"]) == 20
    assert [row["taskId"] for row in result["items"]] == [
        task["taskId"] for task in tasks[-1:-21:-1]
    ]
    assert result["knowledgeCoverage"] == {
        "gradedAnswers": 10000,
        "classifiedAnswers": 10000,
        "unclassifiedAnswers": 0,
        "unclassifiedTasks": 0,
    }
    assert all(
        row["answerCount"] == 10000 and row["taskCount"] == 200 and row["rate"] == 100
        for row in result["knowledge"]
    )
    choices = selection(client, pageSize=1)
    assert choices["total"] == 3 and len(choices["items"]) == 1
    assert choices["subjects"] == ["科学"]
    print(
        f"student analysis history capacity: tasks=200 formal_answers=10000 read={elapsed:.3f}s sql_timeout=5s"
    )
