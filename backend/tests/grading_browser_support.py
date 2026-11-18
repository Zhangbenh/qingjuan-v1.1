"""Non-100-point, paginated grading fixture; never used in the main database."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

from .grading_support import prepare_grading
from .support import ORIGIN
from .task_support import publish_ok
from .test_foundation_api import API


def seed_grading_browser_fixture(database, records, media_directory):
    database.require_disposable()
    settings = Settings(
        db_dsn=database.app_dsn,
        allowed_origins=(ORIGIN,),
        media_root=Path(media_directory),
        auto_submit_enabled=False,
    )
    with TestClient(create_app(settings), base_url=ORIGIN, raise_server_exceptions=False) as client:
        task, paper, attempts = prepare_grading(
            client, records, database, settings, extra_students=22, with_images=True, states=True
        )
        current = client.get(API + f"/teacher/papers/{paper['id']}")
        assert current.status_code == 200, current.text
        other_task, _ = publish_ok(
            client,
            current.json(),
            [records["class_a"], records["class_b"]],
            title="另一独立任务·不可串阅",
        )
    media_id = next(
        block["mediaId"]
        for block in paper["items"][0]["content"]["stem"]
        if block["type"] == "image"
    )
    return {
        "taskId": task["taskId"],
        "otherTaskId": other_task["taskId"],
        "paperId": paper["id"],
        "classIds": [str(records["class_a"]), str(records["class_b"])],
        "paperItemIds": [item["paperItemId"] for item in paper["items"]],
        "mediaId": media_id,
        "fullScore": 25,
        "questionCount": 5,
        "expected": len(attempts),
        "submitted": len(attempts) - 2,
        "draftAnswerId": attempts[1]["answerIds"][4],
        "zeroAnswerId": attempts[2]["answerIds"][0],
        "pendingAnswerId": attempts[0]["answerIds"][3],
        "partialAnswerId": attempts[3]["answerIds"][3],
        "unsubmittedTaskStudentIds": [row["taskStudentId"] for row in attempts[-2:]],
        "students": [
            {
                key: row[key]
                for key in (
                    "taskStudentId",
                    "studentId",
                    "name",
                    "classId",
                    "loginName",
                    "answerIds",
                    "status",
                )
            }
            for row in attempts
        ],
    }
