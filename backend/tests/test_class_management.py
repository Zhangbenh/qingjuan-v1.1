from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient

from app.main import create_app

from .roster_support import (
    create_class,
    current_membership,
    history_snapshot,
    published_history,
    read_ok,
    request_write,
    snapshot_rows,
    student_payload,
)
from .support import NEW_PASSWORD, ORIGIN
from .test_foundation_api import (
    API,
    COOKIE,
    assert_contract,
    assert_error,
    bootstrap,
    login,
    session_row,
    use_cookie,
)


def test_class_detail_hides_unrelated_classes(client, records):
    login(client)
    own = read_ok(client, f"/teacher/classes/{records['class_a']}", "ClassDetail")
    teaching = read_ok(client, f"/teacher/classes/{records['class_b']}", "ClassDetail")
    private = read_ok(client, f"/teacher/classes/{records['class_private']}", "ClassDetail")
    assert "manageRoster" in own["allowedActions"]
    assert "manageRoster" in teaching["allowedActions"]
    assert "manageRoster" in private["allowedActions"]
    client.cookies.clear()
    login(client, "fixture.teacher.b")
    hidden = client.get(API + f"/teacher/classes/{records['class_private']}")
    missing = client.get(API + f"/teacher/classes/{uuid4()}")
    assert_error(hidden, 404, "RESOURCE_NOT_FOUND")
    assert_error(missing, 404, "RESOURCE_NOT_FOUND")
    assert hidden.json()["error"] == missing.json()["error"]
    visible = read_ok(client, f"/teacher/classes/{records['class_b']}", "ClassDetail")
    assert "manageRoster" not in visible["allowedActions"]
    assert "resetStudentPassword" in visible["allowedActions"]


def test_create_class_does_not_automatically_create_teaching_membership(client, database, records):
    login(client)
    created = create_class(client)
    assert created["managedBy"] == str(records["teacher_a"])
    assert created["studentCount"] == 0
    assert "publish" not in created["allowedActions"]
    assignments = read_ok(
        client, f"/teacher/classes/{created['id']}/teachers", "ClassTeachersResult"
    )
    assert assignments["teachers"] == []
    assert (
        snapshot_rows(
            database, "SELECT id FROM public.class_members WHERE class_id=%s", (created["id"],)
        )
        == []
    )
    duplicate = request_write(
        client,
        "POST",
        "/teacher/classes",
        {
            "name": "不应重复建班",
            "schoolYear": "2026-2027",
            "gradeLevel": 5,
            "classNumber": 20,
        },
    )
    assert_error(duplicate, 409, "DUPLICATE_CLASS")


def test_detail_names_non_teaching_manager_for_other_teacher_without_account_leak(
    client, settings, records
):
    login(client)
    created = create_class(client)
    assigned = request_write(
        client,
        "PUT",
        f"/teacher/classes/{created['id']}/teachers",
        {
            "teachers": [{"teacherId": str(records["teacher_b"]), "subject": "科学"}],
            "expectedUpdatedAt": created["updatedAt"],
        },
    )
    assert assigned.status_code == 200, assigned.text
    assert [row["teacherId"] for row in assigned.json()["teachers"]] == [str(records["teacher_b"])]
    with TestClient(create_app(settings), base_url=ORIGIN) as other_teacher:
        login(other_teacher, "fixture.teacher.b")
        detail = read_ok(other_teacher, f"/teacher/classes/{created['id']}", "ClassDetail")
    assert detail["managedBy"] == str(records["teacher_a"])
    assert detail["managedByName"] == "验证教师甲"
    assert not {"loginName", "passwordHash", "identityNumber", "managerAccount"}.intersection(
        detail
    )


def test_class_name_compare_and_swap_and_identity_immutability(client, records):
    login(client)
    path = f"/teacher/classes/{records['class_a']}"
    before = read_ok(client, path, "ClassDetail")
    noop = request_write(
        client, "PATCH", path, {"name": before["name"], "expectedUpdatedAt": before["updatedAt"]}
    )
    assert noop.status_code == 200
    assert noop.json()["updatedAt"] == before["updatedAt"]
    changed = request_write(
        client, "PATCH", path, {"name": "更新后的验证班", "expectedUpdatedAt": before["updatedAt"]}
    )
    assert changed.status_code == 200, changed.text
    assert_contract(changed, "ClassDetail")
    assert changed.json()["updatedAt"] > before["updatedAt"]
    conflict = request_write(
        client, "PATCH", path, {"name": "旧窗口覆盖", "expectedUpdatedAt": before["updatedAt"]}
    )
    error = assert_error(conflict, 409, "UPDATE_CONFLICT")
    assert error["error"]["currentUpdatedAt"] == changed.json()["updatedAt"]
    immutable = request_write(
        client,
        "PATCH",
        path,
        {
            "schoolYear": "2027-2028",
            "name": "改学年",
            "expectedUpdatedAt": changed.json()["updatedAt"],
        },
    )
    assert_error(immutable, 422, "VALIDATION_ERROR")
    assert read_ok(client, path, "ClassDetail")["name"] == "更新后的验证班"


