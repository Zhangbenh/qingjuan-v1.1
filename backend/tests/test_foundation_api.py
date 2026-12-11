from __future__ import annotations

import hashlib
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from threading import Barrier

from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, FormatChecker
from psycopg.conninfo import make_conninfo
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from app.main import create_app

from .support import NEW_PASSWORD, ORIGIN, PASSWORD, ROOT

COOKIE = "qj_session"
API = "/api/v1"


def bootstrap(client):
    response = client.get(API + "/me")
    assert response.status_code == 200, response.text
    return response.json()


def headers(csrf, **extra):
    return {"Origin": ORIGIN, "X-CSRF-Token": csrf, **extra}


def login(client, login_name="fixture.teacher.a", password=PASSWORD):
    anonymous = bootstrap(client)
    response = client.post(
        API + "/auth/login",
        headers=headers(anonymous["csrfToken"]),
        json={"loginName": login_name, "password": password},
    )
    assert response.status_code == 200, response.text
    return response.json()


def use_cookie(client, token):
    client.cookies.clear()
    client.cookies.set(COOKIE, token, domain="127.0.0.1", path="/")


def session_row(database, token):
    digest = hashlib.sha256(token.encode()).hexdigest()
    with database.connect() as connection:
        return connection.execute(
            "SELECT * FROM auth.sessions WHERE token_hash=%s", (digest,)
        ).fetchone()


def assert_error(response, status, code):
    assert response.status_code == status, response.text
    body = response.json()
    assert body["error"]["code"] == code, body
    assert body["traceId"] == response.headers["x-trace-id"]
    assert response.headers.get("cache-control") == "no-store"
    assert_contract(response, "ErrorResponse")
    return body


def assert_contract(response, schema):
    spec = json.loads((ROOT / "docs/openapi.json").read_text(), parse_float=Decimal)
    uri = "https://qingjuan.invalid/contracts/openapi.json"
    registry = Registry().with_resource(
        uri, Resource.from_contents(spec, default_specification=DRAFT202012)
    )
    Draft202012Validator(
        {"$ref": uri + "#/components/schemas/" + schema},
        registry=registry,
        format_checker=FormatChecker(),
    ).validate(json.loads(response.text, parse_float=Decimal))


def test_bootstrap_reuses_anonymous_cookie_and_has_no_business_side_effects(client, database):
    first = client.get(API + "/me")
    assert first.status_code == 200
    assert_contract(first, "AuthState")
    first_token = client.cookies.get(COOKIE)
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}", first_token)
    cookie_header = first.headers["set-cookie"].lower()
    assert "httponly" in cookie_header
    assert "samesite=lax" in cookie_header
    assert "path=/" in cookie_header
    assert "domain=" not in cookie_header
    assert "secure" not in cookie_header
    assert first.json()["authenticated"] is False
    second = client.get(API + "/me")
    assert second.json()["csrfToken"] == first.json()["csrfToken"]
    assert client.cookies.get(COOKIE) == first_token
    row = session_row(database, first_token)
    assert row["user_id"] is None
    assert row["token_hash"] != first_token
    assert len(row["token_hash"]) == 64
    assert row["idle_expires_at"] == row["absolute_expires_at"]
    assert row["absolute_expires_at"] - row["created_at"] == timedelta(minutes=15)
    with database.connect() as connection:
        assert (
            connection.execute("SELECT count(*) AS n FROM public.task_students").fetchone()["n"]
            == 0
        )
        assert (
            connection.execute("SELECT count(*) AS n FROM public.answer_records").fetchone()["n"]
            == 0
        )


