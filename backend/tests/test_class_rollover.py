"""School-year rollover: promotion, graduation, history, and undo."""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from psycopg.types.json import Jsonb

from app.modules.classes import rollover as rollover_module

from .roster_support import create_class, read_ok, request_write, snapshot_rows, student_payload
from .test_foundation_api import API, COOKIE, assert_error, bootstrap, headers, login, use_cookie

YEAR = "2031-2032"
NEXT = "2032-2033"
SHANGHAI = ZoneInfo("Asia/Shanghai")


def freeze_rollover(monkeypatch, moment):
    monkeypatch.setattr(rollover_module, "rollover_now", lambda: moment.astimezone(SHANGHAI))


@pytest.fixture(autouse=True)
def inside_rollover_window(monkeypatch):
    freeze_rollover(monkeypatch, datetime(2032, 8, 1, 9, 0, tzinfo=SHANGHAI))


def preview(client):
    response = client.get(API + "/teacher/classes/rollover/preview")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["nothingChanged"] is True
    assert "confirmAllowed" in body
    return body


def confirm(client, token):
    return request_write(client, "POST", "/teacher/classes/rollover", {"previewToken": token})


def undo(client, operation_id):
    csrf = bootstrap(client)["csrfToken"]
    return client.post(
        API + f"/teacher/classes/rollover/operations/{operation_id}/undo",
        headers=headers(csrf),
    )


def operations(client):
    response = client.get(API + "/teacher/classes/rollover/operations")
    assert response.status_code == 200, response.text
    return response.json()


def add_student(client, class_id, suffix, name=None):
    response = request_write(
        client,
        "POST",
        f"/teacher/classes/{class_id}/students",
        student_payload(
            name=name or f"升年级学生{suffix}",
            loginName=f"roll{suffix}",
            identityNumber=f"ROLL-{suffix}",
        ),
    )
    assert response.status_code == 201, response.text
    return response.json()


def disable_student(client, class_id, student):
    response = request_write(
        client,
        "PATCH",
        f"/teacher/classes/{class_id}/students/{student['id']}",
        {"status": "disabled", "expectedUpdatedAt": student["updatedAt"]},
    )
    assert response.status_code == 200, response.text
    return response.json()


def leave_student(client, class_id, student):
    response = request_write(
        client,
        "POST",
        f"/teacher/classes/{class_id}/students/{student['id']}/leave",
        {"sourceMembershipId": student["membershipId"]},
    )
    assert response.status_code == 200, response.text


def open_school(client):
    login(client)
    classes = {
        "501": create_class(client, name="501", year=YEAR, grade=5, number=1),
        "204": create_class(client, name="204", year=YEAR, grade=2, number=4),
        "601": create_class(client, name="601", year=YEAR, grade=6, number=1),
        "odd": create_class(client, name="测试班", year=YEAR, grade=5, number=9),
    }
    students = {
        "a": add_student(client, classes["501"]["id"], "a"),
        "b": add_student(client, classes["501"]["id"], "b"),
        "disabled": add_student(client, classes["501"]["id"], "d"),
        "c": add_student(client, classes["204"]["id"], "c"),
        "g1": add_student(client, classes["601"]["id"], "g1"),
        "g2": add_student(client, classes["601"]["id"], "g2"),
        "left": add_student(client, classes["601"]["id"], "lf"),
        "odd": add_student(client, classes["odd"]["id"], "od"),
    }
    disable_student(client, classes["501"]["id"], students["disabled"])
    leave_student(client, classes["601"]["id"], students["left"])
    return classes, students


def run_rollover(client):
    body = preview(client)
    assert body["blocking"] is False, body["blockingReasons"]
    response = confirm(client, body["previewToken"])
    assert response.status_code == 200, response.text
    return body, response.json()


def class_row(database, class_id):
    return snapshot_rows(database, "SELECT * FROM public.classes WHERE id=%s", (class_id,))[0]


def current_class(database, user_id):
    rows = snapshot_rows(
        database,
        """SELECT c.* FROM public.class_members m
           JOIN public.classes c ON c.id=m.class_id
           WHERE m.user_id=%s AND m.left_at IS NULL AND c.status='active'""",
        (user_id,),
    )
    assert len(rows) == 1
    return rows[0]


def user_row(database, user_id):
    return snapshot_rows(database, "SELECT * FROM public.users WHERE id=%s", (user_id,))[0]