def test_archive_rejects_current_students_and_archived_class_is_read_only(client, records):
    login(client)
    current = read_ok(client, f"/teacher/classes/{records['class_a']}", "ClassDetail")
    rejected = request_write(
        client,
        "PATCH",
        f"/teacher/classes/{records['class_a']}/status",
        {"status": "archived", "expectedUpdatedAt": current["updatedAt"]},
    )
    assert_error(rejected, 409, "CLASS_HAS_ACTIVE_STUDENTS")
    empty = create_class(client)
    archived = request_write(
        client,
        "PATCH",
        f"/teacher/classes/{empty['id']}/status",
        {"status": "archived", "expectedUpdatedAt": empty["updatedAt"]},
    )
    assert archived.status_code == 200, archived.text
    assert_contract(archived, "ClassDetail")
    assert archived.json()["allowedActions"] == ["read"]
    replay = request_write(
        client,
        "PATCH",
        f"/teacher/classes/{empty['id']}/status",
        {
            "status": "archived",
            "expectedUpdatedAt": archived.json()["updatedAt"],
        },
    )
    assert replay.status_code == 200
    assert replay.json() == archived.json()
    stale_archive = request_write(
        client,
        "PATCH",
        f"/teacher/classes/{empty['id']}/status",
        {
            "status": "archived",
            "expectedUpdatedAt": empty["updatedAt"],
        },
    )
    assert_error(stale_archive, 409, "UPDATE_CONFLICT")
    for method, suffix, body in [
        ("PATCH", "", {"name": "禁止修改", "expectedUpdatedAt": archived.json()["updatedAt"]}),
        ("POST", "/students", student_payload()),
        ("PUT", "/teachers", {"teachers": [], "expectedUpdatedAt": archived.json()["updatedAt"]}),
    ]:
        assert_error(
            request_write(client, method, f"/teacher/classes/{empty['id']}" + suffix, body),
            409,
            "STATE_CONFLICT",
        )


def test_archive_also_rejects_future_unended_student_relation(client, database):
    login(client)
    target = create_class(client)
    student_id = uuid4()
    with database.connect() as connection:
        connection.execute(
            "INSERT INTO public.users(id,name,login_name,password_hash,role,identity_number) VALUES(%s,'未来学生','fixture.future','fixture-only-hash','student','FUTURE-001')",
            (student_id,),
        )
        connection.execute(
            "INSERT INTO public.class_members(class_id,user_id,joined_at) VALUES(%s,%s,%s)",
            (target["id"], student_id, datetime.now(UTC) + timedelta(days=1)),
        )
    before = read_ok(client, f"/teacher/classes/{target['id']}", "ClassDetail")
    assert before["studentCount"] == 0
    assert before["eligibleStudentCount"] == 0
    before_memberships = snapshot_rows(
        database,
        "SELECT * FROM public.class_members WHERE class_id=%s ORDER BY id",
        (target["id"],),
    )
    response = request_write(
        client,
        "PATCH",
        f"/teacher/classes/{target['id']}/status",
        {"status": "archived", "expectedUpdatedAt": target["updatedAt"]},
    )
    assert_error(response, 409, "CLASS_HAS_ACTIVE_STUDENTS")
    assert read_ok(client, f"/teacher/classes/{target['id']}", "ClassDetail") == before
    assert (
        snapshot_rows(
            database,
            "SELECT * FROM public.class_members WHERE class_id=%s ORDER BY id",
            (target["id"],),
        )
        == before_memberships
    )


