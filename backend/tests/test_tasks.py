from __future__ import annotations

from copy import deepcopy
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

from .paper_support import create_paper, new_item, save_body
from .roster_support import create_class, read_ok, request_write, snapshot_rows
from .support import ORIGIN
from .task_support import (
    add_students,
    publication_rows,
    publish_body,
    publish_ok,
    seed_recipient_answers,
    task_business,
    teach,
)
from .test_foundation_api import API, assert_contract, assert_error, bootstrap, headers, login


def test_publish_locks_paper_and_freezes_all_eligible_students_without_answers(
    client, database, records
):
    login(client)
    paper = create_paper(client, [new_item(order=1, score=4), new_item("judge", order=2, score=6)])[
        "paper"
    ]
    task, body = publish_ok(client, paper, [records["class_a"], records["class_b"]])
    assert task["taskId"] == body["requestId"]
    assert task["publishedBy"] == str(records["teacher_a"])
    assert task["paperId"] == paper["id"]
    assert task["status"] == "open" and task["closedAt"] is None
    assert task["paper"]["status"] == "locked"
    assert task["paper"]["fullScore"] == 10
    assert task["paper"]["updatedAt"] != paper["updatedAt"]
    assert task["questions"] == [
        {
            "paperItemId": item["paperItemId"],
            "order": item["order"],
            "questionType": item["content"]["questionType"],
            "score": item["score"],
        }
        for item in paper["items"]
    ]
    assert {row["classId"]: row["expected"] for row in task["classes"]} == {
        str(records["class_a"]): 1,
        str(records["class_b"]): 1,
    }
    assert task["progress"] == {
        "expected": 2,
        "submitted": 0,
        "pending": 0,
        "graded": 0,
        "questionCount": 2,
        "pendingAnswers": 0,
        "gradedAnswers": 0,
    }
    rows = snapshot_rows(
        database, "SELECT * FROM public.task_students ORDER BY student_number_snapshot"
    )
    assert {row["student_id"] for row in rows} == {records["student"], records["student_b"]}
    assert all(row["status"] == "not_started" for row in rows)
    assert all(
        row["started_at"] is None and row["saved_at"] is None and row["submitted_at"] is None
        for row in rows
    )
    assert {row["student_number_snapshot"] for row in rows} == {"FIXTURE-001", "FIXTURE-003"}
    assert {row["class_name_snapshot"] for row in rows} == {"验证一班", "验证二班"}
    assert snapshot_rows(database, "SELECT id FROM public.answer_records") == []
    assert task_business(
        read_ok(client, f"/teacher/tasks/{task['taskId']}", "TeacherTaskDetail")
    ) == task_business(task)


def test_replay_normalizes_uuid_classes_title_and_ignores_paper_token(client, database, records):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    task, body = publish_ok(
        client,
        paper,
        [records["class_b"], records["class_a"], records["class_b"]],
        title="  周练任务  ",
        instructions="",
    )
    replay = {
        **body,
        "requestId": body["requestId"].upper(),
        "paperId": body["paperId"].upper(),
        "classIds": [str(records["class_a"]).upper(), str(records["class_b"])],
        "title": "周练任务",
        "expectedPaperUpdatedAt": "2000-01-01T00:00:00.000001Z",
    }
    del replay["instructions"]
    before = publication_rows(database)
    response = request_write(client, "POST", "/teacher/tasks", replay)
    assert response.status_code == 200, response.text
    assert_contract(response, "PublishTaskReplayed")
    assert response.json()["replayed"] is True
    assert task_business(response.json()["task"]) == task_business(task)
    assert publication_rows(database) == before