def test_login_rotates_credentials_and_me_does_not_touch_user_or_class(client, database, records):
    anonymous = bootstrap(client)
    anonymous_token = client.cookies.get(COOKIE)
    with database.connect() as connection:
        before_user = connection.execute(
            "SELECT updated_at FROM public.users WHERE id=%s", (records["teacher_a"],)
        ).fetchone()
        before_class = connection.execute(
            "SELECT updated_at FROM public.classes WHERE id=%s", (records["class_a"],)
        ).fetchone()
    response = client.post(
        API + "/auth/login",
        headers=headers(anonymous["csrfToken"]),
        json={"loginName": "FIXTURE.TEACHER.A", "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    assert_contract(response, "AuthenticatedState")
    authenticated = response.json()
    token = client.cookies.get(COOKIE)
    assert token != anonymous_token
    assert authenticated["csrfToken"] != anonymous["csrfToken"]
    assert authenticated["user"]["id"] == str(records["teacher_a"])
    assert authenticated["user"]["currentClass"] is None
    assert "passwordHash" not in json.dumps(authenticated)
    assert session_row(database, anonymous_token)["revoked_at"] is not None
    assert session_row(database, token)["user_id"] == records["teacher_a"]
    me = client.get(API + "/me")
    assert_contract(me, "AuthenticatedState")
    with database.connect() as connection:
        assert (
            connection.execute(
                "SELECT updated_at FROM public.users WHERE id=%s", (records["teacher_a"],)
            ).fetchone()
            == before_user
        )
        assert (
            connection.execute(
                "SELECT updated_at FROM public.classes WHERE id=%s", (records["class_a"],)
            ).fetchone()
            == before_class
        )


def test_login_failure_does_not_reveal_missing_wrong_or_disabled_accounts(client):
    csrf = bootstrap(client)["csrfToken"]
    bodies = []
    for name, password in [
        ("fixture.missing", PASSWORD),
        ("fixture.teacher.a", "incorrect password"),
        ("fixture.student.disabled", PASSWORD),
    ]:
        response = client.post(
            API + "/auth/login",
            headers=headers(csrf),
            json={"loginName": name, "password": password},
        )
        bodies.append(assert_error(response, 401, "INVALID_CREDENTIALS")["error"])
    assert bodies[0] == bodies[1] == bodies[2]
    assert bootstrap(client)["authenticated"] is False


def test_login_requires_bootstrap_and_authenticated_browser_cannot_switch_silently(client):
    response = client.post(
        API + "/auth/login",
        headers=headers("A" * 43),
        json={"loginName": "fixture.teacher.a", "password": PASSWORD},
    )
    assert_error(response, 403, "CSRF_INVALID")
    state = login(client)
    response = client.post(
        API + "/auth/login",
        headers=headers(state["csrfToken"]),
        json={"loginName": "fixture.teacher.b", "password": PASSWORD},
    )
    assert_error(response, 409, "ALREADY_AUTHENTICATED")
    assert bootstrap(client)["user"]["loginName"] == "fixture.teacher.a"


def test_protected_reads_bind_a_supplied_token_to_the_current_browser_session(
    client, database, records
):
    first = login(client)
    assert client.post(API + "/auth/logout", headers=headers(first["csrfToken"])).status_code == 200
    second = login(client, "fixture.teacher.b")
    current_cookie = client.cookies.get(COOKIE)
    last_seen = session_row(database, current_cookie)["last_seen_at"]
    path = API + "/teacher/classes"

    # The tab still has the first account's token while the shared cookie belongs to the second.
    for token_headers in [
        [("X-CSRF-Token", first["csrfToken"])],
        [("X-CSRF-Token", "")],
        [("X-CSRF-Token", second["csrfToken"]), ("X-CSRF-Token", second["csrfToken"])],
    ]:
        rejected = client.get(path, headers=token_headers)
        assert_error(rejected, 403, "CSRF_INVALID")
        assert "set-cookie" not in rejected.headers
        assert client.cookies.get(COOKIE) == current_cookie
    assert session_row(database, current_cookie)["last_seen_at"] == last_seen

    # Identity recovery and reads from older clients still work without an explicit binding.
    assert bootstrap(client)["user"]["id"] == str(records["teacher_b"])
    legacy = client.get(path)
    current = client.get(path, headers={"X-CSRF-Token": second["csrfToken"]})
    assert current.status_code == legacy.status_code == 200
    assert current.json() == legacy.json()
    assert {row["id"] for row in current.json()["items"]} == {str(records["class_b"])}


def test_expired_anonymous_login_is_csrf_failure_before_password_validation(client, database):
    state = bootstrap(client)
    token = client.cookies.get(COOKIE)
    now = datetime.now(UTC)
    with database.connect() as connection:
        connection.execute(
            "UPDATE auth.sessions SET created_at=%s,last_seen_at=%s,"
            "idle_expires_at=%s,absolute_expires_at=%s WHERE token_hash=%s",
            (
                now - timedelta(hours=1),
                now - timedelta(hours=1),
                now - timedelta(minutes=1),
                now - timedelta(minutes=1),
                hashlib.sha256(token.encode()).hexdigest(),
            ),
        )
    response = client.post(
        API + "/auth/login",
        headers=headers(state["csrfToken"]),
        json={"loginName": "fixture.teacher.a", "password": PASSWORD},
    )
    assert_error(response, 403, "CSRF_INVALID")
    assert login(client)["authenticated"] is True


def test_idle_renewal_does_not_cross_absolute_deadline(client, database):
    login(client)
    token = client.cookies.get(COOKIE)
    now = datetime.now(UTC)
    created = now - timedelta(hours=11, minutes=59)
    absolute = created + timedelta(hours=12)
    with database.connect() as connection:
        connection.execute(
            "UPDATE auth.sessions SET created_at=%s,authenticated_at=%s,last_seen_at=%s,"
            "idle_expires_at=%s,absolute_expires_at=%s WHERE token_hash=%s",
            (
                created,
                created,
                now - timedelta(minutes=1),
                now + timedelta(seconds=30),
                absolute,
                hashlib.sha256(token.encode()).hexdigest(),
            ),
        )
    assert bootstrap(client)["authenticated"] is True
    renewed = session_row(database, token)
    assert renewed["idle_expires_at"] == absolute
    assert renewed["absolute_expires_at"] == absolute


def test_logout_revokes_current_cookie_and_retry_is_successful(client, database):
    state = login(client)
    old_token = client.cookies.get(COOKIE)
    response = client.post(API + "/auth/logout", headers=headers(state["csrfToken"]))
    assert response.status_code == 200
    assert_contract(response, "LoggedOut")
    assert client.cookies.get(COOKIE) is None
    assert session_row(database, old_token)["revoked_at"] is not None
    assert client.post(API + "/auth/logout", headers={"Origin": ORIGIN}).json() == {
        "authenticated": False
    }
    use_cookie(client, old_token)
    assert_error(client.get(API + "/teacher/classes"), 401, "SESSION_REVOKED")
    assert bootstrap(client)["authenticated"] is False


def test_logout_does_not_revoke_other_independent_login(client, database):
    first = login(client)
    first_token = client.cookies.get(COOKIE)
    client.cookies.clear()
    second = login(client)
    second_token = client.cookies.get(COOKIE)
    response = client.post(API + "/auth/logout", headers=headers(second["csrfToken"]))
    assert response.status_code == 200
    assert session_row(database, second_token)["revoked_at"] is not None
    assert session_row(database, first_token)["revoked_at"] is None
    use_cookie(client, first_token)
    assert bootstrap(client)["csrfToken"] == first["csrfToken"]


def test_change_password_revokes_every_login_and_old_password_fails(client, database):
    login(client)
    first_token = client.cookies.get(COOKIE)
    client.cookies.clear()
    second = login(client)
    second_token = client.cookies.get(COOKIE)
    response = client.put(
        API + "/me/password",
        headers=headers(second["csrfToken"]),
        json={"currentPassword": PASSWORD, "newPassword": NEW_PASSWORD},
    )
    assert response.status_code == 200, response.text
    assert_contract(response, "PasswordChanged")
    assert client.cookies.get(COOKIE) is None
    for token in [first_token, second_token]:
        assert session_row(database, token)["revoked_at"] is not None
        use_cookie(client, token)
        assert_error(client.get(API + "/teacher/classes"), 401, "SESSION_REVOKED")
    client.cookies.clear()
    csrf = bootstrap(client)["csrfToken"]
    failed = client.post(
        API + "/auth/login",
        headers=headers(csrf),
        json={"loginName": "fixture.teacher.a", "password": PASSWORD},
    )
    assert_error(failed, 401, "INVALID_CREDENTIALS")
    assert login(client, password=NEW_PASSWORD)["authenticated"] is True


def test_wrong_current_password_and_invalid_new_password_leave_state_unchanged(client, database):
    state = login(client)
    token = client.cookies.get(COOKIE)
    with database.connect() as connection:
        before = connection.execute(
            "SELECT password_hash,updated_at FROM public.users WHERE login_name='fixture.teacher.a'"
        ).fetchone()
    wrong = client.put(
        API + "/me/password",
        headers=headers(state["csrfToken"]),
        json={"currentPassword": "incorrect", "newPassword": NEW_PASSWORD},
    )
    assert_error(wrong, 422, "CURRENT_PASSWORD_INVALID")
    for new in ["short", PASSWORD]:
        response = client.put(
            API + "/me/password",
            headers=headers(state["csrfToken"]),
            json={"currentPassword": PASSWORD, "newPassword": new},
        )
        assert_error(response, 422, "VALIDATION_ERROR")
    assert session_row(database, token)["revoked_at"] is None
    with database.connect() as connection:
        assert (
            connection.execute(
                "SELECT password_hash,updated_at FROM public.users WHERE login_name='fixture.teacher.a'"
            ).fetchone()
            == before
        )


def test_password_spaces_and_unicode_are_preserved(client):
    state = login(client)
    new_password = "  新密码保留两端空格与文字2026  "
    response = client.put(
        API + "/me/password",
        headers=headers(state["csrfToken"]),
        json={"currentPassword": PASSWORD, "newPassword": new_password},
    )
    assert response.status_code == 200, response.text
    assert login(client, password=new_password)["authenticated"] is True


def test_origin_csrf_and_referer_rules(client):
    state = login(client)
    for request_headers, error in [
        ({"Origin": ORIGIN}, "CSRF_INVALID"),
        (headers("wrong"), "CSRF_INVALID"),
        (headers(state["csrfToken"], Origin="https://evil.invalid"), "ORIGIN_NOT_ALLOWED"),
        ({"X-CSRF-Token": state["csrfToken"]}, "ORIGIN_NOT_ALLOWED"),
        (
            headers(state["csrfToken"], Origin="null", Referer=ORIGIN + "/live/account"),
            "ORIGIN_NOT_ALLOWED",
        ),
    ]:
        assert_error(client.post(API + "/auth/logout", headers=request_headers), 403, error)
        assert bootstrap(client)["authenticated"] is True
    response = client.post(
        API + "/auth/logout",
        headers={"Referer": ORIGIN + "/live/account", "X-CSRF-Token": state["csrfToken"]},
    )
    assert response.status_code == 200


def test_input_route_errors_have_the_public_format(client):
    csrf = bootstrap(client)["csrfToken"]
    invalid = client.post(
        API + "/auth/login",
        headers={**headers(csrf), "Content-Type": "application/json"},
        content="{",
    )
    assert_error(invalid, 400, "INVALID_JSON")
    extra = client.post(
        API + "/auth/login",
        headers=headers(csrf),
        json={"loginName": "fixture.teacher.a", "password": PASSWORD, "role": "teacher"},
    )
    assert_error(extra, 422, "VALIDATION_ERROR")
    assert_error(client.get(API + "/does-not-exist"), 404, "RESOURCE_NOT_FOUND")
    method = client.get(API + "/auth/login")
    assert_error(method, 405, "METHOD_NOT_ALLOWED")
    assert "POST" in method.headers["allow"]
    unsupported = client.post(
        API + "/auth/login",
        headers={**headers(csrf), "Content-Type": "text/plain"},
        content="not-json",
    )
    assert_error(unsupported, 415, "UNSUPPORTED_MEDIA_TYPE")


def test_validation_and_logs_do_not_echo_sensitive_values(client, caplog):
    caplog.set_level(logging.INFO)
    state = login(client)
    token = client.cookies.get(COOKIE)
    secret = "Never echo this fixture secret 2026!"
    response = client.put(
        API + "/me/password",
        headers=headers(state["csrfToken"]),
        json={"currentPassword": {"private": secret}, "newPassword": NEW_PASSWORD},
    )
    assert_error(response, 422, "VALIDATION_ERROR")
    for value in [secret, PASSWORD, NEW_PASSWORD, token, state["csrfToken"]]:
        assert value not in response.text
        assert value not in caplog.text


def test_teacher_class_scope_counts_pagination_and_no_duplicate_subjects(client, records):
    login(client)
    response = client.get(API + "/teacher/classes")
    assert response.status_code == 200
    assert_contract(response, "ClassPage")
    body = response.json()
    assert body["total"] == 3
    assert [row["id"] for row in body["items"]] == [
        str(records["class_a"]),
        str(records["class_b"]),
        str(records["class_private"]),
    ]
    class_a, class_b, _private = body["items"]
    assert (class_a["studentCount"], class_a["eligibleStudentCount"]) == (2, 1)
    assert (class_b["studentCount"], class_b["eligibleStudentCount"]) == (1, 1)
    assert "manageRoster" in class_a["allowedActions"]
    assert "manageRoster" in class_b["allowedActions"]
    assert "resetStudentPassword" in class_a["allowedActions"]
    page = client.get(API + "/teacher/classes", params={"page": 2, "pageSize": 1}).json()
    assert (page["page"], page["pageSize"], page["total"]) == (2, 1, 3)
    assert [row["id"] for row in page["items"]] == [str(records["class_b"])]
    managed = client.get(API + "/teacher/classes", params={"scope": "managed"}).json()
    assert [row["id"] for row in managed["items"]] == [
        str(records["class_a"]),
        str(records["class_b"]),
        str(records["class_private"]),
    ]
    assert client.get(API + "/teacher/classes", params={"scope": "teaching"}).json()["total"] == 2
    assert client.get(API + "/teacher/classes", params={"keyword": "独立"}).json()["total"] == 1
    for query in [{"gradeLevel": 6}, {"schoolYear": "2025-2026"}]:
        assert client.get(API + "/teacher/classes", params=query).json()["total"] == 0
    assert_error(
        client.get(API + "/teacher/classes", params={"teacherId": str(records["teacher_b"])}),
        422,
        "VALIDATION_ERROR",
    )
    assert_error(
        client.get(API + "/teacher/classes", params={"schoolYear": "2026-2028"}),
        422,
        "VALIDATION_ERROR",
    )


def test_second_teacher_and_empty_teacher_have_independent_ranges(client, records):
    login(client, "fixture.teacher.b")
    visible = client.get(API + "/teacher/classes").json()
    assert {row["id"] for row in visible["items"]} == {str(records["class_b"])}
    assert "resetStudentPassword" in visible["items"][0]["allowedActions"]
    assert "manageRoster" not in visible["items"][0]["allowedActions"]
    archived = client.get(API + "/teacher/classes", params={"status": "archived"}).json()
    assert archived["items"] == []
    client.cookies.clear()
    login(client, "fixture.teacher.empty")
    assert client.get(API + "/teacher/classes").json() == {
        "items": [],
        "page": 1,
        "pageSize": 20,
        "total": 0,
    }


def test_class_page_past_the_end_keeps_authorized_total(client):
    login(client)
    response = client.get(API + "/teacher/classes", params={"page": 99, "pageSize": 1})
    assert response.status_code == 200
    assert_contract(response, "ClassPage")
    assert response.json() == {"items": [], "page": 99, "pageSize": 1, "total": 3}


def test_anonymous_and_student_cannot_read_teacher_classes(client, records):
    assert_error(client.get(API + "/teacher/classes"), 401, "SESSION_REQUIRED")
    state = login(client, "fixture.student")
    assert state["user"]["role"] == "student"
    assert state["user"]["currentClass"]["id"] == str(records["class_a"])
    assert_error(client.get(API + "/teacher/classes"), 403, "FORBIDDEN")


def test_account_disabled_after_login_is_rejected_and_old_session_not_revived(
    client, database, records
):
    login(client, "fixture.student")
    token = client.cookies.get(COOKIE)
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.users SET status='disabled' WHERE id=%s", (records["student"],)
        )
    response = client.get(API + "/teacher/classes")
    assert_error(response, 403, "ACCOUNT_DISABLED")
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.users SET status='active' WHERE id=%s", (records["student"],)
        )
    use_cookie(client, token)
    response = client.get(API + "/teacher/classes")
    assert response.status_code == 401, response.text
    assert response.json()["error"]["code"] in {"SESSION_REQUIRED", "SESSION_REVOKED"}


