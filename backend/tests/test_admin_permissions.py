"""Step 1 permission matrix: shared bank, administrator reads, and unchanged writes."""

from dataclasses import replace
from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import create_app

from .knowledge_support import POINT_A
from .paper_support import create_paper, new_item, save_body
from .question_support import create_question, image_bytes, question_payload, uploaded_image
from .roster_support import request_write
from .support import ORIGIN, PASSWORD
from .task_support import publish_ok
from .test_foundation_api import API, assert_error, bootstrap, headers, login
from .test_knowledge import patch_node
from .test_pi_auth import PI, pi_login
from .test_question_drafts import create_draft


def test_shared_bank_is_readable_and_only_admins_can_write(client, settings, records):
    login(client)
    private = uploaded_image(client)
    payload = question_payload()
    payload["content"]["stem"] = [
        {"type": "text", "text": "共享题干"},
        {"type": "image", "mediaId": private["mediaId"], "alt": "共享图"},
    ]
    created = create_question(client, payload)
    draft = create_draft(client)
    archived = create_question(client)
    assert (
        request_write(
            client,
            "PATCH",
            f"/teacher/questions/{archived['id']}/status",
            {"status": "archived", "expectedUpdatedAt": archived["updatedAt"]},
        ).status_code
        == 200
    )

    client.cookies.clear()
    login(client, "fixture.teacher.b")
    listed = client.get(API + "/teacher/questions").json()
    assert listed["permissions"]["canEdit"] is False
    assert created["id"] in {row["id"] for row in listed["items"]}
    assert client.get(API + f"/teacher/questions/{created['id']}").json()["allowedActions"] == ["read"]
    assert client.get(API + "/teacher/questions", params={"status": "draft"}).json()["total"] == 0
    assert client.get(API + "/teacher/questions", params={"status": "archived"}).json()["total"] >= 1
    assert_error(client.get(API + f"/teacher/questions/{draft['id']}"), 404, "RESOURCE_NOT_FOUND")
    assert client.get(private["contentUrl"]).status_code == 200
    for method, path, body in [
        ("POST", "/teacher/questions", question_payload()),
        (
            "PUT",
            f"/teacher/questions/{created['id']}",
            {**question_payload(), "expectedUpdatedAt": created["updatedAt"]},
        ),
        (
            "PATCH",
            f"/teacher/questions/{created['id']}/status",
            {"status": "archived", "expectedUpdatedAt": created["updatedAt"]},
        ),
    ]:
        assert_error(request_write(client, method, path, body), 403, "FORBIDDEN")
    assert_error(
        client.delete(
            API + f"/teacher/questions/{draft['id']}",
            params={"expectedUpdatedAt": draft["updatedAt"]},
            headers=headers(bootstrap(client)["csrfToken"]),
        ),
        403,
        "FORBIDDEN",
    )
    assert_error(client.get(API + "/teacher/question-import-jobs"), 403, "FORBIDDEN")
    assert_error(patch_node(client, POINT_A, name="普通老师不能改知识点"), 403, "FORBIDDEN")
    own_upload = uploaded_image(client, image_bytes(color=(7, 8, 9)))
    assert client.get(own_upload["contentUrl"]).status_code == 200

    with TestClient(create_app(replace(settings, recognition_archived=False)), base_url=ORIGIN) as opened:
        login(opened, "fixture.teacher.b")
        assert_error(opened.get(API + "/teacher/question-recognitions"), 403, "FORBIDDEN")
        opened.cookies.clear()
        login(opened)
        assert opened.get(API + "/teacher/question-recognitions").status_code == 200

    client.cookies.clear()
    login(client, "fixture.student")
    assert_error(client.get(private["contentUrl"]), 404, "RESOURCE_NOT_FOUND")
    assert_error(client.get(API + "/teacher/questions"), 403, "FORBIDDEN")
    client.cookies.clear()
    pi_login(client)
    assert_error(client.get(API + "/teacher/questions", headers=PI), 403, "FORBIDDEN")
    assert_error(client.get(private["contentUrl"], headers=PI), 404, "RESOURCE_NOT_FOUND")

    client.cookies.clear()
    login(client)
    removed = client.delete(
        API + f"/teacher/questions/{draft['id']}",
        params={"expectedUpdatedAt": draft["updatedAt"]},
        headers=headers(bootstrap(client)["csrfToken"]),
    )
    assert removed.status_code == 200, removed.text
    assert removed.json()["deleted"] is True