@pytest.mark.parametrize("action", ["join", "transfer"])
def test_future_unended_relation_rejects_move_without_ending_current_source(
    client, database, records, action
):
    login(client)
    source = read_ok(
        client,
        f"/teacher/classes/{records['class_a']}/students/{records['student']}",
        "StudentDetail",
    )
    target = create_class(
        client,
        year="2027-2028" if action == "join" else "2026-2027",
        grade=6 if action == "join" else 5,
    )
    future_class = (
        target
        if action == "join"
        else create_class(
            client,
            number=21,
            year="2027-2028",
            grade=6,
        )
    )
    with database.connect() as connection:
        connection.execute(
            "INSERT INTO public.class_members(class_id,user_id,joined_at) VALUES(%s,%s,%s)",
            (future_class["id"], records["student"], datetime.now(UTC) + timedelta(days=1)),
        )
    before_memberships = snapshot_rows(
        database,
        "SELECT * FROM public.class_members WHERE user_id=%s ORDER BY id",
        (records["student"],),
    )
    before_classes = snapshot_rows(
        database, "SELECT id,status,updated_at FROM public.classes ORDER BY id"
    )
    if action == "join":
        response = request_write(
            client,
            "POST",
            f"/teacher/classes/{target['id']}/students/join",
            {"studentId": str(records["student"]), "sourceMembershipId": source["membershipId"]},
        )
    else:
        response = request_write(
            client,
            "POST",
            f"/teacher/classes/{records['class_a']}/students/{records['student']}/transfer",
            {"sourceMembershipId": source["membershipId"], "targetClassId": target["id"]},
        )
    assert_error(response, 409, "SCOPE_CONFLICT")
    assert (
        snapshot_rows(
            database,
            "SELECT * FROM public.class_members WHERE user_id=%s ORDER BY id",
            (records["student"],),
        )
        == before_memberships
    )
    assert (
        snapshot_rows(database, "SELECT id,status,updated_at FROM public.classes ORDER BY id")
        == before_classes
    )
    assert (
        read_ok(
            client,
            f"/teacher/classes/{records['class_a']}/students/{records['student']}",
            "StudentDetail",
        )["membershipId"]
        == source["membershipId"]
    )


def test_teaching_diff_preserves_existing_ids_dates_and_ended_history(client, database, records):
    login(client)
    path = f"/teacher/classes/{records['class_a']}/teachers"
    before = read_ok(client, path, "ClassTeachersResult")
    original = before["teachers"][0]
    keep = {"teacherId": original["teacherId"], "subject": original["subject"]}
    same = request_write(
        client, "PUT", path, {"teachers": [keep], "expectedUpdatedAt": before["classUpdatedAt"]}
    )
    assert same.status_code == 200
    assert same.json() == before
    addition = {"teacherId": str(records["teacher_b"]), "subject": "数学"}
    added = request_write(
        client,
        "PUT",
        path,
        {"teachers": [addition, keep], "expectedUpdatedAt": before["classUpdatedAt"]},
    )
    assert added.status_code == 200, added.text
    assert_contract(added, "ClassTeachersResult")
    unchanged = next(
        row for row in added.json()["teachers"] if row["teacherId"] == keep["teacherId"]
    )
    assert unchanged == original
    other = next(
        row for row in added.json()["teachers"] if row["teacherId"] == addition["teacherId"]
    )
    removed = request_write(
        client,
        "PUT",
        path,
        {"teachers": [addition], "expectedUpdatedAt": added.json()["classUpdatedAt"]},
    )
    assert removed.status_code == 200
    assert removed.json()["teachers"] == [other]
    ended = snapshot_rows(
        database,
        "SELECT left_at FROM public.class_members WHERE id=%s",
        (original["membershipId"],),
    )[0]
    assert ended["left_at"] is not None
    restored = request_write(
        client,
        "PUT",
        path,
        {"teachers": [keep, addition], "expectedUpdatedAt": removed.json()["classUpdatedAt"]},
    )
    assert restored.status_code == 200
    new_assignment = next(
        row for row in restored.json()["teachers"] if row["teacherId"] == keep["teacherId"]
    )
    assert new_assignment["membershipId"] != original["membershipId"]
    assert new_assignment["joinedAt"] > original["joinedAt"]
    stale = request_write(
        client, "PUT", path, {"teachers": [], "expectedUpdatedAt": before["classUpdatedAt"]}
    )
    assert_error(stale, 409, "UPDATE_CONFLICT")