def test_idle_and_absolute_expiry_reject_old_cookie_and_me_reboots_anonymous(client, database):
    for absolute in [False, True]:
        client.cookies.clear()
        login(client)
        token = client.cookies.get(COOKIE)
        now = datetime.now(UTC)
        created = now - timedelta(hours=13 if absolute else 2)
        last_seen = now - timedelta(hours=1)
        expiry = now - timedelta(minutes=1)
        absolute_expiry = expiry if absolute else now + timedelta(hours=10)
        with database.connect() as connection:
            connection.execute(
                "UPDATE auth.sessions SET created_at=%s,authenticated_at=%s,last_seen_at=%s,"
                "idle_expires_at=%s,absolute_expires_at=%s WHERE token_hash=%s",
                (
                    created,
                    created,
                    last_seen,
                    expiry,
                    absolute_expiry,
                    hashlib.sha256(token.encode()).hexdigest(),
                ),
            )
        assert_error(client.get(API + "/teacher/classes"), 401, "SESSION_EXPIRED")
        state = bootstrap(client)
        assert state["authenticated"] is False
        assert state["user"] is None
        assert client.cookies.get(COOKIE) != token


def test_database_session_survives_service_restart(settings, database):
    with TestClient(create_app(settings), base_url=ORIGIN) as first:
        state = login(first)
        token = first.cookies.get(COOKIE)
    with TestClient(create_app(settings), base_url=ORIGIN) as second:
        use_cookie(second, token)
        assert bootstrap(second)["user"]["id"] == state["user"]["id"]
        second.post(API + "/auth/logout", headers=headers(state["csrfToken"]))
    with TestClient(create_app(settings), base_url=ORIGIN) as third:
        use_cookie(third, token)
        assert_error(third.get(API + "/teacher/classes"), 401, "SESSION_REVOKED")