def test_second_admin_can_edit_then_loses_the_bank_after_demotion(client, database, settings):
    login(client)
    created = create_question(client)
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.users SET is_admin=true WHERE login_name=%s", ("fixture.teacher.b",)
        )
    with TestClient(create_app(settings), base_url=ORIGIN) as second:
        login(second, "fixture.teacher.b")
        saved = request_write(
            second,
            "PUT",
            f"/teacher/questions/{created['id']}",
            {**question_payload(), "expectedUpdatedAt": created["updatedAt"]},
        )
        assert saved.status_code == 200, saved.text
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.users SET is_admin=false WHERE login_name=%s", ("fixture.teacher.b",)
        )
    with TestClient(create_app(settings), base_url=ORIGIN) as teacher:
        login(teacher, "fixture.teacher.b")
        visible = teacher.get(API + f"/teacher/questions/{created['id']}")
        assert visible.status_code == 200
        assert_error(
            request_write(
                teacher,
                "PUT",
                f"/teacher/questions/{created['id']}",
                {**question_payload(), "expectedUpdatedAt": visible.json()["updatedAt"]},
            ),
            403,
            "FORBIDDEN",
        )


def test_teacher_paper_copy_uses_bank_questions_without_changing_them(client, records):
    login(client)
    source = create_question(client)
    original = source["content"]["stem"]
    client.cookies.clear()
    login(client, "fixture.teacher.b")
    item = new_item(source=source["id"], content=source["content"])
    item["content"]["stem"] = [{"type": "text", "text": "只改试卷副本"}]
    paper = create_paper(client, [item])["paper"]
    assert paper["items"][0]["content"]["stem"] == [{"type": "text", "text": "只改试卷副本"}]
    archived = request_write(
        client,
        "PATCH",
        f"/teacher/questions/{source['id']}/status",
        {"status": "archived", "expectedUpdatedAt": source["updatedAt"]},
    )
    assert_error(archived, 403, "FORBIDDEN")
    client.cookies.clear()
    login(client)
    stored = client.get(API + f"/teacher/questions/{source['id']}").json()
    assert stored["content"]["stem"] == original
    assert (
        request_write(
            client,
            "PATCH",
            f"/teacher/questions/{source['id']}/status",
            {"status": "archived", "expectedUpdatedAt": stored["updatedAt"]},
        ).status_code
        == 200
    )
    client.cookies.clear()
    login(client, "fixture.teacher.b")
    rejected = new_item(source=source["id"], content=stored["content"])
    assert_error(
        request_write(
            client,
            "POST",
            "/teacher/papers",
            {"title": "不能选用已归档题", "subject": "科学", "items": [rejected]},
        ),
        409,
        "STATE_CONFLICT",
    )
    assert client.get(API + f"/teacher/papers/{paper['id']}").status_code == 200
    _ = records


def test_admin_reads_other_teachers_work_without_gaining_writes(client, settings, records):
    with TestClient(create_app(settings), base_url=ORIGIN) as teacher:
        login(teacher, "fixture.teacher.b")
        paper = create_paper(teacher, [new_item()])["paper"]
        task, _body = publish_ok(teacher, paper, [records["class_b"]])
        teacher_token = teacher.cookies.get("qj_session")
    login(client)
    listed = client.get(API + "/teacher/papers", params={"owner": "all"}).json()
    assert paper["id"] in {row["id"] for row in listed["items"]}
    foreign = next(row for row in listed["items"] if row["id"] == paper["id"])
    assert foreign["readOnly"] is True and foreign["createdByName"]
    detail = client.get(API + f"/teacher/papers/{paper['id']}").json()
    assert detail["readOnly"] is True
    assert detail["allowedActions"] == ["read"]
    for method, path, body in [
        ("PUT", f"/teacher/papers/{paper['id']}", save_body(detail)),
        ("POST", f"/teacher/papers/{paper['id']}/copy", {"expectedUpdatedAt": detail["updatedAt"]}),
        (
            "PATCH",
            f"/teacher/papers/{paper['id']}/status",
            {"status": "archived", "expectedUpdatedAt": detail["updatedAt"]},
        ),
    ]:
        assert_error(request_write(client, method, path, body), 404, "RESOURCE_NOT_FOUND")
    task_detail = client.get(API + f"/teacher/tasks/{task['taskId']}").json()
    assert task_detail["readOnly"] is True and task_detail["publishedByName"]
    assert client.get(API + f"/teacher/tasks/{task['taskId']}/collection").status_code == 200
    queue = client.get(API + f"/teacher/tasks/{task['taskId']}/grading-queue").json()
    assert queue["readOnly"] is True
    analysis = client.get(API + f"/teacher/tasks/{task['taskId']}/analysis").json()
    assert analysis["readOnly"] is True
    assert_error(
        client.post(
            API + f"/teacher/tasks/{task['taskId']}/close",
            headers=headers(bootstrap(client)["csrfToken"]),
        ),
        404,
        "RESOURCE_NOT_FOUND",
    )
    assert_error(
        request_write(
            client,
            "PUT",
            f"/teacher/tasks/{task['taskId']}/answers/{uuid4()}/grade",
            {"score": 1, "comment": "", "expectedVersion": 1},
        ),
        404,
        "RESOURCE_NOT_FOUND",
    )
    students = client.get(API + "/teacher/learning/students").json()
    assert records["class_b"] and students["total"] >= 1

    client.cookies.clear()
    login(client, "fixture.teacher.b")
    own_tasks = client.get(API + "/teacher/tasks").json()
    assert task["taskId"] in {row["taskId"] for row in own_tasks["items"]}
    assert all(not row.get("readOnly") for row in own_tasks["items"])
    client.cookies.clear()
    login(client)
    mine = client.get(API + "/teacher/tasks", params={"owner": "mine"}).json()
    assert task["taskId"] not in {row["taskId"] for row in mine["items"]}
    assert teacher_token


