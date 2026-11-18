"""Multi-task historical capacity is distinct from a single dense paper matrix."""

from datetime import UTC, datetime, timedelta
from time import perf_counter

import psycopg

from .dashboard_support import historical_task, read_dashboard
from .paper_support import create_paper, new_item
from .task_support import add_students
from .test_foundation_api import login


def test_50_tasks_5000_submissions_100000_answers_keep_global_counts_and_bounded_lists(
    client, records, database, monkeypatch
):
    database.require_disposable()
    add_students(database, records["class_a"], count=99)
    login(client)
    paper = create_paper(client, [new_item("essay", order=i, score=1) for i in range(1, 21)])[
        "paper"
    ]
    now = datetime.now(UTC)
    tasks = [
        historical_task(database, records, paper, published_at=now - timedelta(days=100 - index))
        for index in range(50)
    ]
    with database.connect() as conn:
        conn.execute(
            """UPDATE public.task_students SET status='draft',started_at=clock_timestamp()"""
        )
        conn.execute(
            """INSERT INTO public.answer_records(task_student_id,paper_item_id,answer_content)
            SELECT s.id,i.id,to_jsonb('历史任务容量答案'::text) FROM public.task_students s
            JOIN public.tasks t ON t.id=s.task_id JOIN public.paper_items i ON i.paper_id=t.paper_id"""
        )
        conn.execute(
            """UPDATE public.task_students SET status='submitted',submission_source='student',
            submitted_at=greatest(clock_timestamp(),started_at)"""
        )
        conn.execute(
            "UPDATE public.tasks SET status='closed',closed_at=clock_timestamp() WHERE id=ANY(%s::uuid[])",
            ([task["taskId"] for task in tasks[:10]],),
        )
    original, business_reads = psycopg.Connection.execute, []

    def observe(connection, query, params=None, *args, **kwargs):
        text = query if isinstance(query, str) else query.as_string(connection)
        if text.startswith("WITH visible AS (") and "selected AS (" in text:
            # Verify the actual application connection retains production's
            # timeout. Do not weaken the budget for the acceptance fixture.
            assert (
                original(connection, "SHOW statement_timeout").fetchone()["statement_timeout"]
                == "5s"
            )
            business_reads.append(text)
        return original(connection, query, params, *args, **kwargs)

    monkeypatch.setattr(psycopg.Connection, "execute", observe)
    began = perf_counter()
    result = read_dashboard(client)
    elapsed = perf_counter() - began
    assert len(business_reads) == 1
    assert result["openTasks"] == 40
    assert result["submittedSubmissions"] == result["pendingSubmissions"] == 5000
    assert result["gradedSubmissions"] == 0
    assert len(result["recentTasks"]) == len(result["pendingTasks"]) == 5
    assert [task["taskId"] for task in result["pendingTasks"]] == [
        task["taskId"] for task in tasks[:5]
    ]
    assert [task["taskId"] for task in result["recentTasks"]] == [
        task["taskId"] for task in tasks[-1:-6:-1]
    ]
    assert all(task["progress"]["submitted"] == 100 for task in result["recentTasks"])
    print(
        f"dashboard historical capacity: tasks=50 students=5000 answers=100000 read={elapsed:.3f}s"
    )
