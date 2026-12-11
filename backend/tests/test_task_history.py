from __future__ import annotations

from copy import deepcopy

from fastapi.testclient import TestClient

from app.main import create_app

from .paper_support import create_paper, new_item
from .question_support import (
    create_question,
    image_bytes,
    question_payload,
    stored_files,
    uploaded_image,
)
from .roster_support import create_class, read_ok, request_write, snapshot_rows
from .support import ORIGIN
from .task_support import add_students, publish_ok, task_business, teach
from .test_foundation_api import API, assert_error, bootstrap, headers, login


def test_historical_roster_and_task_permission_survive_rename_transfer_disable_and_teaching_removal(
    client, database, records, settings
):
    login(client, "fixture.teacher.b")
    paper = create_paper(client, [new_item()])["paper"]
    task, body = publish_ok(client, paper, [records["class_b"]])
    original_collection = read_ok(
        client, f"/teacher/tasks/{task['taskId']}/collection", "CollectionPage"
    )
    snapshot = snapshot_rows(
        database, "SELECT * FROM public.task_students WHERE task_id=%s", (task["taskId"],)
    )
    with TestClient(
        create_app(settings), base_url=ORIGIN, raise_server_exceptions=False
    ) as manager:
        login(manager)
        class_path = f"/teacher/classes/{records['class_b']}"
        classroom = read_ok(manager, class_path, "ClassDetail")
        renamed = request_write(
            manager,
            "PATCH",
            class_path,
            {"name": "后来改名的二班", "expectedUpdatedAt": classroom["updatedAt"]},
        )
        assert renamed.status_code == 200
        student_path = class_path + f"/students/{records['student_b']}"
        student = read_ok(manager, student_path, "StudentDetail")
        changed = request_write(
            manager,
            "PATCH",
            student_path,
            {
                "name": "后来更名的学生",
                "identityNumber": "00000999",
                "status": "disabled",
                "expectedUpdatedAt": student["updatedAt"],
            },
        )
        assert changed.status_code == 200, changed.text
        moved = request_write(
            manager,
            "POST",
            student_path + "/transfer",
            {
                "sourceMembershipId": student["membershipId"],
                "targetClassId": str(records["class_private"]),
            },
        )
        assert moved.status_code == 200, moved.text
        teachers = read_ok(manager, class_path + "/teachers", "ClassTeachersResult")
        revoked = request_write(
            manager,
            "PUT",
            class_path + "/teachers",
            {
                "teachers": [{"teacherId": str(records["teacher_a"]), "subject": "科学"}],
                "expectedUpdatedAt": teachers["classUpdatedAt"],
            },
        )
        assert revoked.status_code == 200, revoked.text
        current = read_ok(manager, class_path, "ClassDetail")
        archived = request_write(
            manager,
            "PATCH",
            class_path + "/status",
            {"status": "archived", "expectedUpdatedAt": current["updatedAt"]},
        )
        assert archived.status_code == 200, archived.text
        visible = manager.get(API + f"/teacher/tasks/{task['taskId']}")
        assert visible.status_code == 200, visible.text
        assert visible.json()["readOnly"] is True
    assert (
        snapshot_rows(
            database, "SELECT * FROM public.task_students WHERE task_id=%s", (task["taskId"],)
        )
        == snapshot
    )
    assert (
        read_ok(client, f"/teacher/tasks/{task['taskId']}/collection", "CollectionPage")
        == original_collection
    )
    assert task_business(
        read_ok(client, f"/teacher/tasks/{task['taskId']}", "TeacherTaskDetail")
    ) == task_business(task)
    assert (
        read_ok(client, "/teacher/tasks", "TeacherTaskPage", classId=str(records["class_b"]))[
            "items"
        ][0]["classes"]
        == task["classes"]
    )
    assert_error(
        client.get(API + f"/teacher/classes/{records['class_b']}"), 404, "RESOURCE_NOT_FOUND"
    )
    replay = request_write(client, "POST", "/teacher/tasks", body)
    assert replay.status_code == 200 and replay.json()["replayed"] is True
    assert task_business(replay.json()["task"]) == task_business(task)


