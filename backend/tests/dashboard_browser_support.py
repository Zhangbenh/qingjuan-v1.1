"""Bounded dashboard lists over multi-task history, in disposable databases only."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

from .paper_support import create_paper, new_item
from .roster_support import snapshot_rows
from .support import ORIGIN
from .task_support import publish_ok, seed_recipient_answers
from .test_foundation_api import API, bootstrap, headers, login


def seed_dashboard_browser_fixture(database, records, media_directory):
    database.require_disposable()
    settings = Settings(
        db_dsn=database.app_dsn,
        allowed_origins=(ORIGIN,),
        media_root=Path(media_directory),
        auto_submit_enabled=False,
    )
    tasks = []
    with TestClient(create_app(settings), base_url=ORIGIN, raise_server_exceptions=False) as client:
        login(client)
        paper = create_paper(client, [new_item("essay", score=25)], title="工作台25分卷")["paper"]
        for index in range(11):
            if index:
                paper = client.get(API + f"/teacher/papers/{paper['id']}").json()
            timing = {}
            if index == 8:
                timing = {
                    "opensAt": (datetime.now(UTC) + timedelta(days=1))
                    .isoformat()
                    .replace("+00:00", "Z")
                }
            if index == 9:
                timing = {
                    "closesAt": (datetime.now(UTC) + timedelta(seconds=2))
                    .isoformat()
                    .replace("+00:00", "Z")
                }
            task, _ = publish_ok(
                client,
                paper,
                [records["class_a"], records["class_b"]],
                title=f"工作台任务{index + 1:02}",
                **timing,
            )
            tasks.append(task)
            if index < 8:
                seed_recipient_answers(
                    database,
                    task,
                    paper,
                    submitted_scores={records["student"]: [0 if index == 7 else None]},
                )
        closed = client.post(
            API + f"/teacher/tasks/{tasks[0]['taskId']}/close",
            headers=headers(bootstrap(client)["csrfToken"]),
        )
        assert closed.status_code == 200, closed.text
    first = snapshot_rows(
        database,
        "SELECT a.id,s.id AS attempt_id FROM public.answer_records a JOIN public.task_students s ON s.id=a.task_student_id WHERE s.task_id=%s AND s.student_id=%s",
        (tasks[0]["taskId"], records["student"]),
    )[0]
    return {
        "taskIds": [task["taskId"] for task in tasks],
        "pendingIds": [task["taskId"] for task in tasks[:7]],
        "recentIds": [task["taskId"] for task in reversed(tasks[-5:])],
        "firstAnswerId": str(first["id"]),
        "firstTaskStudentId": str(first["attempt_id"]),
        "paperItemId": paper["items"][0]["paperItemId"],
        "metrics": {
            "pendingSubmissions": 7,
            "openTasks": 10,
            "submittedSubmissions": 8,
            "gradedSubmissions": 1,
        },
    }
