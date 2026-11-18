"""Question/media test data is synthetic and stored only in disposable locations."""

from __future__ import annotations

from io import BytesIO
from uuid import uuid4

from PIL import Image
from psycopg.types.json import Jsonb

from .knowledge_support import POINT_A, POINT_B
from .roster_support import request_write, snapshot_rows
from .test_foundation_api import API, assert_contract, bootstrap, headers


def question_payload(kind="single", **changes):
    choices = [
        {"id": "A", "content": [{"type": "text", "text": "选项甲"}]},
        {"id": "B", "content": [{"type": "text", "text": "选项乙"}]},
    ]
    content = {
        "questionType": kind,
        "subject": "科学",
        "stem": [{"type": "text", "text": "  保留题干原文与换行\n观察实验。  "}],
        "options": choices if kind in {"single", "multiple"} else [],
        "blankCount": 2 if kind == "blank" else 0,
        "referenceAnswer": {
            "single": "A",
            "multiple": ["A", "B"],
            "judge": "true",
            "blank": [" 温度 ", "质量"],
            "essay": "  原样参考答案\n继续记录。  ",
        }[kind],
        "rubric": "按实验条件与记录评分。",
        "knowledgePointIds": sorted([str(POINT_A), str(POINT_B)]),
    }
    return {"content": content, "defaultScore": 3.5, **changes}


def create_question(client, payload=None):
    response = request_write(client, "POST", "/teacher/questions", payload or question_payload())
    assert response.status_code == 201, response.text
    assert_contract(response, "QuestionDetail")
    return response.json()


def image_bytes(fmt="PNG", size=(3, 2), color=(25, 80, 130), *, uncompressed=False):
    output = BytesIO()
    image = Image.new("RGB", size, color)
    options = {"compress_level": 0} if fmt == "PNG" and uncompressed else {}
    image.save(output, format=fmt, **options)
    image.close()
    return output.getvalue()


def upload_image(client, content=None, *, name="验证配图.png", mime="image/png", extra=None):
    return client.post(
        API + "/teacher/media",
        headers=headers(bootstrap(client)["csrfToken"]),
        files={"file": (name, image_bytes() if content is None else content, mime)},
        data=extra,
    )


def uploaded_image(client, content=None, **kwargs):
    response = upload_image(client, content, **kwargs)
    assert response.status_code == 201, response.text
    assert_contract(response, "MediaUploadResult")
    return response.json()


def media_rows(database):
    return snapshot_rows(database, "SELECT * FROM public.media_files ORDER BY id")


def stored_files(root):
    return {
        str(path.relative_to(root)): path.read_bytes() for path in root.rglob("*") if path.is_file()
    }


def question_snapshot(database, question_id):
    row = snapshot_rows(database, "SELECT * FROM public.questions WHERE id=%s", (question_id,))[0]
    return {
        field: row[field]
        for field in [
            "question_type",
            "subject",
            "stem",
            "options",
            "blank_count",
            "reference_answer",
            "rubric",
            "knowledge_tags",
        ]
    }


def seed_image_task(
    database,
    records,
    snapshot,
    *,
    student_status="not_started",
    task_status="open",
    owner="teacher_a",
    source_question_id=None,
    timing=None,
):
    paper, item, task, recipient = [uuid4() for _ in range(4)]
    with database.connect() as connection:
        connection.execute(
            "INSERT INTO public.papers(id,title,subject,created_by) VALUES(%s,'图片访问历史卷','科学',%s)",
            (paper, records[owner]),
        )
        connection.execute(
            "INSERT INTO public.paper_items(id,paper_id,source_question_id,sort_order,score,question_snapshot) VALUES(%s,%s,%s,1,10,%s)",
            (item, paper, source_question_id, Jsonb(snapshot)),
        )
        connection.execute("UPDATE public.papers SET status='locked' WHERE id=%s", (paper,))
        timing = timing or {}
        connection.execute(
            """INSERT INTO public.tasks(id,paper_id,title,published_by,opens_at,closes_at,time_limit_minutes)
            VALUES(%s,%s,'图片验证任务',%s,%s,%s,%s)""",
            (
                task,
                paper,
                records[owner],
                timing.get("opens_at"),
                timing.get("closes_at"),
                timing.get("time_limit_minutes"),
            ),
        )
        connection.execute(
            "INSERT INTO public.task_students(id,task_id,student_id,student_name_snapshot,student_number_snapshot,class_id,class_name_snapshot,school_year_snapshot,grade_level_snapshot) VALUES(%s,%s,%s,'验证学生','FIXTURE-001',%s,'验证一班','2026-2027',5)",
            (recipient, task, records["student"], records["class_a"]),
        )
        if student_status in {"draft", "submitted"}:
            connection.execute(
                """WITH beginning AS MATERIALIZED (
                  SELECT greatest(clock_timestamp(),published_at,opens_at) AS started,
                         closes_at,time_limit_minutes
                  FROM public.tasks WHERE id=%s
                ) UPDATE public.task_students SET status='draft',started_at=beginning.started,
                  effective_deadline_at=CASE
                    WHEN closes_at IS NULL AND time_limit_minutes IS NULL THEN NULL
                    WHEN time_limit_minutes IS NULL THEN closes_at
                    WHEN closes_at IS NULL THEN beginning.started+make_interval(mins=>time_limit_minutes)
                    ELSE least(closes_at,beginning.started+make_interval(mins=>time_limit_minutes))
                  END FROM beginning WHERE public.task_students.id=%s""",
                (task, recipient),
            )
            connection.execute(
                "INSERT INTO public.answer_records(task_student_id,paper_item_id,answer_content) VALUES(%s,%s,%s)",
                (recipient, item, Jsonb("已经保存的图片题答案")),
            )
        if student_status == "submitted":
            connection.execute(
                "UPDATE public.task_students SET status='submitted',submitted_at=greatest(clock_timestamp(),started_at),submission_source='student' WHERE id=%s",
                (recipient,),
            )
        if task_status == "closed":
            connection.execute(
                "UPDATE public.tasks SET status='closed',closed_at=clock_timestamp() WHERE id=%s",
                (task,),
            )
    return {"paper": paper, "item": item, "task": task, "recipient": recipient}
