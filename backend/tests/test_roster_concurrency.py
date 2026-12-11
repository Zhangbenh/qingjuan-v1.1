from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from argon2 import PasswordHasher
from fastapi.testclient import TestClient

from app.main import create_app

from .roster_support import (
    create_class,
    current_membership,
    read_ok,
    request_write,
    snapshot_rows,
    student_payload,
)
from .support import NEW_PASSWORD, ORIGIN, PASSWORD
from .test_foundation_api import API, COOKIE, assert_error, bootstrap, headers, login, session_row


def race(first, second):
    barrier = Barrier(2)

    def synchronized(operation):
        barrier.wait(timeout=5)
        return operation()

    with ThreadPoolExecutor(max_workers=2) as executor:
        first_future = executor.submit(synchronized, first)
        second_future = executor.submit(synchronized, second)
        return first_future.result(timeout=15), second_future.result(timeout=15)


def test_mutual_teacher_configuration_completes_without_lock_order_deadlock(
    client, settings, database, records
):
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.users SET is_admin=true WHERE id=%s", (records["teacher_b"],)
        )
    login(client)
    first_path = f"/teacher/classes/{records['class_a']}/teachers"
    first_before = read_ok(client, first_path, "ClassTeachersResult")
    with TestClient(create_app(settings), base_url=ORIGIN) as other:
        login(other, "fixture.teacher.b")
        other_path = f"/teacher/classes/{records['class_private']}/teachers"
        other_before = read_ok(other, other_path, "ClassTeachersResult")
        first_response, other_response = race(
            lambda: request_write(
                client,
                "PUT",
                first_path,
                {
                    "teachers": [
                        {"teacherId": str(records["teacher_a"]), "subject": "科学"},
                        {"teacherId": str(records["teacher_b"]), "subject": "科学"},
                    ],
                    "expectedUpdatedAt": first_before["classUpdatedAt"],
                },
            ),
            lambda: request_write(
                other,
                "PUT",
                other_path,
                {
                    "teachers": [{"teacherId": str(records["teacher_a"]), "subject": "科学"}],
                    "expectedUpdatedAt": other_before["classUpdatedAt"],
                },
            ),
        )
    assert first_response.status_code == 200, first_response.text
    assert other_response.status_code == 200, other_response.text
    assert (
        len(
            snapshot_rows(
                database,
                "SELECT id FROM public.class_members WHERE class_id=%s AND user_id=%s AND left_at IS NULL",
                (records["class_a"], records["teacher_b"]),
            )
        )
        == 1
    )
    assert (
        len(
            snapshot_rows(
                database,
                "SELECT id FROM public.class_members WHERE class_id=%s AND user_id=%s AND left_at IS NULL",
                (records["class_private"], records["teacher_a"]),
            )
        )
        == 1
    )


def test_archive_racing_new_student_has_one_consistent_outcome(client, settings, database):
    login(client)
    target = create_class(client)
    with TestClient(create_app(settings), base_url=ORIGIN) as other:
        login(other)
        added, archived = race(
            lambda: request_write(
                client, "POST", f"/teacher/classes/{target['id']}/students", student_payload()
            ),
            lambda: request_write(
                other,
                "PATCH",
                f"/teacher/classes/{target['id']}/status",
                {"status": "archived", "expectedUpdatedAt": target["updatedAt"]},
            ),
        )
    if added.status_code == 201:
        assert_error(archived, 409, "UPDATE_CONFLICT")
        classroom = read_ok(client, f"/teacher/classes/{target['id']}", "ClassDetail")
        assert classroom["status"] == "active"
        assert classroom["studentCount"] == 1
    else:
        assert archived.status_code == 200, archived.text
        assert_error(added, 409, "STATE_CONFLICT")
        assert (
            snapshot_rows(
                database,
                "SELECT id FROM public.class_members WHERE class_id=%s AND left_at IS NULL",
                (target["id"],),
            )
            == []
        )
        assert (
            snapshot_rows(
                database,
                "SELECT id FROM public.users WHERE login_name=%s",
                (student_payload()["loginName"],),
            )
            == []
        )


def test_transfer_racing_reset_rechecks_source_membership_in_transaction(
    client, settings, database, records
):
    login(client)
    target = create_class(client)
    source = current_membership(database, records["student"])
    path = f"/teacher/classes/{records['class_a']}/students/{records['student']}"
    with TestClient(create_app(settings), base_url=ORIGIN) as other:
        login(other)
        moved, reset = race(
            lambda: request_write(
                client,
                "POST",
                path + "/transfer",
                {"sourceMembershipId": str(source["id"]), "targetClassId": target["id"]},
            ),
            lambda: request_write(
                other, "POST", path + "/reset-password", {"newPassword": NEW_PASSWORD}
            ),
        )
    assert moved.status_code == 200, moved.text
    assert str(current_membership(database, records["student"])["class_id"]) == target["id"]
    user = snapshot_rows(
        database, "SELECT password_hash FROM public.users WHERE id=%s", (records["student"],)
    )[0]
    if reset.status_code == 200:
        assert PasswordHasher().verify(user["password_hash"], NEW_PASSWORD)
    else:
        assert_error(reset, 404, "RESOURCE_NOT_FOUND")
        assert PasswordHasher().verify(user["password_hash"], PASSWORD)