def test_health_does_not_create_or_extend_sessions(client, database):
    with database.connect() as connection:
        before = connection.execute("SELECT count(*) AS n FROM auth.sessions").fetchone()["n"]
    for path in ["/health/live", "/health/ready"]:
        response = client.get(path)
        assert response.status_code == 200, response.text
        assert "set-cookie" not in response.headers
    with database.connect() as connection:
        assert (
            connection.execute("SELECT count(*) AS n FROM auth.sessions").fetchone()["n"] == before
        )
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_login_account_limit_is_case_insensitive_and_has_retry_after(client, app):
    clock = [0.0]
    app.state.auth.limiter.clock = lambda: clock[0]
    csrf = bootstrap(client)["csrfToken"]
    for index in range(5):
        name = "fixture.teacher.a" if index % 2 else "FIXTURE.TEACHER.A"
        response = client.post(
            API + "/auth/login",
            headers=headers(csrf),
            json={"loginName": name, "password": "incorrect"},
        )
        assert_error(response, 401, "INVALID_CREDENTIALS")
    limited = client.post(
        API + "/auth/login",
        headers=headers(csrf),
        json={"loginName": "fixture.teacher.a", "password": PASSWORD},
    )
    body = assert_error(limited, 429, "RATE_LIMITED")
    assert 1 <= int(limited.headers["retry-after"]) <= 300
    assert body["error"]["retryAfterSeconds"] == int(limited.headers["retry-after"])
    clock[0] = 301.0
    response = client.post(
        API + "/auth/login",
        headers=headers(csrf),
        json={"loginName": "fixture.teacher.a", "password": PASSWORD},
    )
    assert response.status_code == 200