def test_task_list_filters_literal_names_publication_bounds_and_keeps_stable_pagination(
    client, database, records
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    first, _ = publish_ok(
        client, paper, [records["class_a"], records["class_b"]], title="科学 literal_% 周练"
    )
    locked = read_ok(client, f"/teacher/papers/{paper['id']}", "PaperDetail")
    second, _ = publish_ok(client, locked, [records["class_b"]], title="科学第二次")
    third_class = create_class(client, year="2027-2028", grade=6)
    teach(database, records["teacher_a"], third_class["id"])
    add_students(database, third_class["id"])
    third, _ = publish_ok(client, locked, [third_class["id"]], title="次年六年级")
    closed = client.post(
        API + f"/teacher/tasks/{second['taskId']}/close",
        headers=headers(bootstrap(client)["csrfToken"]),
    )
    assert closed.status_code == 200
    listed = read_ok(client, "/teacher/tasks", "TeacherTaskPage")
    assert [row["taskId"] for row in listed["items"]] == [
        third["taskId"],
        second["taskId"],
        first["taskId"],
    ]
    pages = [
        read_ok(client, "/teacher/tasks", "TeacherTaskPage", page=page, pageSize=1)
        for page in range(1, 4)
    ]
    assert [page["items"][0]["taskId"] for page in pages] == [
        row["taskId"] for row in listed["items"]
    ]
    assert all(page["total"] == 3 for page in pages)
    assert read_ok(client, "/teacher/tasks", "TeacherTaskPage", page=100, pageSize=1)["items"] == []
    assert (
        read_ok(client, "/teacher/tasks", "TeacherTaskPage", keyword="_%")["items"][0]["taskId"]
        == first["taskId"]
    )
    assert (
        read_ok(client, "/teacher/tasks", "TeacherTaskPage", keyword="%", subject="科学")["total"]
        == 1
    )
    assert read_ok(client, "/teacher/tasks", "TeacherTaskPage", subject="数学")["total"] == 0
    assert (
        read_ok(client, "/teacher/tasks", "TeacherTaskPage", status="closed")["items"][0]["taskId"]
        == second["taskId"]
    )
    assert (
        read_ok(client, "/teacher/tasks", "TeacherTaskPage", schoolYear="2027-2028", gradeLevel=6)[
            "items"
        ][0]["taskId"]
        == third["taskId"]
    )
    bounded = read_ok(
        client,
        "/teacher/tasks",
        "TeacherTaskPage",
        **{"from": first["publishedAt"], "to": second["publishedAt"]},
    )
    assert [row["taskId"] for row in bounded["items"]] == [first["taskId"]]
    before_first = read_ok(client, "/teacher/tasks", "TeacherTaskPage", to=first["publishedAt"])
    assert before_first["total"] == 0
    by_class = read_ok(client, "/teacher/tasks", "TeacherTaskPage", classId=str(records["class_b"]))
    assert by_class["total"] == 2
    first_by_class = next(row for row in by_class["items"] if row["taskId"] == first["taskId"])
    assert first_by_class["progress"]["expected"] == 2
    zero_page = read_ok(
        client, f"/teacher/tasks/{first['taskId']}/collection", "CollectionPage", page=100
    )
    assert zero_page["total"] == 2 and zero_page["items"] == []
    assert zero_page["progress"]["expected"] == 2
    number = read_ok(
        client, f"/teacher/tasks/{first['taskId']}/collection", "CollectionPage", keyword="001"
    )
    assert number["total"] == 1 and number["items"][0]["student"]["number"] == "FIXTURE-001"
    assert number["progress"]["expected"] == 2


def test_published_media_and_snapshots_survive_source_edit_archive_transfer_and_close(
    client, database, records, settings
):
    login(client)
    raw = image_bytes(color=(17, 50, 57))
    media = uploaded_image(client, raw)
    payload = question_payload("essay")
    payload["content"]["stem"] = [{"type": "image", "mediaId": media["mediaId"], "alt": "固定原图"}]
    source = create_question(client, payload)
    paper = create_paper(
        client, [new_item(source=source["id"], content=source["content"], score=5)]
    )["paper"]
    files_before = stored_files(settings.media_root)
    with TestClient(
        create_app(settings), base_url=ORIGIN, raise_server_exceptions=False
    ) as student:
        login(student, "fixture.student")
        assert_error(
            student.get(API + f"/media/{media['mediaId']}/content"), 404, "RESOURCE_NOT_FOUND"
        )
        task, _ = publish_ok(client, paper, [records["class_a"]])
        started = student.post(
            API + f"/student/tasks/{task['taskId']}/start",
            headers=headers(bootstrap(student)["csrfToken"]),
        )
        assert started.status_code == 200, started.text
        original = read_ok(client, f"/teacher/tasks/{task['taskId']}/collection", "CollectionPage")
        assert student.get(API + f"/media/{media['mediaId']}/content").content == raw
        changed_payload = deepcopy(payload)
        changed_payload["content"]["stem"] = [{"type": "text", "text": "后来题库去掉原图"}]
        changed = request_write(
            client,
            "PUT",
            f"/teacher/questions/{source['id']}",
            {**changed_payload, "expectedUpdatedAt": source["updatedAt"]},
        )
        assert changed.status_code == 200, changed.text
        assert (
            request_write(
                client,
                "PATCH",
                f"/teacher/questions/{source['id']}/status",
                {"status": "archived", "expectedUpdatedAt": changed.json()["updatedAt"]},
            ).status_code
            == 200
        )
        target = create_class(client)
        source_student = read_ok(
            client,
            f"/teacher/classes/{records['class_a']}/students/{records['student']}",
            "StudentDetail",
        )
        moved = request_write(
            client,
            "POST",
            f"/teacher/classes/{records['class_a']}/students/{records['student']}/transfer",
            {"sourceMembershipId": source_student["membershipId"], "targetClassId": target["id"]},
        )
        assert moved.status_code == 200, moved.text
        survived = student.get(API + f"/media/{media['mediaId']}/content")
        assert survived.status_code == 200 and survived.content == raw
        assert survived.headers["cache-control"] == "private, no-store"
        locked = read_ok(client, f"/teacher/papers/{paper['id']}", "PaperDetail")
        assert (
            request_write(
                client,
                "PATCH",
                f"/teacher/papers/{paper['id']}/status",
                {"status": "archived", "expectedUpdatedAt": locked["updatedAt"]},
            ).status_code
            == 200
        )
        assert (
            client.post(
                API + f"/teacher/tasks/{task['taskId']}/close",
                headers=headers(bootstrap(client)["csrfToken"]),
            ).status_code
            == 200
        )
        assert_error(
            student.get(API + f"/media/{media['mediaId']}/content"),
            404,
            "RESOURCE_NOT_FOUND",
        )
        collected = read_ok(
            client, f"/teacher/tasks/{task['taskId']}/collection", "CollectionPage"
        )
        assert collected["items"][0]["student"] == original["items"][0]["student"]
        assert collected["items"][0]["startedAt"] == original["items"][0]["startedAt"]
        assert collected["items"][0]["answerStatus"] == "submitted"
        assert collected["progress"]["expected"] == original["progress"]["expected"]
        assert collected["progress"]["submitted"] == 1
    current_paper = read_ok(client, f"/teacher/papers/{paper['id']}", "PaperDetail")
    assert current_paper["items"] == paper["items"]
    assert stored_files(settings.media_root) == files_before
    assert client.get(API + f"/media/{media['mediaId']}/content").content == raw