def test_teacher_accounts_guard_the_last_admin_and_keep_passwords_out_of_the_audit(
    client, settings, records
):
    login(client, "fixture.teacher.b")
    assert_error(client.get(API + "/admin/teachers"), 403, "FORBIDDEN")
    client.cookies.clear()
    login(client, "fixture.student")
    assert_error(client.get(API + "/admin/teachers"), 403, "FORBIDDEN")
    client.cookies.clear()
    pi_login(client)
    assert_error(client.get(API + "/admin/teachers", headers=PI), 403, "FORBIDDEN")

    client.cookies.clear()
    login(client)
    me = bootstrap(client)["user"]
    assert me["isAdmin"] is True
    secret = "Initial teacher password 2026"
    created = request_write(
        client,
        "POST",
        "/admin/teachers",
        {
            "name": "新任教师",
            "loginName": "new.teacher.one",
            "initialPassword": secret,
            "isAdmin": False,
        },
    )
    assert created.status_code == 201, created.text
    assert secret not in created.text
    account = created.json()
    assert account["isAdmin"] is False
    listed = client.get(API + "/admin/teachers").json()
    existing = next(row for row in listed["items"] if row["id"] == str(records["teacher_b"]))
    assert existing["teachingClassCount"] >= 1
    assert str(records["class_b"]) in {row["id"] for row in existing["teachingClasses"]}
    self_row = next(row for row in listed["items"] if row["id"] == me["id"])
    assert_error(
        request_write(
            client,
            "PATCH",
            f"/admin/teachers/{me['id']}",
            {"status": "disabled", "expectedUpdatedAt": self_row["updatedAt"]},
        ),
        409,
        "STATE_CONFLICT",
    )
    assert_error(
        request_write(
            client,
            "PATCH",
            f"/admin/teachers/{me['id']}",
            {"isAdmin": False, "expectedUpdatedAt": self_row["updatedAt"]},
        ),
        409,
        "STATE_CONFLICT",
    )
    reset_secret = "Replacement teacher password 2026"
    reset = request_write(
        client,
        "POST",
        f"/admin/teachers/{account['id']}/reset-password",
        {"newPassword": reset_secret},
    )
    assert reset.status_code == 200, reset.text
    assert reset_secret not in reset.text
    assert reset.json()["sessionsRevoked"] is True
    audit = client.get(API + "/admin/audit-log")
    assert audit.status_code == 200, audit.text
    assert secret not in audit.text and reset_secret not in audit.text
    assert any(row["action"] == "teacher.reset_password" for row in audit.json()["items"])
    assert all(
        not any("password" in key.lower() for key in row["detail"]) for row in audit.json()["items"]
    )
    with TestClient(create_app(settings), base_url=ORIGIN) as created_teacher:
        logged_in = login(created_teacher, "new.teacher.one", reset_secret)
        assert logged_in["user"]["isAdmin"] is False
    fresh = next(
        row for row in client.get(API + "/admin/teachers", params={"status": "all"}).json()["items"]
        if row["id"] == account["id"]
    )
    disabled = request_write(
        client,
        "PATCH",
        f"/admin/teachers/{account['id']}",
        {"status": "disabled", "expectedUpdatedAt": fresh["updatedAt"]},
    )
    assert disabled.status_code == 200, disabled.text
    with TestClient(create_app(settings), base_url=ORIGIN) as created_teacher:
        anonymous = bootstrap(created_teacher)
        assert_error(
            created_teacher.post(
                API + "/auth/login",
                headers=headers(anonymous["csrfToken"]),
                json={"loginName": "new.teacher.one", "password": reset_secret},
            ),
            401,
            "INVALID_CREDENTIALS",
        )
    _ = PASSWORD
