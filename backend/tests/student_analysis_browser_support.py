"""Student analysis history is seeded only in disposable browser databases."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

from .dashboard_support import historical_task
from .grading_support import save_draft
from .knowledge_support import POINT_A, POINT_B, seed_legacy_browser_paper
from .paper_support import create_paper, new_item
from .roster_support import snapshot_rows
from .support import ORIGIN
from .task_support import add_students, seed_recipient_answers
from .test_foundation_api import API, login


def stamp(value):
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def seed_student_analysis_browser_fixture(database, records, media_directory):
    database.require_disposable()
    settings = Settings(
        db_dsn=database.app_dsn,
        allowed_origins=(ORIGIN,),
        media_root=Path(media_directory),
        auto_submit_enabled=False,
        recognition_enabled=False,
    )
    anchor = (
        datetime.now(ZoneInfo("Asia/Shanghai"))
        .replace(hour=0, minute=0, second=0, microsecond=0)
        .astimezone(UTC)
    )
    departed = add_students(database, records["class_a"], count=1, prefix="历史学生")[0]
    departed_before = snapshot_rows(
        database, "SELECT name,identity_number FROM public.users WHERE id=%s", (departed,)
    )[0]
    with TestClient(create_app(settings), base_url=ORIGIN, raise_server_exceptions=False) as client:
        login(client)
        one = new_item("essay", score=100)
        one["content"]["knowledgePointIds"] = [str(POINT_A)]
        one["explanation"] = "先核对作答中的关键观察，再对照评分依据。"
        paper100 = create_paper(client, [one], title="学生分析百分卷")["paper"]
        one20 = new_item("essay", score=20)
        one20["content"]["knowledgePointIds"] = [str(POINT_A)]
        paper20 = create_paper(client, [one20], title="学生分析20分卷")["paper"]
        first, second = new_item("essay", order=1, score=5), new_item("essay", order=2, score=5)
        first["content"]["knowledgePointIds"] = [str(POINT_A), str(POINT_B)]
        second["content"]["knowledgePointIds"] = [str(POINT_A)]
        multi = create_paper(client, [first, second], title="学生分析多标签卷")["paper"]
        legacy = seed_legacy_browser_paper(database, records)
        legacy_paper = client.get(API + f"/teacher/papers/{legacy['paperId']}").json()
        task90 = historical_task(
            database,
            records,
            paper100,
            published_at=anchor - timedelta(days=29) + timedelta(hours=12),
            title="90分历史任务",
        )
        task50 = historical_task(
            database,
            records,
            paper20,
            published_at=anchor - timedelta(days=28) + timedelta(hours=12),
            title="10分非百分任务",
        )
        zero = historical_task(
            database,
            records,
            legacy_paper,
            published_at=anchor - timedelta(days=27) + timedelta(hours=12),
            title="旧标签零分任务",
        )
        partial = historical_task(
            database,
            records,
            multi,
            published_at=anchor - timedelta(days=26) + timedelta(hours=12),
            title="部分阅完多标签任务",
        )
        for task, paper, scores in [
            (task90, paper100, [90]),
            (task50, paper20, [10]),
            (zero, legacy_paper, [0]),
            (partial, multi, [2, None]),
        ]:
            seed_recipient_answers(
                database, task, paper, submitted_scores={records["student"]: scores}
            )
        for index in range(20):
            task = historical_task(
                database,
                records,
                multi,
                published_at=anchor - timedelta(days=25 - index) + timedelta(hours=12),
                title=f"未交练习{index + 1:02}",
            )
            if index == 19:
                seed_recipient_answers(database, task, multi, draft_ids=[records["student"]])
        outside = historical_task(
            database,
            records,
            paper20,
            published_at=anchor - timedelta(days=120) + timedelta(hours=12),
            title="90天范围外任务",
        )
        seed_recipient_answers(
            database, outside, paper20, submitted_scores={records["student"]: [20]}
        )
        answer = snapshot_rows(
            database,
            "SELECT a.id,a.version,s.id AS task_student_id FROM public.answer_records a "
            "JOIN public.task_students s ON s.id=a.task_student_id WHERE s.task_id=%s "
            "AND s.student_id=%s AND a.score IS NULL ORDER BY a.id LIMIT 1",
            (partial["taskId"], records["student"]),
        )[0]
        response = save_draft(
            client,
            partial,
            str(answer["id"]),
            4,
            "分析核查不得清除本草稿",
            version=answer["version"],
        )
        assert response.status_code == 200, response.text
        pending_answer = str(answer["id"])
    # Current roster with no task must remain selectable. Add after freezing history.
    private = add_students(database, records["class_private"], count=1, prefix="无权学生")[0]
    with database.connect() as conn:
        conn.execute(
            "UPDATE public.class_members SET left_at=clock_timestamp() "
            "WHERE user_id=%s AND subject IS NULL AND left_at IS NULL",
            (departed,),
        )
        conn.execute(
            "UPDATE public.users SET name='迁出后的私有新姓名',identity_number='PRIVATE-AFTER-MOVE' WHERE id=%s",
            (departed,),
        )
        conn.execute(
            "INSERT INTO public.class_members(class_id,user_id) VALUES(%s,%s)",
            (records["class_private"], departed),
        )
    # Another publisher's result is visible only to that publisher, even for the same student.
    with TestClient(create_app(settings), base_url=ORIGIN, raise_server_exceptions=False) as other:
        login(other, "fixture.teacher.b")
        other_paper = create_paper(other, [new_item("essay", score=100)], title="乙教师独立卷")[
            "paper"
        ]
    other_records = {**records, "teacher_a": records["teacher_b"]}
    other_task = historical_task(
        database,
        other_records,
        other_paper,
        published_at=anchor - timedelta(days=2) + timedelta(hours=12),
        title="乙教师独立任务",
    )
    seed_recipient_answers(
        database, other_task, other_paper, submitted_scores={records["student"]: [99]}
    )
    current_only = add_students(database, records["class_a"], count=21, prefix="当前学生")
    formal = snapshot_rows(
        database,
        "SELECT a.id,s.id AS task_student_id FROM public.answer_records a "
        "JOIN public.task_students s ON s.id=a.task_student_id WHERE s.task_id=%s AND s.student_id=%s",
        (task90["taskId"], records["student"]),
    )[0]
    return {
        "studentId": str(records["student"]),
        "studentName": "验证学生",
        "studentNumber": "FIXTURE-001",
        "classId": str(records["class_a"]),
        "departedStudentId": str(departed),
        "departedName": departed_before["name"],
        "departedNumber": departed_before["identity_number"],
        "currentOnlyId": str(current_only[0]),
        "privateStudentId": str(private),
        "task90": task90["taskId"],
        "task50": task50["taskId"],
        "zeroTask": zero["taskId"],
        "partialTask": partial["taskId"],
        "outsideTask": outside["taskId"],
        "otherTask": other_task["taskId"],
        "answer90": str(formal["id"]),
        "attempt90": str(formal["task_student_id"]),
        "pendingAnswer": pending_answer,
        "pointA": str(POINT_A),
        "pointB": str(POINT_B),
        "from": stamp(anchor - timedelta(days=89)),
        "to": stamp(anchor + timedelta(days=1)),
        "pairFrom": stamp(anchor - timedelta(days=29)),
        "pairTo": stamp(anchor - timedelta(days=27)),
        "expected": {
            "assigned": 24,
            "submitted": 4,
            "pending": 1,
            "graded": 3,
            "averageRate": 46.67,
        },
        "coverage": {
            "gradedAnswers": 4,
            "classifiedAnswers": 3,
            "unclassifiedAnswers": 1,
            "unclassifiedTasks": 1,
        },
    }
