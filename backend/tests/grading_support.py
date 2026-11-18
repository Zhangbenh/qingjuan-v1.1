"""Real student submissions and grading states in disposable databases only."""

from copy import deepcopy
from datetime import UTC, datetime

from psycopg.types.json import Jsonb

from .paper_support import create_paper, new_item
from .question_support import question_payload, uploaded_image
from .roster_support import request_write, snapshot_rows
from .task_support import add_students, publish_ok
from .test_foundation_api import API, assert_contract, bootstrap, headers, login
from .test_student_tasks import save, start, student_client, submit, versions


def grading_path(task, answer_id=None, suffix=""):
    task_id = task["taskId"] if isinstance(task, dict) else str(task)
    base = f"/teacher/tasks/{task_id}"
    return base + (f"/answers/{answer_id}" if answer_id is not None else "") + suffix


def save_draft(client, task, answer_id, score=None, comment="", version=1):
    return request_write(
        client,
        "PUT",
        grading_path(task, answer_id, "/grading-draft"),
        {"score": score, "comment": comment, "expectedVersion": version},
    )


def confirm_grade(client, task, answer_id, score, comment="", version=1):
    return request_write(
        client,
        "PUT",
        grading_path(task, answer_id, "/grade"),
        {"score": score, "comment": comment, "expectedVersion": version},
    )


def discard_draft(client, task, answer_id, version=1):
    return client.delete(
        API + grading_path(task, answer_id, "/grading-draft"),
        params={"expectedVersion": version},
        headers=headers(bootstrap(client)["csrfToken"]),
    )


def answer_detail(client, task, answer_id):
    response = client.get(API + grading_path(task, answer_id))
    assert response.status_code == 200, response.text
    assert_contract(response, "TeacherAnswer")
    return response.json()


def grading_rows(database, task):
    database.require_disposable()
    students = snapshot_rows(
        database,
        """SELECT s.*,u.login_name FROM public.task_students s
        JOIN public.users u ON u.id=s.student_id WHERE s.task_id=%s
        ORDER BY s.student_number_snapshot,s.id""",
        (task["taskId"],),
    )
    for row in students:
        row.update(
            taskStudentId=str(row["id"]),
            studentId=str(row["student_id"]),
            name=row["student_name_snapshot"],
            classId=str(row["class_id"]),
            loginName=row["login_name"],
        )
        row["answers"] = snapshot_rows(
            database,
            """SELECT a.*,i.sort_order,i.score AS full_score,
            i.question_snapshot FROM public.answer_records a JOIN public.paper_items i ON i.id=a.paper_item_id
            WHERE a.task_student_id=%s ORDER BY i.sort_order,i.id""",
            (row["id"],),
        )
        for answer in row["answers"]:
            answer.update(answerId=str(answer["id"]), paperItemId=str(answer["paper_item_id"]))
        row["answerIds"] = [answer["answerId"] for answer in row["answers"]]
    return students


def prepare_grading(
    client,
    records,
    database,
    settings,
    *,
    extra_students=0,
    with_images=False,
    both=True,
    states=True,
    draft_student_ids=(),
):
    """Return (task, paper, attempts); first two are the original active students.

    Default: two actual submitted five-type papers, objectives graded, subjective
    pending. With >=5 students and states=True the last two are unstarted/draft;
    additional mixed confirmed/draft states are installed through normal guards.
    """
    database.require_disposable()
    if not bootstrap(client)["authenticated"]:
        login(client)
    selected = [records["student"]] + ([records["student_b"]] if both else [])
    classes = [records["class_a"]] + ([records["class_b"]] if both else [])
    for index, classroom in enumerate(classes):
        count = extra_students // len(classes) + (index < extra_students % len(classes))
        selected.extend(
            add_students(database, classroom, count=count, prefix=f"阅卷{index + 1}班样例")
        )
    image = uploaded_image(client) if with_images else None
    items = []
    for order, kind in enumerate(["single", "multiple", "judge", "blank", "essay"], 1):
        content = deepcopy(question_payload(kind)["content"])
        content["stem"] = [{"type": "text", "text": f"阅卷验证第{order}题 · {kind}"}]
        if image and kind == "single":
            block = {"type": "image", "mediaId": image["mediaId"], "alt": "阅卷实验配图"}
            content["stem"].append(block)
            content["options"][0]["content"].append(deepcopy(block))
        items.append(new_item(kind, order=order, score=5, content=content))
    paper = create_paper(client, items, title="真实阅卷五题型25分卷")["paper"]
    task, _ = publish_ok(client, paper, classes, title="真实教师阅卷验证")
    users = {
        row["id"]: row
        for row in snapshot_rows(
            database, "SELECT id,name,login_name FROM public.users WHERE id=ANY(%s)", (selected,)
        )
    }
    mixed = states and len(selected) >= 5
    for index, student_id in enumerate(selected):
        if mixed and index == len(selected) - 2:
            continue
        user = users[student_id]
        with student_client(settings, name=user["login_name"]) as student:
            start(student, task)
            current = {}
            for item, value in zip(
                paper["items"],
                [
                    "A",
                    ["B", "A"],
                    "true",
                    ["温度", "质量"],
                    f"{user['name']}的实验记录：控制水量相同，重复实验并记录。",
                ],
                strict=True,
            ):
                if mixed and index == len(selected) - 1 and item["order"] != 5:
                    continue
                response = save(student, task, item, value)
                assert response.status_code == 201, response.text
                current[item["paperItemId"]] = response.json()["version"]
            if (mixed and index == len(selected) - 1) or student_id in draft_student_ids:
                continue
            response = submit(student, task, versions(paper, current))
            assert response.status_code == 200, response.text
            assert_contract(response, "StudentReceipt")
    attempts = grading_rows(database, task)
    rank = {str(student_id): index for index, student_id in enumerate(selected)}
    attempts.sort(key=lambda row: rank[row["studentId"]])
    if mixed:
        with database.connect() as conn:
            conn.execute("SELECT id FROM public.tasks WHERE id=%s FOR UPDATE", (task["taskId"],))
            conn.execute(
                "SELECT id FROM public.task_students WHERE task_id=%s ORDER BY id FOR UPDATE",
                (task["taskId"],),
            ).fetchall()
            for answer in attempts[2]["answers"]:
                conn.execute(
                    """UPDATE public.answer_records SET score=%s,comment='已确认的浏览器样例',
                    graded_by=%s,graded_at=clock_timestamp(),grading_source='teacher',version=version+1
                    WHERE id=%s""",
                    (0 if answer["sort_order"] == 1 else 5, records["teacher_a"], answer["id"]),
                )
            if len(selected) >= 6:
                conn.execute(
                    """UPDATE public.answer_records SET score=0,comment='部分已阅零分',
                    graded_by=%s,graded_at=clock_timestamp(),grading_source='teacher',version=version+1
                    WHERE id=%s""",
                    (records["teacher_a"], attempts[3]["answers"][3]["id"]),
                )
            draft = {
                "score": None,
                "comment": "尚未确认：请核对实验条件。",
                "author_id": str(records["teacher_a"]),
                "saved_at": datetime.now(UTC).isoformat(),
            }
            conn.execute(
                "UPDATE public.answer_records SET grading_draft=%s,version=version+1 WHERE id=%s",
                (Jsonb(draft), attempts[1]["answers"][4]["id"]),
            )
        attempts = grading_rows(database, task)
        attempts.sort(key=lambda row: rank[row["studentId"]])
    return task, paper, attempts