def test_oversized_login_is_rejected_before_processing(client, settings):
    csrf = bootstrap(client)["csrfToken"]
    response = client.post(
        API + "/auth/login",
        headers={**headers(csrf), "Content-Type": "application/json"},
        content=b" " * (settings.max_body_bytes + 1),
    )
    assert_error(response, 413, "PAYLOAD_TOO_LARGE")


def test_failed_session_revocation_rolls_back_password_and_sessions(client, database, monkeypatch):
    from app.modules.auth import repository

    state = login(client)
    token = client.cookies.get(COOKIE)
    with database.connect() as connection:
        before = connection.execute(
            "SELECT password_hash,updated_at FROM public.users WHERE login_name='fixture.teacher.a'"
        ).fetchone()

    def fail_revocation(*args, **kwargs):
        raise RuntimeError("fixture transactional failure")

    with monkeypatch.context() as patch:
        patch.setattr(repository, "revoke_user_sessions", fail_revocation)
        response = client.put(
            API + "/me/password",
            headers=headers(state["csrfToken"]),
            json={"currentPassword": PASSWORD, "newPassword": NEW_PASSWORD},
        )
    assert_error(response, 500, "INTERNAL_ERROR")
    with database.connect() as connection:
        assert (
            connection.execute(
                "SELECT password_hash,updated_at FROM public.users WHERE login_name='fixture.teacher.a'"
            ).fetchone()
            == before
        )
    assert session_row(database, token)["revoked_at"] is None
    assert bootstrap(client)["authenticated"] is True


