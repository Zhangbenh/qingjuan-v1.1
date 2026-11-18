from __future__ import annotations

import json

import pytest

from app.request_policy import POLICIES

from .roster_support import read_ok, student_payload
from .support import ROOT
from .test_foundation_api import API, assert_error, bootstrap, headers, login


def test_registered_operations_policy_and_openapi_have_identical_implemented_operation_ids(app):
    spec = json.loads((ROOT / "docs/openapi.json").read_text())
    ids = {f"A{n:02}" for n in range(1, 73)}
    declared = {
        (operation["operationId"], method.upper(), API + path)
        for path, methods in spec["paths"].items()
        for method, operation in methods.items()
        if operation.get("operationId") in ids
    }
    registered = {
        (operation["operationId"], method.upper(), path)
        for path, methods in app.openapi()["paths"].items()
        if path.startswith(API + "/")
        for method, operation in methods.items()
        if method.upper() in {"GET", "POST", "PUT", "PATCH", "DELETE"}
        and operation.get("operationId") in ids
    }
    policy = {
        (item.operation_id, item.method, item.path) for item in POLICIES if item.operation_id in ids
    }
    assert len(declared) == 72
    assert registered == policy == declared


@pytest.mark.parametrize(
    "method,suffix",
    [
        ("GET", ""),
        ("PATCH", ""),
        ("PATCH", "/status"),
        ("GET", "/teachers"),
        ("GET", "/teacher-candidates"),
        ("PUT", "/teachers"),
        ("GET", "/students"),
        ("POST", "/students"),
        ("POST", "/students/join"),
        ("GET", "/students/{studentId}"),
        ("PATCH", "/students/{studentId}"),
        ("POST", "/students/{studentId}/transfer"),
        ("POST", "/students/{studentId}/leave"),
        ("POST", "/students/{studentId}/reset-password"),
    ],
)
def test_dynamic_roster_routes_authenticate_before_invalid_body(client, records, method, suffix):
    anonymous = bootstrap(client)
    path = (
        API
        + f"/teacher/classes/{records['class_a']}"
        + suffix.replace("{studentId}", str(records["student"]))
    )
    kwargs = {"headers": headers(anonymous["csrfToken"])}
    if method != "GET":
        kwargs["json"] = {}
    response = client.request(method, path, **kwargs)
    assert_error(response, 401, "SESSION_REQUIRED")


def test_dynamic_management_route_enforces_http_boundaries(client, records):
    state = login(client)
    path = API + f"/teacher/classes/{records['class_a']}/students"
    payload = student_payload()
    missing_origin = client.post(path, json=payload, headers={"X-CSRF-Token": state["csrfToken"]})
    assert_error(missing_origin, 403, "ORIGIN_NOT_ALLOWED")
    missing_csrf = client.post(path, json=payload, headers={"Origin": "http://127.0.0.1:5173"})
    assert_error(missing_csrf, 403, "CSRF_INVALID")
    malformed = client.post(
        path,
        content="{",
        headers={**headers(state["csrfToken"]), "Content-Type": "application/json"},
    )
    assert_error(malformed, 400, "INVALID_JSON")
    media = client.post(
        path, content="body", headers={**headers(state["csrfToken"]), "Content-Type": "text/plain"}
    )
    assert_error(media, 415, "UNSUPPORTED_MEDIA_TYPE")
    extra_query = client.post(
        path + "?teacherId=forged", json=payload, headers=headers(state["csrfToken"])
    )
    assert_error(extra_query, 422, "VALIDATION_ERROR")
    extra_body = client.post(
        path, json={**payload, "role": "teacher"}, headers=headers(state["csrfToken"])
    )
    assert_error(extra_body, 422, "VALIDATION_ERROR")
    repeated_csrf = client.post(
        path,
        json=payload,
        headers=[
            ("Origin", "http://127.0.0.1:5173"),
            ("X-CSRF-Token", state["csrfToken"]),
            ("X-CSRF-Token", state["csrfToken"]),
        ],
    )
    assert_error(repeated_csrf, 403, "CSRF_INVALID")


def test_dynamic_read_routes_reject_extra_or_duplicate_query_and_bodies(client, records):
    login(client)
    path = f"/teacher/classes/{records['class_a']}"
    read_ok(client, path, "ClassDetail")
    assert_error(client.get(API + path + "?role=teacher"), 422, "VALIDATION_ERROR")
    assert_error(client.get(API + path + "/students?page=1&page=2"), 422, "VALIDATION_ERROR")
    assert_error(client.request("GET", API + path, json={"ignored": True}), 422, "VALIDATION_ERROR")
