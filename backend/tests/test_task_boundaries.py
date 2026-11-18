from __future__ import annotations

import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

from .paper_support import create_paper, new_item
from .roster_support import read_ok, request_write, snapshot_rows
from .support import ORIGIN
from .task_support import publication_rows, publish_body, publish_ok
from .test_foundation_api import API, assert_error, bootstrap, headers, login


@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/teacher/tasks"),
        ("GET", "/teacher/tasks/{taskId}"),
        ("POST", "/teacher/tasks"),
        ("POST", "/teacher/tasks/{taskId}/close"),
        ("GET", "/teacher/tasks/{taskId}/collection"),
    ],
)
def test_task_routes_require_teacher_before_request_or_object_validation(client, method, path):
    path = path.replace("{taskId}", str(uuid4()))
    anonymous = bootstrap(client)
    response = client.request(
        method,
        API + path,
        headers=headers(anonymous["csrfToken"]),
        **({"json": {}} if method == "POST" else {}),
    )
    assert_error(response, 401, "SESSION_REQUIRED")
    state = login(client, "fixture.student")
    response = client.request(
        method,
        API + path,
        headers=headers(state["csrfToken"]),
        **({"json": {}} if method == "POST" else {}),
    )
    assert_error(response, 403, "FORBIDDEN")