def test_ip_limit_cannot_be_bypassed_with_forwarded_header(settings):
    limited_settings = replace(settings, rate_ip_limit=2, rate_account_limit=100)
    with TestClient(
        create_app(limited_settings), base_url=ORIGIN, raise_server_exceptions=False
    ) as client:
        csrf = bootstrap(client)["csrfToken"]
        for index in range(2):
            response = client.post(
                API + "/auth/login",
                headers=headers(csrf, **{"X-Forwarded-For": f"192.0.2.{index + 1}"}),
                json={"loginName": f"missing.{index}", "password": PASSWORD},
            )
            assert_error(response, 401, "INVALID_CREDENTIALS")
        response = client.post(
            API + "/auth/login",
            headers=headers(csrf, **{"X-Forwarded-For": "198.51.100.99"}),
            json={"loginName": "another.missing", "password": PASSWORD},
        )
        assert_error(response, 429, "RATE_LIMITED")


def test_database_unavailable_is_503_instead_of_fake_anonymous_success(settings):
    unavailable = replace(
        settings,
        db_dsn=make_conninfo(
            host="127.0.0.1", port=1, dbname="unavailable", user="nobody", connect_timeout=1
        ),
    )
    with TestClient(
        create_app(unavailable), base_url=ORIGIN, raise_server_exceptions=False
    ) as client:
        assert client.get("/health/live").status_code == 200
        assert_error(client.get("/health/ready"), 503, "DEPENDENCY_UNAVAILABLE")
        assert_error(client.get(API + "/me"), 503, "DEPENDENCY_UNAVAILABLE")


