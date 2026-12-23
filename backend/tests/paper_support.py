"""Paper acceptance data and history are confined to the verification database."""

from __future__ import annotations

from copy import deepcopy
from uuid import uuid4

from psycopg.types.json import Jsonb

from app.modules.questions.content import writable

from .knowledge_support import MATH_POINT
from .question_support import question_payload
from .roster_support import request_write, snapshot_rows
from .test_foundation_api import API, assert_contract, bootstrap, headers


def new_item(
    kind="essay", *, order=1, key=None, score=0.29, source=None, subject="科学", content=None
):
    body = deepcopy(content if content is not None else question_payload(kind)["content"])
    body = writable(body)
    body["subject"] = subject
    if subject == "数学":
        body["knowledgePointIds"] = [str(MATH_POINT)]
    return {
        "paperItemId": None,
        "clientItemKey": key or f"new-{order}",
        "sourceQuestionId": source,
        "order": order,
        "score": score,
        "content": body,
    }


def create_paper(
    client, items=None, *, title="组卷验证试卷", subject="科学", description="原始试卷说明"
):
    payload = {"title": title, "subject": subject, "description": description}
    if items is not None:
        payload["items"] = items
    response = request_write(client, "POST", "/teacher/papers", payload)
    assert response.status_code == 201, response.text
    assert_contract(response, "PaperSaveResult")
    return response.json()


def save_body(paper, *, items=None, **changes):
    body = {
        "title": paper["title"],
        "subject": paper["subject"],
        "description": paper["description"],
        "gradeLevel": paper.get("gradeLevel"),
        "items": deepcopy(paper["items"] if items is None else items),
        "expectedUpdatedAt": paper["updatedAt"],
    }
    result = {**body, **changes}
    for item in result["items"]:
        item["content"] = writable(item["content"])
        item.pop("explanationFromQuestion", None)
    return result


def delete_paper(client, paper_id, expected_updated_at):
    return client.delete(
        API + f"/teacher/papers/{paper_id}",
        params={"expectedUpdatedAt": expected_updated_at},
        headers=headers(bootstrap(client)["csrfToken"]),
    )


def paper_snapshot(database, paper_id):
    return {
        "paper": snapshot_rows(database, "SELECT * FROM public.papers WHERE id=%s", (paper_id,)),
        "items": snapshot_rows(
            database, "SELECT * FROM public.paper_items WHERE paper_id=%s ORDER BY id", (paper_id,)
        ),
    }


def publish_paper_history(database, records, paper, *, submitted=True):
    task, recipient = uuid4(), uuid4()
    with database.connect() as connection:
        connection.execute("UPDATE public.papers SET status='locked' WHERE id=%s", (paper["id"],))
        connection.execute(
            "INSERT INTO public.tasks(id,paper_id,title,published_by) VALUES(%s,%s,'组卷历史保护',%s)",
            (task, paper["id"], records["teacher_a"]),
        )
        connection.execute(
            "INSERT INTO public.task_students(id,task_id,student_id,student_name_snapshot,student_number_snapshot,class_id,class_name_snapshot,school_year_snapshot,grade_level_snapshot) VALUES(%s,%s,%s,'验证学生','FIXTURE-001',%s,'验证一班','2026-2027',5)",
            (recipient, task, records["student"], records["class_a"]),
        )
        connection.execute(
            "UPDATE public.task_students SET status='draft',started_at=clock_timestamp() WHERE id=%s",
            (recipient,),
        )
        for item in paper["items"]:
            kind = item["content"]["questionType"]
            answer = {
                "single": "A",
                "multiple": ["A", "B"],
                "judge": "true",
                "blank": ["原答案"] * item["content"]["blankCount"],
                "essay": "已经保存的原始试卷答案",
            }[kind]
            connection.execute(
                "INSERT INTO public.answer_records(task_student_id,paper_item_id,answer_content) VALUES(%s,%s,%s)",
                (recipient, item["paperItemId"], Jsonb(answer)),
            )
        if submitted:
            connection.execute(
                "UPDATE public.task_students SET status='submitted',submitted_at=clock_timestamp(),submission_source='student' WHERE id=%s",
                (recipient,),
            )
    return {"task": task, "recipient": recipient}


def history_rows(database):
    return {
        table: snapshot_rows(database, f"SELECT * FROM public.{table} ORDER BY id")
        for table in ("tasks", "task_students", "answer_records")
    }
