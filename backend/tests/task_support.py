"""Publish and collection fixtures are confined to temporary verification databases."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from psycopg.types.json import Jsonb

from .roster_support import request_write, snapshot_rows
from .test_foundation_api import assert_contract


def task_business(task):
    """Compare persisted publication data independently of its current server clock."""
    return {key: value for key, value in task.items() if key != "serverNow"}


def publish_body(paper, class_ids, **changes):
    body = {
        "requestId": str(uuid4()),
        "paperId": paper["id"],
        "classIds": [str(value) for value in class_ids],
        "title": "发布验证任务",
        "instructions": "原样保留说明\n独立完成。",
        "expectedPaperUpdatedAt": paper["updatedAt"],
        **changes,
    }
    student_ids = body.get("studentIds") or []
    if student_ids and "studentClasses" not in body and len(class_ids) == 1:
        class_id = str(class_ids[0])
        body["studentClasses"] = [
            {"studentId": str(student_id), "classId": class_id}
            for student_id in dict.fromkeys(student_ids)
        ]
    return body


def publish_ok(client, paper, class_ids, **changes):
    body = publish_body(paper, class_ids, **changes)
    response = request_write(client, "POST", "/teacher/tasks", body)
    assert response.status_code == 201, response.text
    assert_contract(response, "PublishTaskCreated")
    assert response.json()["task"]["taskId"] == body["requestId"]
    return response.json()["task"], body


def publication_rows(database):
    return {
        name: snapshot_rows(database, f"SELECT * FROM public.{name} ORDER BY id")
        for name in ("papers", "paper_items", "tasks", "task_students", "answer_records")
    }


def add_students(database, class_id, *, count=1, prefix="发布测试"):
    created = []
    with database.connect() as connection:
        hashed = connection.execute(
            "SELECT password_hash FROM public.users WHERE role='student' LIMIT 1"
        ).fetchone()["password_hash"]
        for index in range(count):
            student_id, member_id = uuid4(), uuid4()
            number = f"TASK-{uuid4().hex[:16]}"
            connection.execute(
                """INSERT INTO public.users(id,name,login_name,password_hash,role,identity_number)
                VALUES(%s,%s,%s,%s,'student',%s)""",
                (student_id, f"{prefix}{index + 1}", f"task.{uuid4().hex}", hashed, number),
            )
            connection.execute(
                """INSERT INTO public.class_members(id,class_id,user_id,joined_at)
                VALUES(%s,%s,%s,%s)""",
                (member_id, class_id, student_id, datetime.now(UTC) - timedelta(days=1)),
            )
            created.append(student_id)
    return created


def teach(database, teacher_id, class_id, subject="科学", *, future=False):
    joined = (
        datetime.now(UTC) + timedelta(days=1) if future else datetime.now(UTC) - timedelta(days=1)
    )
    with database.connect() as connection:
        connection.execute(
            """INSERT INTO public.class_members(class_id,user_id,subject,joined_at)
            VALUES(%s,%s,%s,%s)""",
            (class_id, teacher_id, subject, joined),
        )


def seed_recipient_answers(
    database, task, paper, *, draft_ids=(), submitted_scores=None, automatic=False
):
    """Build real draft/submitted rows through all normal table triggers.

    A submitted_scores entry is a complete per-question score list; None is ungraded.
    """
    submitted_scores = submitted_scores or {}
    recipients = {
        str(row["student_id"]): row["id"]
        for row in snapshot_rows(
            database,
            "SELECT id,student_id FROM public.task_students WHERE task_id=%s",
            (task["taskId"],),
        )
    }
    with database.connect() as connection:
        for student_id in [*draft_ids, *submitted_scores]:
            recipient_id = recipients[str(student_id)]
            connection.execute(
                """WITH beginning AS MATERIALIZED (
                  SELECT greatest(clock_timestamp(),t.published_at,t.opens_at) AS started,
                    t.closes_at,t.time_limit_minutes
                  FROM public.tasks t JOIN public.task_students s ON s.task_id=t.id WHERE s.id=%s
                ) UPDATE public.task_students SET status='draft',started_at=beginning.started,
                  effective_deadline_at=CASE
                    WHEN closes_at IS NULL AND time_limit_minutes IS NULL THEN NULL
                    WHEN time_limit_minutes IS NULL THEN closes_at
                    WHEN closes_at IS NULL THEN beginning.started+make_interval(mins=>time_limit_minutes)
                    ELSE least(closes_at,beginning.started+make_interval(mins=>time_limit_minutes))
                  END FROM beginning WHERE public.task_students.id=%s""",
                (recipient_id, recipient_id),
            )
            for item in paper["items"]:
                kind = item["content"]["questionType"]
                answer = {
                    "single": "A",
                    "multiple": ["A", "B"],
                    "judge": "false",
                    "blank": ["原答案"] * item["content"]["blankCount"],
                    "essay": "保留的学生答案",
                }[kind]
                connection.execute(
                    """INSERT INTO public.answer_records(task_student_id,paper_item_id,answer_content)
                    VALUES(%s,%s,%s)""",
                    (recipient_id, item["paperItemId"], Jsonb(answer)),
                )
            connection.execute(
                "UPDATE public.task_students SET saved_at=greatest(clock_timestamp(),started_at) WHERE id=%s",
                (recipient_id,),
            )
            if student_id not in submitted_scores:
                continue
            connection.execute(
                """UPDATE public.task_students SET status='submitted',
                submitted_at=greatest(clock_timestamp(),started_at),submission_source='student'
                WHERE id=%s""",
                (recipient_id,),
            )
            for item, score in zip(paper["items"], submitted_scores[student_id], strict=True):
                if score is None:
                    continue
                connection.execute(
                    """UPDATE public.answer_records SET score=%s,comment='已确认评分',
                    grading_source=%s,graded_by=%s,graded_at=clock_timestamp(),version=version+1
                    WHERE task_student_id=%s AND paper_item_id=%s""",
                    (
                        score,
                        "auto" if automatic else "teacher",
                        None if automatic else task["publishedBy"],
                        recipient_id,
                        item["paperItemId"],
                    ),
                )
    return recipients


def seed_browser_collection_fixture(database, records, media_directory):
    """Create real collection states only inside a disposable browser environment."""
    from fastapi.testclient import TestClient

    from app.config import Settings
    from app.main import create_app

    from .paper_support import create_paper, new_item
    from .support import ORIGIN
    from .test_foundation_api import login

    database.require_disposable()
    settings = Settings(
        db_dsn=database.app_dsn,
        allowed_origins=(ORIGIN,),
        cookie_secure=False,
        pool_min_size=1,
        pool_max_size=5,
        media_root=media_directory,
    )
    extra = add_students(database, records["class_a"], count=3, prefix="收卷样例")
    with TestClient(create_app(settings), base_url=ORIGIN, raise_server_exceptions=False) as client:
        login(client)
        paper = create_paper(
            client,
            [new_item(order=1, score=5), new_item("judge", order=2, score=5)],
            title="临时收卷状态试卷",
        )["paper"]
        task, _ = publish_ok(
            client,
            paper,
            [records["class_a"], records["class_b"]],
            title="浏览器收卷状态验证",
        )
    seed_recipient_answers(
        database,
        task,
        paper,
        draft_ids=[records["student_b"]],
        submitted_scores={extra[0]: [None, None], extra[1]: [0, None], extra[2]: [0, 0]},
    )
    return {
        "taskId": task["taskId"],
        "expected": 5,
        "submitted": 3,
        "pending": 2,
        "graded": 1,
        "pendingAnswers": 3,
        "gradedAnswers": 3,
        "zeroName": "收卷样例3",
        "draftName": "验证学生乙",
        "notStartedName": "验证学生",
        "pendingName": "收卷样例1",
        "partialName": "收卷样例2",
        "classId": str(records["class_a"]),
        "classExpected": 4,
    }
