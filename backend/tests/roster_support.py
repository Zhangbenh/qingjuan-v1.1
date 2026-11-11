"""Roster acceptance helpers; all writes use the disposable fixture database."""

from __future__ import annotations

from uuid import uuid4

from psycopg.types.json import Jsonb

from .test_foundation_api import API, assert_contract, bootstrap, headers


def request_write(client, method, path, payload):
    return client.request(
        method, API + path, headers=headers(bootstrap(client)["csrfToken"]), json=payload
    )


def read_ok(client, path, model, **params):
    response = client.get(API + path, params=params)
    assert response.status_code == 200, response.text
    assert_contract(response, model)
    return response.json()


def create_class(client, *, number=20, year="2026-2027", grade=5, name="名单验证目标班"):
    response = request_write(
        client,
        "POST",
        "/teacher/classes",
        {
            "name": name,
            "schoolYear": year,
            "gradeLevel": grade,
            "classNumber": number,
        },
    )
    assert response.status_code == 201, response.text
    assert_contract(response, "ClassDetail")
    return response.json()


def student_payload(**changes):
    payload = {
        "name": "名单新增验证学生",
        "loginName": "roster.created.student",
        "identityNumber": "ROSTER-00001",
        "initialPassword": "Roster initial password 2026!",
    }
    return {**payload, **changes}


def current_membership(database, student_id):
    with database.connect() as connection:
        return connection.execute(
            "SELECT * FROM public.class_members WHERE user_id=%s AND left_at IS NULL",
            (student_id,),
        ).fetchone()


def snapshot_rows(database, sql, values=()):
    with database.connect() as connection:
        return connection.execute(sql, values).fetchall()


def published_history(database, records):
    """Seed a nonempty locked paper, published recipient and saved answer."""
    paper, item, task, recipient = [uuid4() for _ in range(4)]
    question = {
        "question_type": "essay",
        "subject": "科学",
        "stem": [{"type": "text", "text": "记录观察结果。"}],
        "options": [],
        "blank_count": 0,
        "reference_answer": "如实记录",
        "rubric": "记录完整",
        "knowledge_tags": ["观察"],
    }
    with database.connect() as connection:
        connection.execute(
            "INSERT INTO public.papers(id,title,subject,created_by) VALUES(%s,'名单历史保护','科学',%s)",
            (paper, records["teacher_a"]),
        )
        connection.execute(
            "INSERT INTO public.paper_items(id,paper_id,sort_order,score,question_snapshot) "
            "VALUES(%s,%s,1,10,%s)",
            (item, paper, Jsonb(question)),
        )
        connection.execute("UPDATE public.papers SET status='locked' WHERE id=%s", (paper,))
        connection.execute(
            "INSERT INTO public.tasks(id,paper_id,title,published_by) VALUES(%s,%s,'历史任务',%s)",
            (task, paper, records["teacher_a"]),
        )
        connection.execute(
            "INSERT INTO public.task_students(id,task_id,student_id,student_name_snapshot,"
            "student_number_snapshot,class_id,class_name_snapshot,school_year_snapshot,grade_level_snapshot) "
            "VALUES(%s,%s,%s,'验证学生','FIXTURE-001',%s,'验证一班','2026-2027',5)",
            (recipient, task, records["student"], records["class_a"]),
        )
        connection.execute(
            "UPDATE public.task_students SET status='draft',started_at=clock_timestamp() WHERE id=%s",
            (recipient,),
        )
        connection.execute(
            "INSERT INTO public.answer_records(task_student_id,paper_item_id,answer_content) VALUES(%s,%s,%s)",
            (recipient, item, Jsonb("已经保存的真实验证答案")),
        )
    return history_snapshot(database, recipient)


def history_snapshot(database, recipient):
    if isinstance(recipient, dict):
        recipient = recipient["recipient"]["id"]
    with database.connect() as connection:
        return {
            "recipient": connection.execute(
                "SELECT * FROM public.task_students WHERE id=%s", (recipient,)
            ).fetchone(),
            "answers": connection.execute(
                "SELECT * FROM public.answer_records WHERE task_student_id=%s ORDER BY id",
                (recipient,),
            ).fetchall(),
        }