def test_teaching_candidates_and_invalid_assignment_never_change_configuration(client, records):
    login(client)
    candidates = read_ok(
        client, f"/teacher/classes/{records['class_a']}/teacher-candidates", "TeacherCandidatePage"
    )
    assert {row["id"] for row in candidates["items"]} == {
        str(records[key]) for key in ["teacher_a", "teacher_b", "teacher_empty"]
    }
    assert all(set(row) == {"id", "name"} for row in candidates["items"])
    path = f"/teacher/classes/{records['class_a']}/teachers"
    before = read_ok(client, path, "ClassTeachersResult")
    wrong_role = request_write(
        client,
        "PUT",
        path,
        {
            "teachers": [{"teacherId": str(records["student"]), "subject": "科学"}],
            "expectedUpdatedAt": before["classUpdatedAt"],
        },
    )
    assert_error(wrong_role, 409, "SCOPE_CONFLICT")
    duplicate = request_write(
        client,
        "PUT",
        path,
        {
            "teachers": [
                {"teacherId": str(records["teacher_a"]), "subject": "科学"},
                {"teacherId": str(records["teacher_a"]), "subject": " 科学 "},
            ],
            "expectedUpdatedAt": before["classUpdatedAt"],
        },
    )
    assert_error(duplicate, 422, "VALIDATION_ERROR")
    assert read_ok(client, path, "ClassTeachersResult") == before
    managed = read_ok(
        client,
        f"/teacher/classes/{records['class_b']}/teacher-candidates",
        "TeacherCandidatePage",
    )
    assert {row["id"] for row in managed["items"]} == {
        str(records[key]) for key in ["teacher_a", "teacher_b", "teacher_empty"]
    }
    client.cookies.clear()
    login(client, "fixture.teacher.b")
    assert_error(
        client.get(API + f"/teacher/classes/{records['class_b']}/teacher-candidates"),
        403,
        "FORBIDDEN",
    )


def test_teacher_candidates_match_trimmed_name_or_login_and_only_active_teachers(
    client, database, records
):
    disabled_id = uuid4()
    with database.connect() as connection:
        connection.execute(
            "INSERT INTO public.users(id,name,login_name,password_hash,role,status) "
            "VALUES(%s,'停用教师丙','fixture.teacher.disabled','fixture-only-hash','teacher','disabled')",
            (disabled_id,),
        )
    login(client)
    path = f"/teacher/classes/{records['class_a']}/teacher-candidates"
    by_name = read_ok(client, path, "TeacherCandidatePage", keyword="  教师乙  ")
    assert [row["id"] for row in by_name["items"]] == [str(records["teacher_b"])]
    assert by_name["items"][0]["name"] == "验证教师乙"
    assert set(by_name["items"][0]) == {"id", "name"}
    by_login = read_ok(client, path, "TeacherCandidatePage", keyword="  FIXTURE.TEACHER.EMPTY  ")
    assert [row["id"] for row in by_login["items"]] == [str(records["teacher_empty"])]
    assert set(by_login["items"][0]) == {"id", "name"}
    partial = read_ok(client, path, "TeacherCandidatePage", keyword="teacher.b")
    assert [row["id"] for row in partial["items"]] == [str(records["teacher_b"])]
    blank = read_ok(client, path, "TeacherCandidatePage", keyword="   ")
    assert blank["total"] == 3
    assert {row["id"] for row in blank["items"]} == {
        str(records[key]) for key in ["teacher_a", "teacher_b", "teacher_empty"]
    }
    assert all(set(row) == {"id", "name"} for row in blank["items"])
    assert str(disabled_id) not in {row["id"] for row in blank["items"]}
    assert read_ok(client, path, "TeacherCandidatePage", keyword="fixture.teacher.disabled") == {
        "items": [],
        "page": 1,
        "pageSize": 20,
        "total": 0,
    }
    assert read_ok(client, path, "TeacherCandidatePage", keyword="停用教师丙")["items"] == []


def test_roster_filter_pagination_and_readonly_teacher_projection(client, records):
    login(client)
    path = f"/teacher/classes/{records['class_a']}/students"
    all_rows = read_ok(client, path, "StudentPage")
    assert all_rows["total"] == 2
    assert all(
        set(row)
        == {"id", "name", "identityNumber", "status", "classId", "canManage", "canResetPassword"}
        for row in all_rows["items"]
    )
    assert read_ok(client, path, "StudentPage", status="active")["total"] == 1
    assert read_ok(client, path, "StudentPage", status="disabled")["total"] == 1
    assert read_ok(client, path, "StudentPage", keyword="停用")["items"][0]["id"] == str(
        records["student_disabled"]
    )
    assert read_ok(client, path, "StudentPage", page=99, pageSize=1) == {
        "items": [],
        "page": 99,
        "pageSize": 1,
        "total": 2,
    }
    client.cookies.clear()
    login(client, "fixture.teacher.b")
    readonly = read_ok(
        client,
        f"/teacher/classes/{records['class_b']}/students/{records['student_b']}",
        "StudentReadOnly",
    )
    assert readonly["canManage"] is False
    assert readonly["canResetPassword"] is True
    assert readonly["loginName"] == "fixture.student.b"
    assert "membershipId" not in readonly
    forbidden = request_write(
        client,
        "PATCH",
        f"/teacher/classes/{records['class_b']}/students/{records['student_b']}",
        {"name": "不允许改名", "expectedUpdatedAt": "2026-01-01T00:00:00Z"},
    )
    assert_error(forbidden, 403, "FORBIDDEN")