@pytest.mark.parametrize("field", ["paperId", "title", "instructions", "classIds", "publisher"])
def test_reusing_request_id_with_different_parameters_or_actor_never_changes_task(
    client, database, records, settings, field
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    task, body = publish_ok(client, paper, [records["class_a"]])
    before = publication_rows(database)
    changed = deepcopy(body)
    if field == "paperId":
        changed[field] = str(uuid4())
    elif field == "classIds":
        changed[field] = [str(records["class_b"])]
    elif field != "publisher":
        changed[field] += "不同参数"
    if field == "publisher":
        with TestClient(
            create_app(settings), base_url=ORIGIN, raise_server_exceptions=False
        ) as other:
            login(other, "fixture.teacher.b")
            response = request_write(other, "POST", "/teacher/tasks", changed)
    else:
        response = request_write(client, "POST", "/teacher/tasks", changed)
    error = assert_error(response, 409, "PUBLISH_REQUEST_CONFLICT")
    assert "task" not in error and task["taskId"] not in response.text
    assert publication_rows(database) == before


def test_locked_paper_can_publish_new_tasks_and_closed_archived_task_still_replays(
    client, database, records
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    first, first_body = publish_ok(client, paper, [records["class_a"]])
    locked = read_ok(client, f"/teacher/papers/{paper['id']}", "PaperDetail")
    second, _ = publish_ok(client, locked, [records["class_b"]])
    assert first["taskId"] != second["taskId"]
    assert first["questions"] == second["questions"]
    assert (
        read_ok(client, f"/teacher/papers/{paper['id']}", "PaperDetail")["updatedAt"]
        == locked["updatedAt"]
    )
    closed = client.post(
        API + f"/teacher/tasks/{first['taskId']}/close",
        headers=headers(bootstrap(client)["csrfToken"]),
    )
    assert closed.status_code == 200, closed.text
    archived = request_write(
        client,
        "PATCH",
        f"/teacher/papers/{paper['id']}/status",
        {"status": "archived", "expectedUpdatedAt": locked["updatedAt"]},
    )
    assert archived.status_code == 200
    before = publication_rows(database)
    replay = request_write(client, "POST", "/teacher/tasks", first_body)
    assert replay.status_code == 200
    assert replay.json()["task"]["status"] == "closed"
    assert replay.json()["task"]["closedAt"] == closed.json()["closedAt"]
    assert replay.json()["task"]["paper"]["status"] == "archived"
    assert publication_rows(database) == before


def test_first_publish_rejects_changed_paper_token_without_locking_or_partial_task(
    client, database, records
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    changed = request_write(
        client, "PUT", f"/teacher/papers/{paper['id']}", save_body(paper, title="其他窗口最新内容")
    ).json()["paper"]
    before = publication_rows(database)
    body = publish_body(paper, [records["class_a"]])
    response = request_write(client, "POST", "/teacher/tasks", body)
    error = assert_error(response, 409, "UPDATE_CONFLICT")
    assert error["error"]["currentUpdatedAt"] == changed["updatedAt"]
    assert publication_rows(database) == before
    body["expectedPaperUpdatedAt"] = changed["updatedAt"]
    assert request_write(client, "POST", "/teacher/tasks", body).status_code == 201


@pytest.mark.parametrize("state", ["empty", "archived"])
def test_empty_or_archived_paper_cannot_be_published(client, database, records, state):
    login(client)
    paper = create_paper(client, [] if state == "empty" else [new_item()])["paper"]
    if state == "archived":
        paper = request_write(
            client,
            "PATCH",
            f"/teacher/papers/{paper['id']}/status",
            {"status": "archived", "expectedUpdatedAt": paper["updatedAt"]},
        ).json()
    before = publication_rows(database)
    assert_error(
        request_write(client, "POST", "/teacher/tasks", publish_body(paper, [records["class_a"]])),
        409,
        "STATE_CONFLICT",
    )
    assert publication_rows(database) == before


def test_owner_without_teaching_subject_is_rejected_and_other_teachers_cannot_read_task(
    client, database, records, settings
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.class_members SET left_at=clock_timestamp() WHERE class_id=%s AND user_id=%s AND subject='科学' AND left_at IS NULL",
            (records["class_a"], records["teacher_a"]),
        )
    teach(database, records["teacher_a"], records["class_a"], "数学")
    before = publication_rows(database)
    assert_error(
        request_write(client, "POST", "/teacher/tasks", publish_body(paper, [records["class_a"]])),
        403,
        "FORBIDDEN",
    )
    assert publication_rows(database) == before
    task, _ = publish_ok(client, paper, [records["class_b"]])
    with TestClient(create_app(settings), base_url=ORIGIN, raise_server_exceptions=False) as other:
        login(other, "fixture.teacher.b")
        # The class owner and another current science teacher still cannot manage A's task.
        for suffix in ["", "/collection"]:
            assert_error(
                other.get(API + f"/teacher/tasks/{task['taskId']}" + suffix),
                404,
                "RESOURCE_NOT_FOUND",
            )
        assert_error(
            other.post(
                API + f"/teacher/tasks/{task['taskId']}/close",
                headers=headers(bootstrap(other)["csrfToken"]),
            ),
            404,
            "RESOURCE_NOT_FOUND",
        )
        assert read_ok(other, "/teacher/tasks", "TeacherTaskPage")["total"] == 0
        assert_error(
            request_write(
                other, "POST", "/teacher/tasks", publish_body(paper, [records["class_b"]])
            ),
            404,
            "RESOURCE_NOT_FOUND",
        )


@pytest.mark.parametrize("relationship", ["ended", "future"])
def test_only_current_subject_relationship_can_publish(client, database, records, relationship):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.class_members SET left_at=clock_timestamp() WHERE class_id=%s AND user_id=%s AND subject='科学' AND left_at IS NULL",
            (records["class_a"], records["teacher_a"]),
        )
    if relationship == "future":
        teach(database, records["teacher_a"], records["class_a"], future=True)
    assert_error(
        request_write(client, "POST", "/teacher/tasks", publish_body(paper, [records["class_a"]])),
        404,
        "RESOURCE_NOT_FOUND",
    )
    assert snapshot_rows(database, "SELECT id FROM public.tasks") == []


@pytest.mark.parametrize(
    "scope", ["empty", "only-disabled", "future-student", "cross-year", "archived", "foreign-class"]
)
def test_invalid_class_and_student_scopes_reject_whole_publication(
    client, database, records, scope
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    expected_status, expected_code = 409, "SCOPE_CONFLICT"
    target = create_class(client, year="2027-2028" if scope == "cross-year" else "2026-2027")
    teach(database, records["teacher_a"], target["id"])
    if scope not in {"empty", "foreign-class"}:
        students = add_students(database, target["id"])
        with database.connect() as connection:
            if scope == "only-disabled":
                connection.execute(
                    "UPDATE public.users SET status='disabled' WHERE id=%s", (students[0],)
                )
            elif scope == "future-student":
                # Replace the ended membership rather than altering its immutable identity.
                connection.execute(
                    "UPDATE public.class_members SET left_at=clock_timestamp() WHERE user_id=%s AND left_at IS NULL",
                    (students[0],),
                )
                connection.execute(
                    "INSERT INTO public.class_members(class_id,user_id,joined_at) VALUES(%s,%s,clock_timestamp()+interval '1 day')",
                    (target["id"], students[0]),
                )
            elif scope == "archived":
                connection.execute(
                    "UPDATE public.classes SET status='archived' WHERE id=%s", (target["id"],)
                )
                expected_code = "STATE_CONFLICT"
    targets = [records["class_a"], target["id"]]
    if scope == "foreign-class":
        targets = [records["class_a"], records["class_private"]]
        expected_status, expected_code = 404, "RESOURCE_NOT_FOUND"
    before = publication_rows(database)
    assert_error(
        request_write(client, "POST", "/teacher/tasks", publish_body(paper, targets)),
        expected_status,
        expected_code,
    )
    assert publication_rows(database) == before


def test_duplicate_student_in_two_target_classes_is_not_silently_deduplicated(
    client, database, records
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    # Simulate a pre-existing bad import in this disposable database; restore the trigger
    # before exercising the API so no application rule is bypassed by the request.
    with database.connect() as connection:
        connection.execute("ALTER TABLE public.class_members DISABLE TRIGGER class_members_guard")
        connection.execute(
            "INSERT INTO public.class_members(class_id,user_id) VALUES(%s,%s)",
            (records["class_b"], records["student"]),
        )
        connection.execute("ALTER TABLE public.class_members ENABLE TRIGGER class_members_guard")
    before = publication_rows(database)
    assert_error(
        request_write(
            client,
            "POST",
            "/teacher/tasks",
            publish_body(paper, [records["class_a"], records["class_b"]]),
        ),
        409,
        "SCOPE_CONFLICT",
    )
    assert publication_rows(database) == before


def test_collection_statistics_distinguish_zero_pending_and_unsubmitted_with_common_scope(
    client, database, records
):
    login(client)
    extra = add_students(database, records["class_a"], count=4)
    paper = create_paper(client, [new_item(order=1, score=5), new_item("judge", order=2, score=5)])[
        "paper"
    ]
    task, _ = publish_ok(client, paper, [records["class_a"], records["class_b"]])
    recipient_ids = seed_recipient_answers(
        database,
        task,
        paper,
        draft_ids=[extra[0]],
        submitted_scores={extra[1]: [0, 0], extra[2]: [2, 3], extra[3]: [0, None]},
    )
    collection = read_ok(client, f"/teacher/tasks/{task['taskId']}/collection", "CollectionPage")
    assert collection["total"] == 6
    assert collection["progress"] == {
        "expected": 6,
        "submitted": 3,
        "pending": 1,
        "graded": 2,
        "questionCount": 2,
        "pendingAnswers": 1,
        "gradedAnswers": 5,
    }
    rows = {row["taskStudentId"]: row for row in collection["items"]}
    assert rows[str(recipient_ids[str(extra[1])])]["totalScore"] == 0
    assert rows[str(recipient_ids[str(extra[1])])]["gradingStatus"] == "graded"
    assert rows[str(recipient_ids[str(extra[2])])]["totalScore"] == 5
    assert rows[str(recipient_ids[str(extra[3])])]["totalScore"] is None
    assert rows[str(recipient_ids[str(extra[3])])]["gradingStatus"] == "pending"
    draft = rows[str(recipient_ids[str(extra[0])])]
    assert draft["answerStatus"] == "draft" and draft["gradingStatus"] == "not_submitted"
    assert draft["totalScore"] is None and draft["gradedCount"] == 0
    assert not any(
        key in row
        for row in rows.values()
        for key in ["answer", "answers", "answerContent", "gradingDraft", "answerId"]
    )
    filtered = read_ok(
        client,
        f"/teacher/tasks/{task['taskId']}/collection",
        "CollectionPage",
        classId=str(records["class_a"]),
        gradingStatus="graded",
        pageSize=1,
    )
    assert filtered["total"] == 2 and len(filtered["items"]) == 1
    assert filtered["progress"] == {**collection["progress"], "expected": 5}
    assert filtered["scope"] == {"taskId": task["taskId"], "classId": str(records["class_a"])}
    searched = read_ok(
        client,
        f"/teacher/tasks/{task['taskId']}/collection",
        "CollectionPage",
        classId=str(records["class_a"]),
        keyword="根本不存在的姓名",
        answerStatus="submitted",
    )
    assert searched["items"] == [] and searched["total"] == 0
    assert searched["progress"] == filtered["progress"]
    detail = read_ok(client, f"/teacher/tasks/{task['taskId']}", "TeacherTaskDetail")
    assert detail["progress"] == collection["progress"]
    listed = read_ok(client, "/teacher/tasks", "TeacherTaskPage", classId=str(records["class_b"]))
    assert listed["items"][0]["progress"] == collection["progress"]


def test_close_is_idempotent_without_body_and_preserves_existing_answers(client, database, records):
    login(client)
    paper = create_paper(client, [new_item(score=5)])["paper"]
    task, _ = publish_ok(client, paper, [records["class_a"], records["class_b"]])
    seed_recipient_answers(
        database,
        task,
        paper,
        draft_ids=[records["student"]],
        submitted_scores={records["student_b"]: [0]},
    )
    recipients_before = snapshot_rows(database, "SELECT * FROM public.task_students ORDER BY id")
    answers_before = snapshot_rows(database, "SELECT * FROM public.answer_records ORDER BY id")
    response = client.post(
        API + f"/teacher/tasks/{task['taskId']}/close",
        headers=headers(bootstrap(client)["csrfToken"]),
    )
    assert response.status_code == 200, response.text
    assert_contract(response, "CloseTaskResult")
    closed = response.json()
    before = publication_rows(database)
    repeated = client.post(
        API + f"/teacher/tasks/{task['taskId']}/close",
        headers=headers(bootstrap(client)["csrfToken"]),
    )
    assert repeated.status_code == 200 and repeated.json() == closed
    assert publication_rows(database) == before
    before_by_student = {row["student_id"]: row for row in recipients_before}
    after_by_student = {row["student_id"]: row for row in before["task_students"]}
    assert after_by_student[records["student_b"]] == before_by_student[records["student_b"]]
    collected = after_by_student[records["student"]]
    assert collected["status"] == "submitted" and collected["submission_source"] == "teacher_close"
    assert collected["saved_at"] == before_by_student[records["student"]]["saved_at"]
    assert (
        snapshot_rows(database, "SELECT * FROM public.answer_records ORDER BY id") == answers_before
    )
    assert_error(
        request_write(client, "POST", f"/teacher/tasks/{task['taskId']}/close", {}),
        422,
        "VALIDATION_ERROR",
    )