def seed_history(database, classroom, student, title="原班历史任务"):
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
            "INSERT INTO public.papers(id,title,subject,created_by) VALUES(%s,'升年级历史','科学',%s)",
            (paper, classroom["managedBy"]),
        )
        connection.execute(
            "INSERT INTO public.paper_items(id,paper_id,sort_order,score,question_snapshot) "
            "VALUES(%s,%s,1,10,%s)",
            (item, paper, Jsonb(question)),
        )
        connection.execute("UPDATE public.papers SET status='locked' WHERE id=%s", (paper,))
        connection.execute(
            "INSERT INTO public.tasks(id,paper_id,title,published_by) VALUES(%s,%s,%s,%s)",
            (task, paper, title, classroom["managedBy"]),
        )
        connection.execute(
            """INSERT INTO public.task_students(
                 id,task_id,student_id,student_name_snapshot,student_number_snapshot,
                 class_id,class_name_snapshot,school_year_snapshot,grade_level_snapshot)
               VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (
                recipient,
                task,
                student["id"],
                student["name"],
                student["identityNumber"],
                classroom["id"],
                classroom["name"],
                classroom["schoolYear"],
                classroom["gradeLevel"],
            ),
        )
        connection.execute(
            "UPDATE public.task_students SET status='draft',started_at=clock_timestamp() WHERE id=%s",
            (recipient,),
        )
        connection.execute(
            """INSERT INTO public.answer_records(task_student_id,paper_item_id,answer_content)
               VALUES(%s,%s,%s)""",
            (recipient, item, Jsonb("已经保存的原班答案")),
        )
    frozen = snapshot_rows(
        database, "SELECT * FROM public.task_students WHERE id=%s", (recipient,)
    )[0]
    return task, frozen


def analysis(client, task_id, class_id):
    response = client.get(
        API + f"/teacher/tasks/{task_id}/analysis", params={"classId": str(class_id)}
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_preview_counts_and_post_matches_get(client):
    open_school(client)
    body = preview(client)
    posted = request_write(client, "POST", "/teacher/classes/rollover/preview", {})
    assert posted.status_code == 200, posted.text
    assert posted.json()["previewToken"] == body["previewToken"]
    assert body["sourceYear"] == YEAR
    assert body["targetYear"] == NEXT
    assert "尚未写入" in body["note"]
    by_source = {item["sourceName"]: item for item in body["promotions"]}
    assert set(by_source) == {"501", "204"}
    assert by_source["501"]["studentCount"] == 3
    assert by_source["501"]["movingCount"] == 2
    assert by_source["501"]["targetName"] == "601"
    assert by_source["501"]["targetAction"] == "create"
    assert by_source["501"]["targetGradeLevel"] == 6
    assert by_source["501"]["targetClassNumber"] == 1
    assert by_source["204"]["movingCount"] == 1
    assert by_source["204"]["targetName"] == "304"
    assert by_source["204"]["targetClassNumber"] == 4
    graduation = body["graduations"]
    assert len(graduation) == 1
    assert graduation[0]["sourceName"] == "601"
    assert graduation[0]["studentCount"] == 2
    assert graduation[0]["disableCount"] == 2
    kinds = {item["kind"] for item in body["exceptions"]}
    assert {"odd_class", "disabled_student", "already_left"} <= kinds
    assert any(item["className"] == "测试班" for item in body["exceptions"])
    assert body["summary"] == {
        "promotedClasses": 2,
        "graduatedClasses": 1,
        "createdClasses": 2,
        "reusedClasses": 0,
        "archivedClasses": 3,
        "movingStudents": 3,
        "membershipsEnded": 6,
        "accountsDisabled": 2,
        "skipped": len(body["exceptions"]),
    }
    assert class_row_count(client) == 4


def class_row_count(client):
    """Preview must not archive anything."""
    response = client.get(
        API + "/teacher/classes", params={"schoolYear": YEAR, "status": "active", "pageSize": 100}
    )
    assert response.status_code == 200, response.text
    return response.json()["total"]


def test_preview_does_not_write_before_confirm(client, database):
    open_school(client)
    before = snapshot_rows(database, "SELECT id,status FROM public.classes ORDER BY id")
    preview(client)
    assert snapshot_rows(database, "SELECT id,status FROM public.classes ORDER BY id") == before


def test_promotion_keeps_accounts_and_old_class_analysis(client, database, records):
    classes, students = open_school(client)
    detail = client.get(API + f"/teacher/classes/{classes['204']['id']}")
    assigned = request_write(
        client,
        "PUT",
        f"/teacher/classes/{classes['204']['id']}/teachers",
        {
            "teachers": [{"teacherId": str(records["teacher_b"]), "subject": "科学"}],
            "expectedUpdatedAt": detail.json()["updatedAt"],
        },
    )
    assert assigned.status_code == 200, assigned.text
    task, frozen = seed_history(database, classes["501"], students["a"])
    before = analysis(client, task, classes["501"]["id"])
    assert before["stats"]["expected"] == 1
    assert before["stats"]["submitted"] == 0
    passwords = {
        key: user_row(database, students[key]["id"])["password_hash"] for key in ("a", "b", "c")
    }
    logins = {key: user_row(database, students[key]["id"])["login_name"] for key in ("a", "b", "c")}
    _, result = run_rollover(client)
    assert result["nothingChanged"] is False
    assert result["summary"]["movingStudents"] == 3
    for key in ("a", "b"):
        moved = current_class(database, students[key]["id"])
        assert str(moved["id"]) != classes["501"]["id"]
        assert moved["name"] == "601"
        assert moved["school_year"] == NEXT
        assert moved["grade_level"] == 6
        assert moved["class_number"] == 1
        account = user_row(database, students[key]["id"])
        assert account["status"] == "active"
        assert account["password_hash"] == passwords[key]
        assert account["login_name"] == logins[key]
    moved_c = current_class(database, students["c"]["id"])
    assert (moved_c["name"], moved_c["grade_level"], moved_c["class_number"]) == ("304", 3, 4)
    assert user_row(database, students["c"]["id"])["password_hash"] == passwords["c"]
    disabled = user_row(database, students["disabled"]["id"])
    assert disabled["status"] == "disabled"
    assert (
        snapshot_rows(
            database,
            """SELECT c.id FROM public.class_members m
               JOIN public.classes c ON c.id=m.class_id
               WHERE m.user_id=%s AND m.left_at IS NULL""",
            (students["disabled"]["id"],),
        )
        == []
    )
    new_class = snapshot_rows(
        database,
        "SELECT id FROM public.classes WHERE school_year=%s AND name='304'",
        (NEXT,),
    )[0]
    teachers = snapshot_rows(
        database,
        """SELECT m.id FROM public.class_members m
           JOIN public.users u ON u.id=m.user_id
           WHERE m.class_id=%s AND m.left_at IS NULL AND u.role='teacher'""",
        (new_class["id"],),
    )
    assert teachers == []
    assert class_row(database, classes["204"]["id"])["status"] == "archived"
    kept = snapshot_rows(
        database,
        """SELECT m.id FROM public.class_members m
           JOIN public.users u ON u.id=m.user_id
           WHERE m.class_id=%s AND m.left_at IS NULL AND u.role='teacher'""",
        (classes["204"]["id"],),
    )
    assert len(kept) == 1
    after_row = snapshot_rows(
        database, "SELECT * FROM public.task_students WHERE id=%s", (frozen["id"],)
    )[0]
    assert after_row == frozen
    assert str(after_row["class_id"]) == classes["501"]["id"]
    assert after_row["class_name_snapshot"] == "501"
    assert after_row["school_year_snapshot"] == YEAR
    assert after_row["grade_level_snapshot"] == 5
    after = analysis(client, task, classes["501"]["id"])
    assert {key: value for key, value in after["stats"].items()} == before["stats"]
    results = client.get(
        API + f"/teacher/tasks/{task}/results", params={"classId": str(classes["501"]["id"])}
    )
    assert results.status_code == 200, results.text
    assert results.json()["items"][0]["student"]["className"] == "501"
    assert results.json()["items"][0]["student"]["schoolYear"] == YEAR
    odd = class_row(database, classes["odd"]["id"])
    assert odd["status"] == "active"
    assert str(current_class(database, students["odd"]["id"])["id"]) == classes["odd"]["id"]


def test_grade_six_graduation_disables_accounts_and_archives_class(client, database):
    classes, students = open_school(client)
    before = {key: user_row(database, students[key]["id"])["password_hash"] for key in ("g1", "g2")}
    run_rollover(client)
    archived = class_row(database, classes["601"]["id"])
    assert archived["status"] == "archived"
    for key in ("g1", "g2"):
        account = user_row(database, students[key]["id"])
        assert account["status"] == "disabled"
        assert account["password_hash"] == before[key]
        assert account["login_name"] == students[key]["loginName"]
        assert (
            snapshot_rows(
                database,
                "SELECT id FROM public.class_members WHERE user_id=%s AND left_at IS NULL",
                (students[key]["id"],),
            )
            == []
        )
    sessions = snapshot_rows(
        database,
        "SELECT id FROM auth.sessions WHERE user_id=%s AND revoked_at IS NULL",
        (students["g1"]["id"],),
    )
    assert sessions == []


def test_existing_target_class_is_reused_without_copying_teachers(client, database, records):
    login(client)
    source = create_class(client, name="501", year=YEAR, grade=5, number=1)
    target = create_class(client, name="已有六一", year=NEXT, grade=6, number=1)
    student = add_student(client, source["id"], "reuse")
    detail = client.get(API + f"/teacher/classes/{source['id']}")
    assigned = request_write(
        client,
        "PUT",
        f"/teacher/classes/{source['id']}/teachers",
        {
            "teachers": [{"teacherId": str(records["teacher_a"]), "subject": "科学"}],
            "expectedUpdatedAt": detail.json()["updatedAt"],
        },
    )
    assert assigned.status_code == 200, assigned.text
    body = preview(client)
    match = next(item for item in body["promotions"] if item["sourceName"] == "501")
    assert match["targetAction"] == "reuse"
    assert match["targetClassId"] == target["id"]
    assert match["targetName"] == "已有六一"
    assert body["summary"]["createdClasses"] == 0
    assert body["summary"]["reusedClasses"] == 1
    response = confirm(client, body["previewToken"])
    assert response.status_code == 200, response.text
    assert str(current_class(database, student["id"])["id"]) == target["id"]
    found = snapshot_rows(
        database,
        "SELECT id FROM public.classes WHERE school_year=%s AND grade_level=6 AND class_number=1",
        (NEXT,),
    )
    assert [str(row["id"]) for row in found] == [target["id"]]
    copied = snapshot_rows(
        database,
        """SELECT m.user_id FROM public.class_members m
           JOIN public.users u ON u.id=m.user_id
           WHERE m.class_id=%s AND m.left_at IS NULL AND u.role='teacher'""",
        (target["id"],),
    )
    assert copied == []


def test_same_token_and_same_year_cannot_run_twice(client, database):
    login(client)
    graduating = create_class(client, name="601", year=YEAR, grade=6, number=1)
    odd = create_class(client, name="测试班", year=YEAR, grade=5, number=9)
    student = add_student(client, graduating["id"], "once")
    add_student(client, odd["id"], "stay")
    body = preview(client)
    first = confirm(client, body["previewToken"])
    assert first.status_code == 200, first.text
    stale = confirm(client, body["previewToken"])
    assert_error(stale, 409, "UPDATE_CONFLICT")
    assert "重新预览" in stale.json()["error"]["fieldErrors"][0]["message"]
    again = preview(client)
    assert again["sourceYear"] == YEAR
    assert again["blocking"] is True
    assert any("尚未撤回" in reason for reason in again["blockingReasons"])
    refused = confirm(client, again["previewToken"])
    assert_error(refused, 409, "STATE_CONFLICT")
    assert class_row(database, graduating["id"])["status"] == "archived"
    assert user_row(database, student["id"])["status"] == "disabled"
    assert class_row(database, odd["id"])["status"] == "active"


def test_stale_preview_is_refused_without_writes(client, database):
    classes, students = open_school(client)
    body = preview(client)
    fresh = client.get(
        API + f"/teacher/classes/{classes['501']['id']}/students/{students['a']['id']}"
    )
    assert fresh.status_code == 200, fresh.text
    renamed = request_write(
        client,
        "PATCH",
        f"/teacher/classes/{classes['501']['id']}/students/{students['a']['id']}",
        {"name": "改名后再预览", "expectedUpdatedAt": fresh.json()["updatedAt"]},
    )
    assert renamed.status_code == 200, renamed.text
    refused = confirm(client, body["previewToken"])
    assert_error(refused, 409, "UPDATE_CONFLICT")
    assert class_row(database, classes["501"]["id"])["status"] == "active"
    assert str(current_class(database, students["a"]["id"])["id"]) == classes["501"]["id"]
    assert (
        snapshot_rows(
            database, "SELECT id FROM public.admin_audit_log WHERE action='class.rollover'"
        )
        == []
    )


def test_undo_restores_promotions_and_graduates(client, database):
    classes, students = open_school(client)
    _, result = run_rollover(client)
    listed = operations(client)
    assert listed["total"] == 1
    item = listed["items"][0]
    assert item["status"] == "applied"
    assert item["undo"]["allowed"] is True
    assert item["undo"]["reason"] is None
    restored = undo(client, result["operationId"])
    assert restored.status_code == 200, restored.text
    for key, name, grade, number in (
        ("a", "501", 5, 1),
        ("b", "501", 5, 1),
        ("c", "204", 2, 4),
    ):
        home = current_class(database, students[key]["id"])
        assert str(home["id"]) == classes[name]["id"]
        assert (home["name"], home["grade_level"], home["class_number"]) == (name, grade, number)
        assert user_row(database, students[key]["id"])["status"] == "active"
    for key in ("g1", "g2"):
        assert user_row(database, students[key]["id"])["status"] == "active"
        assert str(current_class(database, students[key]["id"])["id"]) == classes["601"]["id"]
    assert user_row(database, students["disabled"]["id"])["status"] == "disabled"
    assert class_row(database, classes["501"]["id"])["status"] == "active"
    assert class_row(database, classes["601"]["id"])["status"] == "active"
    assert (
        snapshot_rows(
            database,
            "SELECT id FROM public.classes WHERE school_year=%s AND name IN ('601','304')",
            (NEXT,),
        )
        == []
    )
    again = operations(client)
    assert again["items"][0]["status"] == "undone"
    assert again["items"][0]["undo"]["allowed"] is False
    assert "已经撤回" in again["items"][0]["undo"]["reason"]
    repeat = undo(client, result["operationId"])
    assert_error(repeat, 409, "STATE_CONFLICT")


def test_undo_is_blocked_when_the_new_class_receives_a_task(client, database, records):
    open_school(client)
    _, result = run_rollover(client)
    created = snapshot_rows(
        database,
        "SELECT id FROM public.classes WHERE school_year=%s AND name='304'",
        (NEXT,),
    )[0]
    paper, item, task, recipient = [uuid4() for _ in range(4)]
    question = {
        "question_type": "essay",
        "subject": "科学",
        "stem": [{"type": "text", "text": "新班题目。"}],
        "options": [],
        "blank_count": 0,
        "reference_answer": "答案",
        "rubric": "说明",
        "knowledge_tags": ["观察"],
    }
    with database.connect() as connection:
        connection.execute(
            "INSERT INTO public.papers(id,title,subject,created_by) VALUES(%s,'新班任务','科学',%s)",
            (paper, records["teacher_a"]),
        )
        connection.execute(
            "INSERT INTO public.paper_items(id,paper_id,sort_order,score,question_snapshot) VALUES(%s,%s,1,10,%s)",
            (item, paper, Jsonb(question)),
        )
        connection.execute("UPDATE public.papers SET status='locked' WHERE id=%s", (paper,))
        connection.execute(
            "INSERT INTO public.tasks(id,paper_id,title,published_by) VALUES(%s,%s,'新班已发布',%s)",
            (task, paper, records["teacher_a"]),
        )
        connection.execute(
            """INSERT INTO public.task_students(
                 id,task_id,student_id,student_name_snapshot,student_number_snapshot,
                 class_id,class_name_snapshot,school_year_snapshot,grade_level_snapshot)
               SELECT %s,%s,u.id,u.name,u.identity_number,%s,'304',%s,3
               FROM public.users u WHERE u.login_name='rollc'""",
            (recipient, task, created["id"], NEXT),
        )
    listed = operations(client)
    assert listed["items"][0]["undo"]["allowed"] is False
    assert "新班已有任务" in listed["items"][0]["undo"]["reason"]
    refused = undo(client, result["operationId"])
    assert_error(refused, 409, "STATE_CONFLICT")
    assert "新班已有任务" in refused.json()["error"]["fieldErrors"][0]["message"]
    assert class_row(database, created["id"])["status"] == "active"


def test_undo_is_blocked_after_thirty_days(client, database):
    open_school(client)
    _, result = run_rollover(client)
    with database.connect() as connection:
        connection.execute(
            """UPDATE public.admin_audit_log
               SET created_at=clock_timestamp() - interval '31 days'
               WHERE id=%s""",
            (result["operationId"],),
        )
    listed = operations(client)
    assert listed["items"][0]["undo"]["allowed"] is False
    assert "30天" in listed["items"][0]["undo"]["reason"]
    refused = undo(client, result["operationId"])
    assert_error(refused, 409, "STATE_CONFLICT")
    assert "30天" in refused.json()["error"]["fieldErrors"][0]["message"]


def test_undo_is_blocked_after_a_later_class_edit(client, database):
    open_school(client)
    _, result = run_rollover(client)
    created = snapshot_rows(
        database,
        "SELECT id FROM public.classes WHERE school_year=%s AND name='601'",
        (NEXT,),
    )[0]
    detail = client.get(API + f"/teacher/classes/{created['id']}")
    renamed = request_write(
        client,
        "PATCH",
        f"/teacher/classes/{created['id']}",
        {"name": "六一已改名", "expectedUpdatedAt": detail.json()["updatedAt"]},
    )
    assert renamed.status_code == 200, renamed.text
    listed = operations(client)
    assert listed["items"][0]["undo"]["allowed"] is False
    assert "名单或班级变更" in listed["items"][0]["undo"]["reason"]
    refused = undo(client, result["operationId"])
    assert_error(refused, 409, "STATE_CONFLICT")
    assert class_row(database, created["id"])["name"] == "六一已改名"


def test_non_admin_cannot_preview_confirm_list_or_undo(client):
    login(client, "fixture.teacher.b")
    assert_error(client.get(API + "/teacher/classes/rollover/preview"), 403, "FORBIDDEN")
    assert_error(
        request_write(client, "POST", "/teacher/classes/rollover/preview", {}), 403, "FORBIDDEN"
    )
    assert_error(
        request_write(
            client,
            "POST",
            "/teacher/classes/rollover",
            {"previewToken": "a" * 64},
        ),
        403,
        "FORBIDDEN",
    )
    assert_error(client.get(API + "/teacher/classes/rollover/operations"), 403, "FORBIDDEN")
    assert_error(undo(client, uuid4()), 403, "FORBIDDEN")


def test_archived_target_blocks_the_whole_rollover(client, database):
    login(client)
    source = create_class(client, name="501", year=YEAR, grade=5, number=1)
    archived = create_class(client, name="601", year=NEXT, grade=6, number=1)
    student = add_student(client, source["id"], "block")
    detail = client.get(API + f"/teacher/classes/{archived['id']}")
    # Empty the future class before archiving: it has no students.
    archived_response = request_write(
        client,
        "PATCH",
        f"/teacher/classes/{archived['id']}/status",
        {"status": "archived", "expectedUpdatedAt": detail.json()["updatedAt"]},
    )
    assert archived_response.status_code == 200, archived_response.text
    body = preview(client)
    assert body["blocking"] is True
    assert any("已归档" in reason for reason in body["blockingReasons"])
    refused = confirm(client, body["previewToken"])
    assert_error(refused, 409, "STATE_CONFLICT")
    assert str(current_class(database, student["id"])["id"]) == source["id"]


def test_open_tasks_warn_but_rollover_leaves_task_rows_unchanged(client, database):
    classes, students = open_school(client)
    task_a, recipient_a = seed_history(database, classes["501"], students["a"], "五年级未交")
    task_g, recipient_g = seed_history(database, classes["601"], students["g1"], "六年级未交")
    closed, _ = seed_history(database, classes["501"], students["b"], "已结束任务")
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.tasks SET status='closed', closed_at=clock_timestamp() WHERE id=%s",
            (closed,),
        )
    answer = snapshot_rows(
        database,
        "SELECT paper_item_id, version FROM public.answer_records WHERE task_student_id=%s",
        (recipient_a["id"],),
    )[0]
    before_recipients = snapshot_rows(database, "SELECT * FROM public.task_students ORDER BY id")
    before_answers = snapshot_rows(database, "SELECT * FROM public.answer_records ORDER BY id")
    teacher = client.cookies.get(COOKIE)
    client.cookies.clear()
    login(client, "rolla", "Roster initial password 2026!")
    promoted = client.cookies.get(COOKIE)
    client.cookies.clear()
    login(client, "rollg1", "Roster initial password 2026!")
    graduated = client.cookies.get(COOKIE)
    use_cookie(client, teacher)
    body = preview(client)
    assert body["blocking"] is False
    warnings = {item["className"]: item for item in body["taskWarnings"]}
    assert set(warnings) == {"501", "601"}
    assert warnings["501"]["kind"] == "open_tasks"
    assert warnings["501"]["openTaskCount"] == 1
    assert warnings["501"]["tasks"] == [
        {"taskId": str(task_a), "title": "五年级未交", "unsubmittedCount": 1}
    ]
    assert "还有 1 个未结束的任务" in warnings["501"]["message"]
    assert "仍可完成" in warnings["501"]["message"]
    assert "已结束任务" not in warnings["501"]["message"]
    assert warnings["601"]["kind"] == "graduate_open_tasks"
    assert warnings["601"]["tasks"][0]["taskId"] == str(task_g)
    assert "还有 1 个未结束的任务" in warnings["601"]["message"]
    assert "停用" in warnings["601"]["message"]
    assert "不能再完成" in warnings["601"]["message"]
    run_rollover(client)
    assert (
        snapshot_rows(database, "SELECT * FROM public.task_students ORDER BY id")
        == before_recipients
    )
    assert (
        snapshot_rows(database, "SELECT * FROM public.answer_records ORDER BY id") == before_answers
    )
    assert class_row(database, classes["501"]["id"])["status"] == "archived"
    assert class_row(database, classes["601"]["id"])["status"] == "archived"
    kept = snapshot_rows(
        database, "SELECT * FROM public.task_students WHERE id=%s", (recipient_a["id"],)
    )[0]
    assert str(kept["class_id"]) == classes["501"]["id"]
    assert kept["class_name_snapshot"] == "501"
    assert kept["school_year_snapshot"] == YEAR
    assert kept["grade_level_snapshot"] == 5
    use_cookie(client, promoted)
    submitted = client.post(
        API + f"/student/tasks/{task_a}/submit",
        headers=headers(bootstrap(client)["csrfToken"]),
        json={
            "answerVersions": [
                {"paperItemId": str(answer["paper_item_id"]), "version": answer["version"]}
            ]
        },
    )
    assert submitted.status_code == 200, submitted.text
    finished = snapshot_rows(
        database, "SELECT * FROM public.task_students WHERE id=%s", (recipient_a["id"],)
    )[0]
    assert finished["status"] == "submitted"
    assert str(finished["class_id"]) == classes["501"]["id"]
    assert finished["class_name_snapshot"] == "501"
    use_cookie(client, graduated)
    assert_error(client.get(API + f"/student/tasks/{task_g}"), 403, "ACCOUNT_DISABLED")
    untouched = snapshot_rows(
        database,
        "SELECT status, class_name_snapshot FROM public.task_students WHERE id=%s",
        (recipient_g["id"],),
    )[0]
    assert untouched["status"] == "draft"
    assert untouched["class_name_snapshot"] == "601"


def test_class_name_style_accepts_optional_ban_and_surrounding_space():
    assert rollover_module._name_style("501", 5, 1) == "plain"
    assert rollover_module._name_style(" 501 ", 5, 1) == "plain"
    assert rollover_module._name_style("501班", 5, 1) == "ban"
    assert rollover_module._name_style(" 501班 ", 5, 1) == "ban"
    assert rollover_module._name_style("测试班", 5, 9) is None
    assert rollover_module._styled_name("ban", 6, 1) == "601班"
    assert rollover_module._styled_name("plain", 3, 4) == "304"


def _audit_count(database):
    return snapshot_rows(
        database, "SELECT id FROM public.admin_audit_log WHERE action='class.rollover'"
    )


def test_ban_suffix_keeps_style_on_promotion_and_graduation(client, database):
    login(client)
    classes = {
        "501": create_class(client, name="501班", year=YEAR, grade=5, number=1),
        "204": create_class(client, name="204班", year=YEAR, grade=2, number=4),
        "601": create_class(client, name="601班", year=YEAR, grade=6, number=1),
        "odd": create_class(client, name="测试班", year=YEAR, grade=5, number=9),
    }
    students = {
        "a": add_student(client, classes["501"]["id"], "ban-a", "甲"),
        "c": add_student(client, classes["204"]["id"], "ban-c", "丙"),
        "g": add_student(client, classes["601"]["id"], "ban-g", "毕业甲"),
    }
    body = preview(client)
    assert body["confirmAllowed"] is True
    assert body["confirmBlockReason"] is None
    by_source = {item["sourceName"]: item for item in body["promotions"]}
    assert by_source["501班"]["targetName"] == "601班"
    assert by_source["501班"]["targetAction"] == "create"
    assert by_source["204班"]["targetName"] == "304班"
    assert body["graduations"][0]["sourceName"] == "601班"
    odd = next(item for item in body["exceptions"] if item["className"] == "测试班")
    assert "应为509或509班" in odd["reason"]
    response = confirm(client, body["previewToken"])
    assert response.status_code == 200, response.text
    assert current_class(database, students["a"]["id"])["name"] == "601班"
    assert current_class(database, students["c"]["id"])["name"] == "304班"
    assert class_row(database, classes["601"]["id"])["status"] == "archived"
    assert user_row(database, students["g"]["id"])["status"] == "disabled"
    assert class_row(database, classes["odd"]["id"])["status"] == "active"


def test_reuse_matches_either_class_name_style(client, database):
    login(client)
    source_ban = create_class(client, name="501班", year=YEAR, grade=5, number=1)
    source_plain = create_class(client, name="204", year=YEAR, grade=2, number=4)
    graduating = create_class(client, name="602班", year=YEAR, grade=6, number=2)
    target_plain = create_class(client, name="601", year=NEXT, grade=6, number=1)
    target_ban = create_class(client, name="304班", year=NEXT, grade=3, number=4)
    promoted = add_student(client, source_ban["id"], "mix-a", "升班")
    plain = add_student(client, source_plain["id"], "mix-c", "裸名")
    graduate = add_student(client, graduating["id"], "mix-g", "毕业")
    body = preview(client)
    by_source = {item["sourceName"]: item for item in body["promotions"]}
    assert by_source["501班"]["targetAction"] == "reuse"
    assert by_source["501班"]["targetName"] == "601"
    assert by_source["501班"]["targetClassId"] == target_plain["id"]
    assert by_source["204"]["targetAction"] == "reuse"
    assert by_source["204"]["targetName"] == "304班"
    assert by_source["204"]["targetClassId"] == target_ban["id"]
    assert body["summary"]["createdClasses"] == 0
    assert body["summary"]["reusedClasses"] == 2
    assert body["graduations"][0]["sourceName"] == "602班"
    response = confirm(client, body["previewToken"])
    assert response.status_code == 200, response.text
    assert str(current_class(database, promoted["id"])["id"]) == target_plain["id"]
    assert str(current_class(database, plain["id"])["id"]) == target_ban["id"]
    assert class_row(database, target_plain["id"])["name"] == "601"
    assert class_row(database, target_ban["id"])["name"] == "304班"
    created = snapshot_rows(
        database,
        "SELECT id FROM public.classes WHERE school_year=%s AND name IN ('601班','304')",
        (NEXT,),
    )
    assert created == []
    assert class_row(database, graduating["id"])["status"] == "archived"
    assert user_row(database, graduate["id"])["status"] == "disabled"


def test_confirm_window_boundaries_and_december(client, database, monkeypatch):
    classes, students = open_school(client)
    outside = [
        datetime(2032, 6, 30, 23, 59, tzinfo=SHANGHAI),
        datetime(2032, 10, 1, 0, 0, tzinfo=SHANGHAI),
        datetime(2032, 12, 17, 8, 0, tzinfo=SHANGHAI),
        datetime(2026, 12, 17, 8, 0, tzinfo=SHANGHAI),
    ]
    for moment in outside:
        freeze_rollover(monkeypatch, moment)
        body = preview(client)
        assert body["confirmAllowed"] is False, moment
        assert body["confirmBlockReason"] == "升年级只能在每年 7 月 1 日至 9 月 30 日确认。"
        refused = confirm(client, body["previewToken"])
        assert_error(refused, 409, "ROLLOVER_OUTSIDE_WINDOW")
        assert "7 月 1 日" in refused.json()["error"]["fieldErrors"][0]["message"]
    assert _audit_count(database) == []
    assert class_row(database, classes["501"]["id"])["status"] == "active"
    assert user_row(database, students["g1"]["id"])["status"] == "active"
    freeze_rollover(monkeypatch, datetime(2032, 6, 30, 16, 0, tzinfo=ZoneInfo("UTC")))
    opened = preview(client)
    assert opened["confirmAllowed"] is True
    assert opened["confirmBlockReason"] is None
    freeze_rollover(monkeypatch, datetime(2032, 7, 1, 0, 0, tzinfo=SHANGHAI))
    allowed = preview(client)
    assert allowed["confirmAllowed"] is True
    started = confirm(client, allowed["previewToken"])
    assert started.status_code == 200, started.text


def test_confirm_is_allowed_on_september_30(client, monkeypatch):
    open_school(client)
    freeze_rollover(monkeypatch, datetime(2032, 9, 30, 23, 59, tzinfo=SHANGHAI))
    body = preview(client)
    assert body["confirmAllowed"] is True
    response = confirm(client, body["previewToken"])
    assert response.status_code == 200, response.text


def test_confirm_refuses_a_year_that_has_not_just_ended(client, database, monkeypatch):
    classes, _students = open_school(client)
    cases = [
        (datetime(2031, 7, 15, 10, 0, tzinfo=SHANGHAI), "2030-2031"),
        (datetime(2033, 7, 15, 10, 0, tzinfo=SHANGHAI), "2032-2033"),
    ]
    for moment, expected in cases:
        freeze_rollover(monkeypatch, moment)
        body = preview(client)
        assert body["confirmAllowed"] is False
        assert expected in body["confirmBlockReason"]
        assert YEAR in body["confirmBlockReason"]
        refused = confirm(client, body["previewToken"])
        assert_error(refused, 409, "ROLLOVER_YEAR_MISMATCH")
        assert expected in refused.json()["error"]["fieldErrors"][0]["message"]
    assert _audit_count(database) == []
    assert class_row(database, classes["501"]["id"])["status"] == "active"


def test_undo_is_allowed_outside_the_confirm_window(client, database, monkeypatch):
    classes, students = open_school(client)
    _, result = run_rollover(client)
    freeze_rollover(monkeypatch, datetime(2032, 12, 17, 15, 0, tzinfo=SHANGHAI))
    body = preview(client)
    assert body["confirmAllowed"] is False
    refused = confirm(client, body["previewToken"])
    assert_error(refused, 409, "ROLLOVER_OUTSIDE_WINDOW")
    restored = undo(client, result["operationId"])
    assert restored.status_code == 200, restored.text
    assert class_row(database, classes["501"]["id"])["status"] == "active"
    assert user_row(database, students["a"]["id"])["status"] == "active"
    assert user_row(database, students["g1"]["id"])["status"] == "active"


def reminder(client):
    return read_ok(client, "/teacher/classes/rollover/reminder", "RolloverReminder")


def audit_total(database):
    return snapshot_rows(database, "SELECT count(*) AS total FROM public.admin_audit_log")[0][
        "total"
    ]


def test_reminder_is_due_until_this_summers_rollover_and_returns_after_undo(client, database):
    open_school(client)
    before = audit_total(database)
    due = reminder(client)
    assert audit_total(database) == before
    assert due == {
        "reminderDue": True,
        "reason": "not_done",
        "text": "今年还没有升年级，建议尽快处理",
        "sourceYear": YEAR,
        "targetYear": NEXT,
        "deadline": "9 月 30 日",
    }
    seen = preview(client)
    assert seen["confirmAllowed"] is True
    assert seen["sourceYear"] == due["sourceYear"]
    assert seen["targetYear"] == due["targetYear"]
    _, result = run_rollover(client)
    done = reminder(client)
    assert done["reminderDue"] is False
    assert done["reason"] == "already_done"
    assert done["text"] is None
    assert done["sourceYear"] == YEAR and done["targetYear"] == NEXT
    assert preview(client)["confirmAllowed"] is False
    restored = undo(client, result["operationId"])
    assert restored.status_code == 200, restored.text
    again = reminder(client)
    assert again["reminderDue"] is True
    assert again["reason"] == "not_done"
    assert again["text"] == "今年还没有升年级，建议尽快处理"
    reopened = preview(client)
    assert reopened["confirmAllowed"] is True
    assert reopened["sourceYear"] == again["sourceYear"]
    assert reopened["targetYear"] == again["targetYear"]


def test_reminder_ignores_another_years_rollover(client, database):
    state = login(client)
    with database.connect() as connection:
        connection.execute(
            """INSERT INTO public.admin_audit_log(actor_id,action,target_type,detail)
               VALUES (%s,'class.rollover','rollover',%s)""",
            (
                state["user"]["id"],
                Jsonb({"sourceYear": "2030-2031", "targetYear": "2031-2032"}),
            ),
        )
    assert reminder(client)["reminderDue"] is True
    with database.connect() as connection:
        connection.execute(
            """INSERT INTO public.admin_audit_log(actor_id,action,target_type,detail)
               VALUES (%s,'class.rollover','rollover',%s)""",
            (
                state["user"]["id"],
                Jsonb({"sourceYear": YEAR, "targetYear": "2033-2034"}),
            ),
        )
    assert reminder(client)["reminderDue"] is True
    with database.connect() as connection:
        matched = connection.execute(
            """INSERT INTO public.admin_audit_log(actor_id,action,target_type,detail)
               VALUES (%s,'class.rollover','rollover',%s) RETURNING id::text AS id""",
            (
                state["user"]["id"],
                Jsonb({"sourceYear": YEAR, "targetYear": NEXT}),
            ),
        ).fetchone()
    done = reminder(client)
    assert done["reminderDue"] is False and done["reason"] == "already_done"
    with database.connect() as connection:
        connection.execute(
            """INSERT INTO public.admin_audit_log(actor_id,action,target_type,detail)
               VALUES (%s,'class.rollover.undo','rollover',%s)""",
            (
                state["user"]["id"],
                Jsonb({"operationId": matched["id"], "sourceYear": YEAR, "targetYear": NEXT}),
            ),
        )
    assert reminder(client)["reminderDue"] is True


@pytest.mark.parametrize(
    ("moment", "due", "reason", "source"),
    [
        (datetime(2032, 6, 30, 23, 59, tzinfo=SHANGHAI), False, "outside_window", YEAR),
        (datetime(2032, 7, 1, 0, 0, tzinfo=SHANGHAI), True, "not_done", YEAR),
        (datetime(2032, 9, 30, 23, 59, tzinfo=SHANGHAI), True, "not_done", YEAR),
        (datetime(2032, 10, 1, 0, 0, tzinfo=SHANGHAI), False, "outside_window", YEAR),
        (datetime(2032, 6, 30, 15, 59, tzinfo=ZoneInfo("UTC")), False, "outside_window", YEAR),
        (datetime(2032, 6, 30, 16, 0, tzinfo=ZoneInfo("UTC")), True, "not_done", YEAR),
        (datetime(2032, 9, 30, 16, 0, tzinfo=ZoneInfo("UTC")), False, "outside_window", YEAR),
        (datetime(2026, 12, 17, 8, 0, tzinfo=SHANGHAI), False, "outside_window", "2025-2026"),
        (datetime(2027, 7, 15, 9, 0, tzinfo=SHANGHAI), True, "not_done", "2026-2027"),
    ],
)
def test_reminder_uses_the_confirm_window_and_calendar_year(
    client, monkeypatch, moment, due, reason, source
):
    login(client)
    freeze_rollover(monkeypatch, moment)
    body = reminder(client)
    assert body["reminderDue"] is due
    assert body["reason"] == reason
    assert body["sourceYear"] == source
    target_start = int(source[:4]) + 1
    assert body["targetYear"] == f"{target_start}-{target_start + 1}"
    assert body["deadline"] == "9 月 30 日"
    if due:
        assert body["text"] == "今年还没有升年级，建议尽快处理"
    else:
        assert body["text"] is None


def test_reminder_window_agrees_with_confirm(client, monkeypatch):
    open_school(client)
    for moment, allowed in (
        (datetime(2032, 6, 30, 23, 59, tzinfo=SHANGHAI), False),
        (datetime(2032, 7, 1, 0, 0, tzinfo=SHANGHAI), True),
        (datetime(2032, 9, 30, 23, 59, tzinfo=SHANGHAI), True),
        (datetime(2032, 10, 1, 0, 0, tzinfo=SHANGHAI), False),
    ):
        freeze_rollover(monkeypatch, moment)
        body = reminder(client)
        seen = preview(client)
        assert body["reminderDue"] is allowed
        assert seen["confirmAllowed"] is allowed
        assert seen["sourceYear"] == body["sourceYear"] == YEAR
        assert seen["targetYear"] == body["targetYear"] == NEXT


def test_non_admin_cannot_read_the_rollover_reminder(client):
    teacher = login(client, "fixture.teacher.b")
    assert "reminderDue" not in teacher and "reminderDue" not in teacher["user"]
    hidden = client.get(API + "/teacher/classes/rollover/reminder")
    assert_error(hidden, 403, "FORBIDDEN")
    assert "reminderDue" not in hidden.text
    client.cookies.clear()
    student = login(client, "fixture.student")
    assert "reminderDue" not in student["user"]
    forbidden = client.get(API + "/teacher/classes/rollover/reminder")
    assert_error(forbidden, 403, "FORBIDDEN")
    assert "reminderDue" not in forbidden.text
    client.cookies.clear()
    bootstrap(client)
    assert_error(client.get(API + "/teacher/classes/rollover/reminder"), 401, "SESSION_REQUIRED")