def test_create_student_is_atomic_hashes_password_and_touches_parent(client, database, records):
    login(client)
    before = read_ok(client, f"/teacher/classes/{records['class_a']}", "ClassDetail")
    response = request_write(
        client,
        "POST",
        f"/teacher/classes/{records['class_a']}/students",
        student_payload(identityNumber="00001234"),
    )
    assert response.status_code == 201, response.text
    assert_contract(response, "StudentDetail")
    created = response.json()
    assert created["identityNumber"] == "00001234"
    assert created["classId"] == str(records["class_a"])
    assert student_payload()["initialPassword"] not in response.text
    with database.connect() as connection:
        user = connection.execute(
            "SELECT * FROM public.users WHERE id=%s", (created["id"],)
        ).fetchone()
        assert user["role"] == "student"
        assert PasswordHasher().verify(user["password_hash"], student_payload()["initialPassword"])
    after = read_ok(client, f"/teacher/classes/{records['class_a']}", "ClassDetail")
    assert after["updatedAt"] > before["updatedAt"]
    assert after["studentCount"] == before["studentCount"] + 1


@pytest.mark.parametrize(
    "changes,code",
    [
        ({"loginName": "FIXTURE.STUDENT"}, "DUPLICATE_LOGIN_NAME"),
        ({"identityNumber": "FIXTURE-001"}, "DUPLICATE_IDENTITY_NUMBER"),
    ],
)
def test_duplicate_student_identifiers_do_not_claim_or_change_account(
    client, database, records, changes, code
):
    login(client)
    before_users = snapshot_rows(database, "SELECT * FROM public.users ORDER BY id")
    before_members = snapshot_rows(database, "SELECT * FROM public.class_members ORDER BY id")
    before_class = read_ok(client, f"/teacher/classes/{records['class_a']}", "ClassDetail")
    response = request_write(
        client,
        "POST",
        f"/teacher/classes/{records['class_a']}/students",
        student_payload(**changes),
    )
    assert_error(response, 409, code)
    assert snapshot_rows(database, "SELECT * FROM public.users ORDER BY id") == before_users
    assert (
        snapshot_rows(database, "SELECT * FROM public.class_members ORDER BY id") == before_members
    )
    assert read_ok(client, f"/teacher/classes/{records['class_a']}", "ClassDetail") == before_class


def test_student_update_cas_and_disable_revoke_all_logins(client, settings, database, records):
    login(client)
    path = f"/teacher/classes/{records['class_a']}/students/{records['student']}"
    before = read_ok(client, path, "StudentDetail")
    with TestClient(create_app(settings), base_url=ORIGIN) as student_client:
        login(student_client, "fixture.student")
        first = student_client.cookies.get(COOKIE)
        student_client.cookies.clear()
        login(student_client, "fixture.student")
        second = student_client.cookies.get(COOKIE)
        disabled = request_write(
            client, "PATCH", path, {"status": "disabled", "expectedUpdatedAt": before["updatedAt"]}
        )
        assert disabled.status_code == 200, disabled.text
        assert_contract(disabled, "StudentDetail")
        for token in [first, second]:
            assert session_row(database, token)["revoked_at"] is not None
        conflict = request_write(
            client, "PATCH", path, {"name": "旧窗口改名", "expectedUpdatedAt": before["updatedAt"]}
        )
        assert_error(conflict, 409, "UPDATE_CONFLICT")
        enabled = request_write(
            client,
            "PATCH",
            path,
            {"status": "active", "expectedUpdatedAt": disabled.json()["updatedAt"]},
        )
        assert enabled.status_code == 200
        use_cookie(student_client, first)
        assert bootstrap(student_client)["authenticated"] is False
    assert str(current_membership(database, records["student"])["id"]) == before["membershipId"]