def test_student_login_racing_teacher_reset_cannot_leave_old_password_session(
    client, settings, database, records
):
    login(client)
    path = f"/teacher/classes/{records['class_a']}/students/{records['student']}/reset-password"
    with TestClient(create_app(settings), base_url=ORIGIN) as student:
        csrf = bootstrap(student)["csrfToken"]
        reset, attempted = race(
            lambda: request_write(client, "POST", path, {"newPassword": NEW_PASSWORD}),
            lambda: student.post(
                API + "/auth/login",
                headers=headers(csrf),
                json={"loginName": "fixture.student", "password": PASSWORD},
            ),
        )
        assert reset.status_code == 200, reset.text
        if attempted.status_code == 200:
            assert session_row(database, student.cookies.get(COOKIE))["revoked_at"] is not None
        else:
            assert_error(attempted, 401, "INVALID_CREDENTIALS")
        assert bootstrap(student)["authenticated"] is False


def test_student_password_change_racing_teacher_reset_is_atomic(
    client, settings, database, records
):
    login(client)
    path = f"/teacher/classes/{records['class_a']}/students/{records['student']}/reset-password"
    with TestClient(create_app(settings), base_url=ORIGIN) as student:
        state = login(student, "fixture.student")
        cookie = student.cookies.get(COOKIE)
        reset, changed = race(
            lambda: request_write(client, "POST", path, {"newPassword": NEW_PASSWORD}),
            lambda: student.put(
                API + "/me/password",
                headers=headers(state["csrfToken"]),
                json={"currentPassword": PASSWORD, "newPassword": "Student changed password 2026!"},
            ),
        )
        assert reset.status_code == 200, reset.text
        if changed.status_code != 200:
            assert_error(changed, 401, "SESSION_REVOKED")
        assert session_row(database, cookie)["revoked_at"] is not None
    user = snapshot_rows(
        database, "SELECT password_hash FROM public.users WHERE id=%s", (records["student"],)
    )[0]
    assert PasswordHasher().verify(user["password_hash"], NEW_PASSWORD)


def test_student_password_change_racing_disable_cannot_leave_valid_session(
    client, settings, database, records
):
    login(client)
    path = f"/teacher/classes/{records['class_a']}/students/{records['student']}"
    detail = read_ok(client, path, "StudentDetail")
    with TestClient(create_app(settings), base_url=ORIGIN) as student:
        state = login(student, "fixture.student")
        cookie = student.cookies.get(COOKIE)
        disabled, changed = race(
            lambda: request_write(
                client,
                "PATCH",
                path,
                {"status": "disabled", "expectedUpdatedAt": detail["updatedAt"]},
            ),
            lambda: student.put(
                API + "/me/password",
                headers=headers(state["csrfToken"]),
                json={"currentPassword": PASSWORD, "newPassword": NEW_PASSWORD},
            ),
        )
        if disabled.status_code == 200:
            assert session_row(database, cookie)["revoked_at"] is not None
            if changed.status_code != 200:
                assert changed.status_code in {401, 403}, changed.text
                assert changed.json()["error"]["code"] in {"SESSION_REVOKED", "ACCOUNT_DISABLED"}
        else:
            assert changed.status_code == 200, changed.text
            assert_error(disabled, 409, "UPDATE_CONFLICT")
        status = snapshot_rows(
            database, "SELECT status FROM public.users WHERE id=%s", (records["student"],)
        )[0]["status"]
        assert status == ("disabled" if disabled.status_code == 200 else "active")


def test_student_login_racing_disable_cannot_leave_valid_login(client, settings, database, records):
    login(client)
    path = f"/teacher/classes/{records['class_a']}/students/{records['student']}"
    detail = read_ok(client, path, "StudentDetail")
    with TestClient(create_app(settings), base_url=ORIGIN) as student:
        csrf = bootstrap(student)["csrfToken"]
        disabled, attempted = race(
            lambda: request_write(
                client,
                "PATCH",
                path,
                {"status": "disabled", "expectedUpdatedAt": detail["updatedAt"]},
            ),
            lambda: student.post(
                API + "/auth/login",
                headers=headers(csrf),
                json={"loginName": "fixture.student", "password": PASSWORD},
            ),
        )
        assert disabled.status_code == 200, disabled.text
        if attempted.status_code == 200:
            assert session_row(database, student.cookies.get(COOKIE))["revoked_at"] is not None
        else:
            assert_error(attempted, 401, "INVALID_CREDENTIALS")
        assert bootstrap(student)["authenticated"] is False