@pytest.mark.parametrize(
    "fault",
    [
        "token-missing",
        "token-date",
        "unknown-field",
        "class-empty",
        "class-101",
        "request-id",
        "body-student",
        "title-blank",
    ],
)
def test_publish_request_rejects_invalid_contract_without_side_effects(
    client, database, records, fault
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    body = publish_body(paper, [records["class_a"]])
    if fault == "token-missing":
        del body["expectedPaperUpdatedAt"]
    elif fault == "token-date":
        body["expectedPaperUpdatedAt"] = "2026-02-30T10:00:00Z"
    elif fault == "unknown-field":
        body["publishedBy"] = str(records["teacher_b"])
    elif fault == "class-empty":
        body["classIds"] = []
    elif fault == "class-101":
        body["classIds"] *= 101
    elif fault == "request-id":
        body["requestId"] = "not-an-id"
    elif fault == "body-student":
        body["students"] = [str(records["student_disabled"])]
    else:
        body["title"] = "   "
    before = publication_rows(database)
    assert_error(request_write(client, "POST", "/teacher/tasks", body), 422, "VALIDATION_ERROR")
    assert publication_rows(database) == before


def test_publish_and_close_share_origin_csrf_json_body_and_method_boundaries(
    client, database, records
):
    state = login(client)
    paper = create_paper(client, [new_item()])["paper"]
    body = publish_body(paper, [records["class_a"]])
    assert_error(
        client.post(
            API + "/teacher/tasks", headers={"X-CSRF-Token": state["csrfToken"]}, json=body
        ),
        403,
        "ORIGIN_NOT_ALLOWED",
    )
    assert_error(
        client.post(API + "/teacher/tasks", headers={"Origin": ORIGIN}, json=body),
        403,
        "CSRF_INVALID",
    )
    assert_error(
        client.post(
            API + "/teacher/tasks",
            headers={**headers(state["csrfToken"]), "Content-Type": "application/json"},
            content="{",
        ),
        400,
        "INVALID_JSON",
    )
    assert_error(
        client.post(
            API + "/teacher/tasks",
            headers={**headers(state["csrfToken"]), "Content-Type": "text/plain"},
            content="invalid",
        ),
        415,
        "UNSUPPORTED_MEDIA_TYPE",
    )
    assert_error(
        client.post(
            API + "/teacher/tasks?teacherId=forged", headers=headers(state["csrfToken"]), json=body
        ),
        422,
        "VALIDATION_ERROR",
    )
    assert snapshot_rows(database, "SELECT id FROM public.tasks") == []
    response = client.post(API + "/teacher/tasks", headers=headers(state["csrfToken"]), json=body)
    assert response.status_code == 201, response.text
    task_id = response.json()["task"]["taskId"]
    assert_error(
        client.post(
            API + f"/teacher/tasks/{task_id}/close", headers={"X-CSRF-Token": state["csrfToken"]}
        ),
        403,
        "ORIGIN_NOT_ALLOWED",
    )
    assert_error(
        client.post(API + f"/teacher/tasks/{task_id}/close", headers={"Origin": ORIGIN}),
        403,
        "CSRF_INVALID",
    )
    assert_error(client.request("GET", API + "/teacher/tasks", json={}), 422, "VALIDATION_ERROR")
    method = client.delete(API + f"/teacher/tasks/{task_id}", headers=headers(state["csrfToken"]))
    assert_error(method, 405, "METHOD_NOT_ALLOWED")
    assert "GET" in method.headers["allow"]
    assert read_ok(client, f"/teacher/tasks/{task_id}", "TeacherTaskDetail")["status"] == "open"


def test_publish_actual_json_size_limit_is_atomic(client, database, records, settings):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    body = publish_body(
        paper, [records["class_a"]], instructions="x" * (settings.max_body_bytes + 1)
    )
    before = publication_rows(database)
    response = client.post(
        API + "/teacher/tasks",
        content=json.dumps(body),
        headers={**headers(bootstrap(client)["csrfToken"]), "Content-Type": "application/json"},
    )
    assert_error(response, 413, "PAYLOAD_TOO_LARGE")
    assert publication_rows(database) == before


@pytest.mark.parametrize(
    "query",
    [
        "page=0",
        "page=1.2",
        "pageSize=101",
        "status=all",
        "schoolYear=2026-2028",
        "gradeLevel=13",
        "classId=bad",
        "from=bad",
        "from=2026-11-12T00:00:00Z&to=2026-11-11T00:00:00Z",
        "page=1&page=2",
        "teacherId=forged",
    ],
)
def test_task_list_rejects_invalid_and_extra_filters(client, query):
    login(client)
    assert_error(client.get(API + "/teacher/tasks?" + query), 422, "VALIDATION_ERROR")


@pytest.mark.parametrize(
    "query",
    [
        "answerStatus=all",
        "gradingStatus=all",
        "pageSize=101",
        "classId=bad",
        "studentId=forged",
        "page=1&page=1",
    ],
)
def test_collection_rejects_invalid_and_extra_filters(client, records, query):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    task, _ = publish_ok(client, paper, [records["class_a"]])
    assert_error(
        client.get(API + f"/teacher/tasks/{task['taskId']}/collection?" + query),
        422,
        "VALIDATION_ERROR",
    )


def test_task_and_collection_scope_are_publisher_owned_not_current_class_visibility(
    client, records, settings
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    task, _ = publish_ok(client, paper, [records["class_a"]])
    assert_error(
        client.get(
            API + f"/teacher/tasks/{task['taskId']}/collection",
            params={"classId": str(records["class_b"])},
        ),
        409,
        "SCOPE_CONFLICT",
    )
    assert_error(client.get(API + f"/teacher/tasks/{uuid4()}"), 404, "RESOURCE_NOT_FOUND")
    assert_error(client.get(API + "/teacher/tasks/not-a-uuid"), 422, "VALIDATION_ERROR")
    with TestClient(
        create_app(settings), base_url=ORIGIN, raise_server_exceptions=False
    ) as unrelated:
        login(unrelated, "fixture.teacher.empty")
        assert_error(
            unrelated.get(API + f"/teacher/tasks/{task['taskId']}"), 404, "RESOURCE_NOT_FOUND"
        )
        # Scoped list filtering does not reveal another teacher's task or class.
        assert (
            read_ok(
                unrelated, "/teacher/tasks", "TeacherTaskPage", classId=str(records["class_a"])
            )["total"]
            == 0
        )