def test_reset_password_revokes_student_sessions_but_not_teacher(
    client, settings, database, records
):
    login(client)
    teacher_token = client.cookies.get(COOKIE)
    with TestClient(create_app(settings), base_url=ORIGIN) as student_client:
        login(student_client, "fixture.student")
        student_token = student_client.cookies.get(COOKIE)
        response = request_write(
            client,
            "POST",
            f"/teacher/classes/{records['class_a']}/students/{records['student']}/reset-password",
            {"newPassword": NEW_PASSWORD},
        )
        assert response.status_code == 200, response.text
        assert_contract(response, "StudentPasswordResetResult")
        assert NEW_PASSWORD not in response.text
        assert session_row(database, student_token)["revoked_at"] is not None
        assert session_row(database, teacher_token)["revoked_at"] is None
        assert login(student_client, "fixture.student", NEW_PASSWORD)["authenticated"] is True


def test_transfer_and_cross_year_join_preserve_relations_and_replay_is_noop(
    client, database, records
):
    login(client)
    source = read_ok(
        client,
        f"/teacher/classes/{records['class_a']}/students/{records['student']}",
        "StudentDetail",
    )
    same_year = create_class(client)
    transfer = request_write(
        client,
        "POST",
        f"/teacher/classes/{records['class_a']}/students/{records['student']}/transfer",
        {"sourceMembershipId": source["membershipId"], "targetClassId": same_year["id"]},
    )
    assert transfer.status_code == 200, transfer.text
    assert_contract(transfer, "StudentMembershipChangeResult")
    assert transfer.json()["currentClassId"] == same_year["id"]
    assert transfer.json()["previousMembershipId"] == source["membershipId"]
    assert transfer.json()["replayed"] is False
    future = create_class(client, number=21, year="2027-2028", grade=6)
    body = {
        "studentId": str(records["student"]),
        "sourceMembershipId": transfer.json()["currentMembershipId"],
    }
    joined = request_write(client, "POST", f"/teacher/classes/{future['id']}/students/join", body)
    assert joined.status_code == 200, joined.text
    assert_contract(joined, "StudentMembershipChangeResult")
    before_replay = snapshot_rows(
        database,
        "SELECT * FROM public.class_members WHERE user_id=%s ORDER BY id",
        (records["student"],),
    )
    target_before = read_ok(client, f"/teacher/classes/{future['id']}", "ClassDetail")
    replayed = request_write(client, "POST", f"/teacher/classes/{future['id']}/students/join", body)
    assert replayed.status_code == 200, replayed.text
    assert_contract(replayed, "StudentMembershipChangeResult")
    assert replayed.json()["replayed"] is True
    assert replayed.json()["previousMembershipId"] is None
    assert replayed.json()["endedAt"] is None
    assert replayed.json()["currentMembershipId"] == joined.json()["currentMembershipId"]
    assert (
        snapshot_rows(
            database,
            "SELECT * FROM public.class_members WHERE user_id=%s ORDER BY id",
            (records["student"],),
        )
        == before_replay
    )
    assert read_ok(client, f"/teacher/classes/{future['id']}", "ClassDetail") == target_before


def test_scope_and_stale_membership_changes_are_rejected(client, database, records):
    login(client)
    source = read_ok(
        client,
        f"/teacher/classes/{records['class_a']}/students/{records['student']}",
        "StudentDetail",
    )
    future = create_class(client, year="2027-2028", grade=6)
    wrong_year = request_write(
        client,
        "POST",
        f"/teacher/classes/{records['class_a']}/students/{records['student']}/transfer",
        {"sourceMembershipId": source["membershipId"], "targetClassId": future["id"]},
    )
    assert_error(wrong_year, 409, "SCOPE_CONFLICT")
    client.cookies.clear()
    login(client, "fixture.teacher.b")
    denied = request_write(
        client,
        "POST",
        f"/teacher/classes/{records['class_a']}/students/{records['student']}/transfer",
        {"sourceMembershipId": source["membershipId"], "targetClassId": str(records["class_b"])},
    )
    assert_error(denied, 403, "FORBIDDEN")
    other_source = current_membership(database, records["student_b"])
    claim = request_write(
        client,
        "POST",
        f"/teacher/classes/{future['id']}/students/join",
        {"studentId": str(records["student_b"]), "sourceMembershipId": str(other_source["id"])},
    )
    assert_error(claim, 403, "FORBIDDEN")
    client.cookies.clear()
    login(client)
    stale = request_write(
        client,
        "POST",
        f"/teacher/classes/{records['class_a']}/students/{records['student']}/leave",
        {"sourceMembershipId": str(uuid4())},
    )
    assert_error(stale, 409, "MEMBERSHIP_CONFLICT")
    assert str(current_membership(database, records["student"])["id"]) == source["membershipId"]