def test_old_password_login_racing_password_change_cannot_leave_valid_old_session(
    settings, database
):
    barrier = Barrier(2)
    with TestClient(
        create_app(settings), base_url=ORIGIN, raise_server_exceptions=False
    ) as current:
        state = login(current)
        with TestClient(
            create_app(settings), base_url=ORIGIN, raise_server_exceptions=False
        ) as contender:
            csrf = bootstrap(contender)["csrfToken"]

            def change_password():
                barrier.wait(timeout=5)
                return current.put(
                    API + "/me/password",
                    headers=headers(state["csrfToken"]),
                    json={"currentPassword": PASSWORD, "newPassword": NEW_PASSWORD},
                )

            def old_password_login():
                barrier.wait(timeout=5)
                return contender.post(
                    API + "/auth/login",
                    headers=headers(csrf),
                    json={"loginName": "fixture.teacher.a", "password": PASSWORD},
                )

            with ThreadPoolExecutor(max_workers=2) as executor:
                changed = executor.submit(change_password)
                attempted = executor.submit(old_password_login)
                change_response, attempt_response = (
                    changed.result(timeout=15),
                    attempted.result(timeout=15),
                )
            assert change_response.status_code == 200, change_response.text
            assert attempt_response.status_code in {200, 401}, attempt_response.text
            if attempt_response.status_code == 200:
                token = contender.cookies.get(COOKIE)
                assert session_row(database, token)["revoked_at"] is not None
            else:
                assert_error(attempt_response, 401, "INVALID_CREDENTIALS")
            denied = contender.get(API + "/teacher/classes")
            assert denied.status_code == 401, denied.text
            assert denied.json()["error"]["code"] in {"SESSION_REQUIRED", "SESSION_REVOKED"}
    with database.connect() as connection:
        password_hash = connection.execute(
            "SELECT password_hash FROM public.users WHERE login_name='fixture.teacher.a'"
        ).fetchone()["password_hash"]
        assert PasswordHasher().verify(password_hash, NEW_PASSWORD)
