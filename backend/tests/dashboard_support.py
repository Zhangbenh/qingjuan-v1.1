"""Workbench fixtures are created only in the disposable verification database."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from .test_foundation_api import API, assert_contract


def read_dashboard(client, **params):
    response = client.get(API + "/teacher/dashboard", params=params)
    assert response.status_code == 200, response.text
    assert_contract(response, "TeacherDashboard")
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-trace-id"]
    return response.json()


def stable_dashboard(data):
    return {key: value for key, value in data.items() if key != "asOf"}


def historical_task(database, records, paper, *, published_at=None, title="历史待阅任务", **timing):
    """Insert immutable publication snapshots through the normal DB guards."""
    database.require_disposable()
    published_at = published_at or datetime.now(UTC) - timedelta(days=30)
    task_id = uuid4()
    with database.connect() as conn:
        conn.execute(
            "UPDATE public.papers SET status='locked' WHERE id=%s AND status='draft'",
            (paper["id"],),
        )
        conn.execute(
            """INSERT INTO public.tasks(id,paper_id,title,published_by,published_at,
            opens_at,closes_at,time_limit_minutes) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)""",
            (
                task_id,
                paper["id"],
                title,
                records["teacher_a"],
                published_at,
                timing.get("opens_at"),
                timing.get("closes_at"),
                timing.get("time_limit_minutes"),
            ),
        )
        conn.execute(
            """INSERT INTO public.task_students(task_id,student_id,student_name_snapshot,
            student_number_snapshot,class_id,class_name_snapshot,school_year_snapshot,grade_level_snapshot)
            SELECT %s,u.id,u.name,u.identity_number,c.id,c.name,c.school_year,c.grade_level
            FROM public.class_members m JOIN public.users u ON u.id=m.user_id
            JOIN public.classes c ON c.id=m.class_id WHERE c.id=%s AND m.left_at IS NULL
            AND m.subject IS NULL AND u.role='student' AND u.status='active'""",
            (task_id, records["class_a"]),
        )
    return {"taskId": str(task_id), "publishedBy": str(records["teacher_a"])}