def test_leave_keeps_account_but_historical_relation_cannot_claim_it(client, database, records):
    login(client)
    target = create_class(client, year="2027-2028", grade=6)
    source = read_ok(
        client,
        f"/teacher/classes/{records['class_a']}/students/{records['student']}",
        "StudentDetail",
    )
    response = request_write(
        client,
        "POST",
        f"/teacher/classes/{records['class_a']}/students/{records['student']}/leave",
        {"sourceMembershipId": source["membershipId"]},
    )
    assert response.status_code == 200, response.text
    assert_contract(response, "StudentMembershipChangeResult")
    assert response.json()["currentClassId"] is None
    assert response.json()["currentMembershipId"] is None
    assert current_membership(database, records["student"]) is None
    user = snapshot_rows(
        database, "SELECT status FROM public.users WHERE id=%s", (records["student"],)
    )[0]
    assert user["status"] == "active"
    claim = request_write(
        client,
        "POST",
        f"/teacher/classes/{target['id']}/students/join",
        {"studentId": str(records["student"]), "sourceMembershipId": source["membershipId"]},
    )
    assert_error(claim, 409, "SCOPE_CONFLICT")
    assert current_membership(database, records["student"]) is None


@pytest.mark.parametrize("action", ["name", "identity", "disable", "transfer", "join", "leave"])
def test_nonempty_published_history_is_unchanged_by_roster_maintenance(
    client, database, records, action
):
    login(client)
    history = published_history(database, records)
    assert history["answers"] and history["recipient"]["status"] == "draft"
    student = read_ok(
        client,
        f"/teacher/classes/{records['class_a']}/students/{records['student']}",
        "StudentDetail",
    )
    path = f"/teacher/classes/{records['class_a']}/students/{records['student']}"
    if action in {"name", "identity", "disable"}:
        change = {
            "name": {"name": "学生改名后"},
            "identity": {"identityNumber": "0000-NEW-NUMBER"},
            "disable": {"status": "disabled"},
        }[action]
        response = request_write(
            client, "PATCH", path, {**change, "expectedUpdatedAt": student["updatedAt"]}
        )
    elif action == "leave":
        response = request_write(
            client, "POST", path + "/leave", {"sourceMembershipId": student["membershipId"]}
        )
    else:
        target = create_class(client, year="2027-2028" if action == "join" else "2026-2027")
        if action == "join":
            response = request_write(
                client,
                "POST",
                f"/teacher/classes/{target['id']}/students/join",
                {"studentId": student["id"], "sourceMembershipId": student["membershipId"]},
            )
        else:
            response = request_write(
                client,
                "POST",
                path + "/transfer",
                {"sourceMembershipId": student["membershipId"], "targetClassId": target["id"]},
            )
    assert response.status_code == 200, response.text
    assert history_snapshot(database, history) == history


def test_failure_after_new_membership_rolls_back_created_account_and_parent_time(
    client, database, records, monkeypatch
):
    from app.modules.classes import student_repository

    login(client)
    before_users = snapshot_rows(database, "SELECT * FROM public.users ORDER BY id")
    before_class = read_ok(client, f"/teacher/classes/{records['class_a']}", "ClassDetail")
    original = student_repository.create_membership

    def fail_after_insert(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("fixture failure after membership insert")

    with monkeypatch.context() as patch:
        patch.setattr(student_repository, "create_membership", fail_after_insert)
        failed = request_write(
            client, "POST", f"/teacher/classes/{records['class_a']}/students", student_payload()
        )
    assert_error(failed, 500, "INTERNAL_ERROR")
    assert snapshot_rows(database, "SELECT * FROM public.users ORDER BY id") == before_users
    assert read_ok(client, f"/teacher/classes/{records['class_a']}", "ClassDetail") == before_class


def test_transfer_failure_rolls_back_ended_source_and_new_target(
    client, database, records, monkeypatch
):
    from app.modules.classes import student_repository

    login(client)
    target = create_class(client)
    before_members = snapshot_rows(database, "SELECT * FROM public.class_members ORDER BY id")
    before_source = read_ok(client, f"/teacher/classes/{records['class_a']}", "ClassDetail")
    member = current_membership(database, records["student"])
    original = student_repository.create_membership

    def fail_after_insert(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("fixture transfer failure")

    with monkeypatch.context() as patch:
        patch.setattr(student_repository, "create_membership", fail_after_insert)
        failed = request_write(
            client,
            "POST",
            f"/teacher/classes/{records['class_a']}/students/{records['student']}/transfer",
            {"sourceMembershipId": str(member["id"]), "targetClassId": target["id"]},
        )
    assert_error(failed, 500, "INTERNAL_ERROR")
    assert (
        snapshot_rows(database, "SELECT * FROM public.class_members ORDER BY id") == before_members
    )
    assert read_ok(client, f"/teacher/classes/{records['class_a']}", "ClassDetail") == before_source
    assert read_ok(client, f"/teacher/classes/{target['id']}", "ClassDetail") == target


def test_teacher_diff_failure_restores_ended_and_new_relations(
    client, database, records, monkeypatch
):
    from app.modules.classes import repository

    login(client)
    path = f"/teacher/classes/{records['class_a']}/teachers"
    before = read_ok(client, path, "ClassTeachersResult")
    before_rows = snapshot_rows(database, "SELECT * FROM public.class_members ORDER BY id")
    original = repository.create_teacher_membership

    def fail_after_insert(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("fixture failure during teacher difference")

    with monkeypatch.context() as patch:
        patch.setattr(repository, "create_teacher_membership", fail_after_insert)
        response = request_write(
            client,
            "PUT",
            path,
            {
                "teachers": [{"teacherId": str(records["teacher_b"]), "subject": "科学"}],
                "expectedUpdatedAt": before["classUpdatedAt"],
            },
        )
    assert_error(response, 500, "INTERNAL_ERROR")
    assert snapshot_rows(database, "SELECT * FROM public.class_members ORDER BY id") == before_rows
    assert read_ok(client, path, "ClassTeachersResult") == before


def test_reset_failure_rolls_back_new_hash_and_already_revoked_sessions(
    client, settings, database, records, monkeypatch
):
    from app.modules.auth import repository

    login(client)
    with TestClient(create_app(settings), base_url=ORIGIN) as student:
        login(student, "fixture.student")
        token = student.cookies.get(COOKIE)
        before_session = session_row(database, token)
        before_user = snapshot_rows(
            database, "SELECT * FROM public.users WHERE id=%s", (records["student"],)
        )
        original = repository.revoke_user_sessions

        def fail_after_revoke(*args, **kwargs):
            original(*args, **kwargs)
            raise RuntimeError("fixture failure after password session revocation")

        with monkeypatch.context() as patch:
            patch.setattr(repository, "revoke_user_sessions", fail_after_revoke)
            response = request_write(
                client,
                "POST",
                f"/teacher/classes/{records['class_a']}/students/{records['student']}/reset-password",
                {"newPassword": NEW_PASSWORD},
            )
        assert_error(response, 500, "INTERNAL_ERROR")
        assert (
            snapshot_rows(database, "SELECT * FROM public.users WHERE id=%s", (records["student"],))
            == before_user
        )
        assert session_row(database, token) == before_session


def test_multiple_current_years_do_not_grant_ambiguous_account_management(
    client, database, records
):
    login(client)
    path = f"/teacher/classes/{records['class_a']}/students/{records['student']}"
    before = read_ok(client, path, "StudentDetail")
    target = create_class(client, year="2027-2028", grade=6)
    with database.connect() as connection:
        connection.execute(
            "INSERT INTO public.class_members(class_id,user_id,joined_at) VALUES(%s,%s,%s)",
            (target["id"], records["student"], datetime.now(UTC) - timedelta(days=1)),
        )
    readonly = read_ok(client, path, "StudentReadOnly")
    assert readonly["canManage"] is False
    response = request_write(
        client, "PATCH", path, {"name": "不应改写", "expectedUpdatedAt": before["updatedAt"]}
    )
    assert_error(response, 409, "SCOPE_CONFLICT")
    assert_error(
        request_write(client, "POST", path + "/reset-password", {"newPassword": NEW_PASSWORD}),
        409,
        "SCOPE_CONFLICT",
    )


@pytest.mark.parametrize(
    "changes,code",
    [
        ({"loginName": "fixture.student.b"}, "DUPLICATE_LOGIN_NAME"),
        ({"identityNumber": "FIXTURE-003"}, "DUPLICATE_IDENTITY_NUMBER"),
    ],
)
def test_student_update_collision_rolls_back_without_account_takeover(
    client, database, records, changes, code
):
    login(client)
    path = f"/teacher/classes/{records['class_a']}/students/{records['student']}"
    before = read_ok(client, path, "StudentDetail")
    before_users = snapshot_rows(database, "SELECT * FROM public.users ORDER BY id")
    response = request_write(
        client, "PATCH", path, {**changes, "expectedUpdatedAt": before["updatedAt"]}
    )
    assert_error(response, 409, code)
    assert snapshot_rows(database, "SELECT * FROM public.users ORDER BY id") == before_users
