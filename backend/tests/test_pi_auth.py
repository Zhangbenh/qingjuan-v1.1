"""Independent Pi auth and shared business authorization, only in disposable databases."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from psycopg.errors import CheckViolation

from app.main import create_app
from app.modules.auth import repository
from app.modules.auth.credentials import PI_COOKIE_SECONDS
from app.modules.auth.service import AuthService
from app.request_policy import POLICIES
from app.security import new_token, token_hash

from .paper_support import create_paper, new_item
from .question_support import image_bytes, question_payload, uploaded_image
from .support import NEW_PASSWORD, PASSWORD, database_manager, verification_database
from .task_support import publish_ok
from .test_foundation_api import API, assert_contract, assert_error, bootstrap, login, session_row

PI = {"X-Qingjuan-Client": "pi"}
COOKIE = "qj_pi_session"


def pi_me(client):
    response = client.get(API + "/pi/me", headers=PI)
    assert response.status_code == 200, response.text
    return response


def pi_headers(client, csrf):
    return {**PI, "Origin": str(client.base_url).rstrip("/"), "X-CSRF-Token": csrf}


def pi_login(client, name="fixture.student", password=PASSWORD):
    state = pi_me(client).json()
    response = client.post(
        API + "/pi/auth/login",
        headers=pi_headers(client, state["csrfToken"]),
        json={"loginName": name, "password": password},
    )
    assert response.status_code == 200, response.text
    return response


def set_pi_last_seen(database, token, seen):
    with database.connect() as connection:
        connection.execute(
            "UPDATE auth.sessions SET created_at=%s,authenticated_at=%s,last_seen_at=%s WHERE token_hash=%s",
            (seen, seen, seen, token_hash(token)),
        )


@pytest.mark.parametrize("offset_us,alive", [(-1, True), (0, False), (1, False)])
def test_pi_server_idle_limit_is_strict_at_exactly_365_days(offset_us, alive):
    seen = datetime(2025, 1, 1, tzinfo=UTC)
    session = {
        "policy": "pi_remembered",
        "user_id": "student",
        "revoked_at": None,
        "last_seen_at": seen,
        "idle_expires_at": None,
        "absolute_expires_at": None,
    }
    now = seen + timedelta(days=365, microseconds=offset_us)
    assert AuthService.alive(session, now) is alive


@pytest.mark.parametrize("offset_us,authenticated", [(-1, True), (0, False), (1, False)])
def test_pi_me_checks_idle_limit_before_renewal(
    client, database, monkeypatch, offset_us, authenticated
):
    pi_login(client)
    token = client.cookies.get(COOKIE)
    now = datetime.now(UTC)
    seen = now - timedelta(days=365, microseconds=offset_us)
    set_pi_last_seen(database, token, seen)
    monkeypatch.setattr("app.modules.auth.service.utcnow", lambda: now)
    result = pi_me(client)
    assert result.json()["authenticated"] is authenticated
    row = session_row(database, token)
    assert row["last_seen_at"] == (now if authenticated else seen)
    if authenticated:
        assert client.cookies.get(COOKIE) == token
        assert "max-age=31536000" in result.headers["set-cookie"].lower()
        assert row["revoked_at"] is None
    else:
        assert row["revoked_reason"] == "expired"
        assert client.cookies.get(COOKIE) != token
        # Manually replay the old browser credential after /me replaced it.
        client.cookies.set(COOKIE, token, domain="127.0.0.1", path="/")
        assert pi_me(client).json()["authenticated"] is False
        assert session_row(database, token)["last_seen_at"] == seen


@pytest.mark.parametrize("route", ["student", "media"])
@pytest.mark.parametrize("offset_us", [0, 1])
def test_expired_pi_shared_routes_reject_replayed_token_without_touching_seen(
    client, database, monkeypatch, route, offset_us
):
    login(client)
    image = uploaded_image(client)
    pi_login(client)
    token = client.cookies.get(COOKIE)
    now = datetime.now(UTC)
    seen = now - timedelta(days=365, microseconds=offset_us)
    set_pi_last_seen(database, token, seen)
    monkeypatch.setattr("app.modules.auth.service.utcnow", lambda: now)
    path = "/student/tasks" if route == "student" else f"/media/{image['mediaId']}/content"
    for _ in range(2):
        client.cookies.set(COOKIE, token, domain="127.0.0.1", path="/")
        result = client.get(API + path, headers=PI)
        assert_error(result, 401, "SESSION_EXPIRED")
        assert result.headers["set-cookie"].startswith(COOKIE + "=")
        assert session_row(database, token)["last_seen_at"] == seen


def test_authorized_pi_student_media_and_me_roll_server_idle_window(
    client, database, records, monkeypatch
):
    login(client)
    image = uploaded_image(client)
    content = question_payload("single")["content"]
    content["stem"].append({"type": "image", "mediaId": image["mediaId"], "alt": "续期配图"})
    paper = create_paper(client, [new_item("single", content=content)])["paper"]
    task, _ = publish_ok(client, paper, [records["class_a"]])
    state = pi_login(client).json()
    assert (
        client.post(
            API + f"/student/tasks/{task['taskId']}/start",
            headers=pi_headers(client, state["csrfToken"]),
        ).status_code
        == 200
    )
    token = client.cookies.get(COOKIE)
    clock = [datetime.now(UTC)]
    original_seen = clock[0] - timedelta(days=364)
    set_pi_last_seen(database, token, original_seen)
    monkeypatch.setattr("app.modules.auth.service.utcnow", lambda: clock[0])
    for path in ("/student/tasks", f"/media/{image['mediaId']}/content", "/pi/me"):
        result = client.get(API + path, headers=PI)
        assert result.status_code == 200, result.text
        row = session_row(database, token)
        assert row["last_seen_at"] == clock[0]
        assert row["idle_expires_at"] is None and row["absolute_expires_at"] is None
        if path == "/pi/me":
            assert result.json()["authenticated"] is True
            assert "max-age=31536000" in result.headers["set-cookie"].lower()
        else:
            assert "set-cookie" not in result.headers
        clock[0] += timedelta(days=364)
    # Repeated authorized use keeps a session older than a year valid; it has no
    # fixed login-age deadline, but another full idle year still expires it.
    last_seen = session_row(database, token)["last_seen_at"]
    assert last_seen - original_seen > timedelta(days=365)
    clock[0] = last_seen + timedelta(days=365)
    assert_error(client.get(API + "/student/tasks", headers=PI), 401, "SESSION_EXPIRED")
    assert session_row(database, token)["last_seen_at"] == last_seen


def test_pi_idle_expiry_leaves_web_session_and_deadline_contract_unchanged(
    client, database, monkeypatch
):
    web = login(client, "fixture.student")
    web_token = client.cookies.get("qj_session")
    old_web = session_row(database, web_token)
    pi_login(client)
    pi_token = client.cookies.get(COOKIE)
    now = datetime.now(UTC)
    set_pi_last_seen(database, pi_token, now - timedelta(days=365))
    monkeypatch.setattr("app.modules.auth.service.utcnow", lambda: now)
    assert pi_me(client).json()["authenticated"] is False
    assert client.cookies.get("qj_session") == web_token
    result = client.get(API + "/me")
    assert_contract(result, "AuthState")
    assert result.json()["user"]["id"] == web["user"]["id"]
    assert isinstance(result.json()["session"]["idleExpiresAt"], str)
    assert isinstance(result.json()["session"]["absoluteExpiresAt"], str)
    assert "policy" not in result.json()["session"]
    assert "set-cookie" not in result.headers
    assert session_row(database, web_token)["absolute_expires_at"] == old_web["absolute_expires_at"]
    assert client.get(API + "/student/tasks").status_code == 200


def test_pi_operations_have_separate_exact_registry_and_keep_web_inventory(app):
    expected = {
        ("P01", "POST", API + "/pi/auth/login"),
        ("P02", "POST", API + "/pi/auth/logout"),
        ("P03", "GET", API + "/pi/me"),
    }
    registered = {
        (operation["operationId"], method.upper(), path)
        for path, methods in app.openapi()["paths"].items()
        for method, operation in methods.items()
        if operation.get("operationId", "").startswith("P")
    }
    assert registered == expected
    assert {
        (p.operation_id, p.method, p.path) for p in POLICIES if p.operation_id.startswith("P")
    } == expected
    assert len([p for p in POLICIES if p.operation_id[:1] == "A" and p.operation_id[1:2].isdigit()]) == 96
    assert len([p for p in POLICIES if p.operation_id.startswith("AI")]) == 18
    all_registered = {
        (operation["operationId"], method.upper(), path)
        for path, methods in app.openapi()["paths"].items()
        if path.startswith(API + "/")
        for method, operation in methods.items()
        if method.upper() in {"GET", "POST", "PUT", "PATCH", "DELETE"}
    }
    mounted = {"AI16", "AI17", "AI18"}
    assert len(all_registered) == 118
    assert all_registered == {
        (p.operation_id, p.method, p.path) for p in POLICIES if p.operation_id not in mounted
    }
    assert {
        (p.operation_id, p.method, p.path) for p in POLICIES if p.operation_id in mounted
    } == {
        ("AI16", "POST", API + "/ai-import/mcp"),
        ("AI17", "GET", API + "/ai-import/mcp"),
        ("AI18", "DELETE", API + "/ai-import/mcp"),
    }


def test_pi_bootstrap_is_short_separate_and_never_falls_back_to_web(client, database):
    web = login(client)
    web_token = client.cookies.get("qj_session")
    first = pi_me(client)
    assert first.json()["authenticated"] is False
    assert first.json()["user"] is None and first.json()["session"] is None
    pi_token = client.cookies.get(COOKIE)
    assert pi_token != web_token
    assert "qj_session=" not in first.headers["set-cookie"]
    assert "max-age=900" in first.headers["set-cookie"].lower()
    assert pi_me(client).json()["csrfToken"] == first.json()["csrfToken"]
    row = session_row(database, pi_token)
    assert row["policy"] == "pi_anonymous" and row["user_id"] is None
    assert row["idle_expires_at"] == row["absolute_expires_at"]
    assert bootstrap(client)["user"]["id"] == web["user"]["id"]


def test_pi_login_is_remembered_but_old_auth_state_keeps_its_contract(client, database):
    web = login(client)
    old_token = client.cookies.get("qj_session")
    old_row = session_row(database, old_token)
    response = pi_login(client)
    body = response.json()
    assert body["user"]["role"] == "student"
    assert body["session"]["policy"] == "pi_remembered"
    assert body["session"]["idleExpiresAt"] is None
    assert body["session"]["absoluteExpiresAt"] is None
    assert "max-age=31536000" in response.headers["set-cookie"].lower()
    remembered = session_row(database, client.cookies.get(COOKIE))
    assert remembered["policy"] == "pi_remembered"
    assert remembered["idle_expires_at"] is None and remembered["absolute_expires_at"] is None
    old = client.get(API + "/me")
    assert_contract(old, "AuthState")
    assert old.json()["user"]["id"] == web["user"]["id"]
    assert "policy" not in old.json()["session"]
    assert "set-cookie" not in old.headers
    assert session_row(database, old_token)["absolute_expires_at"] == old_row["absolute_expires_at"]


@pytest.mark.parametrize(
    "name", ["fixture.teacher.a", "fixture.student.disabled", "missing.student"]
)
def test_pi_login_rejects_teacher_disabled_and_unknown_uniformly(client, name):
    state = pi_me(client).json()
    result = client.post(
        API + "/pi/auth/login",
        headers=pi_headers(client, state["csrfToken"]),
        json={"loginName": name, "password": PASSWORD},
    )
    assert_error(result, 401, "INVALID_CREDENTIALS")
    assert pi_me(client).json()["authenticated"] is False


def test_pi_and_web_csrf_cannot_be_crossed(client):
    web = bootstrap(client)
    pi = pi_me(client).json()
    assert web["csrfToken"] != pi["csrfToken"]
    result = client.post(
        API + "/pi/auth/login",
        headers=pi_headers(client, web["csrfToken"]),
        json={"loginName": "fixture.student", "password": PASSWORD},
    )
    assert_error(result, 403, "CSRF_INVALID")
    result = client.post(
        API + "/auth/login",
        headers={"Origin": str(client.base_url).rstrip("/"), "X-CSRF-Token": pi["csrfToken"]},
        json={"loginName": "fixture.student", "password": PASSWORD},
    )
    assert_error(result, 403, "CSRF_INVALID")


def test_pi_origin_and_strict_body_are_still_enforced(client):
    state = pi_me(client).json()
    assert_error(
        client.post(
            API + "/pi/auth/login",
            headers={**PI, "Origin": "https://wrong.invalid", "X-CSRF-Token": state["csrfToken"]},
            json={"loginName": "fixture.student", "password": PASSWORD},
        ),
        403,
        "ORIGIN_NOT_ALLOWED",
    )
    assert_error(
        client.post(
            API + "/pi/auth/login",
            headers=pi_headers(client, state["csrfToken"]),
            json={"loginName": "fixture.student", "password": PASSWORD, "role": "student"},
        ),
        422,
        "VALIDATION_ERROR",
    )


@pytest.mark.parametrize("mode", ["account", "ip"])
def test_web_and_pi_share_login_budget(settings, mode):
    configured = replace(
        settings,
        rate_account_limit=2 if mode == "account" else 20,
        rate_ip_limit=2 if mode == "ip" else 20,
    )
    with TestClient(create_app(configured), base_url="http://127.0.0.1:5173") as client:
        web, pi = bootstrap(client), pi_me(client).json()
        for index, channel in enumerate(["web", "pi", "web"]):
            state = pi if channel == "pi" else web
            result = client.post(
                API + ("/pi/auth/login" if channel == "pi" else "/auth/login"),
                headers={
                    "Origin": str(client.base_url).rstrip("/"),
                    "X-CSRF-Token": state["csrfToken"],
                    **(PI if channel == "pi" else {}),
                },
                json={
                    "loginName": "fixture.student" if mode == "account" else f"missing.{index}",
                    "password": "wrong",
                },
            )
            assert_error(
                result,
                401 if index < 2 else 429,
                "INVALID_CREDENTIALS" if index < 2 else "RATE_LIMITED",
            )


def test_shared_tasks_media_save_and_submit_use_only_selected_pi_identity(
    client, settings, records
):
    login(client)
    pixels = image_bytes()
    media = uploaded_image(client, pixels)
    content = question_payload("single")["content"]
    content["stem"].append({"type": "image", "mediaId": media["mediaId"], "alt": "验证配图"})
    paper = create_paper(client, [new_item("single", content=content)])["paper"]
    task, _ = publish_ok(client, paper, [records["class_a"]])
    state = pi_login(client).json()
    base = API + f"/student/tasks/{task['taskId']}"
    assert_error(client.get(API + "/student/tasks"), 403, "FORBIDDEN")
    assert client.get(API + "/student/tasks", headers=PI).status_code == 200
    assert_error(client.get(API + "/teacher/classes", headers=PI), 403, "FORBIDDEN")
    assert_error(client.get(API + "/me", headers=PI), 403, "FORBIDDEN")
    view = client.post(base + "/start", headers=pi_headers(client, state["csrfToken"]))
    assert view.status_code == 200, view.text
    picture = client.get(API + f"/media/{media['mediaId']}/content", headers=PI)
    assert picture.status_code == 200 and picture.content == pixels
    assert picture.headers["cache-control"] == "private, no-store"
    item = paper["items"][0]["paperItemId"]
    saved = client.put(
        base + f"/answers/{item}",
        headers=pi_headers(client, state["csrfToken"]),
        json={"answerContent": "A", "expectedVersion": 0},
    )
    assert saved.status_code == 201, saved.text
    assert "set-cookie" not in saved.headers
    receipt = client.post(
        base + "/submit",
        headers=pi_headers(client, state["csrfToken"]),
        json={"answerVersions": [{"paperItemId": item, "version": saved.json()["version"]}]},
    )
    assert receipt.status_code == 200 and receipt.json()["status"] == "submitted"
    assert "set-cookie" not in receipt.headers
    assert client.get(base + "/receipt", headers=PI).json() == receipt.json()


def test_no_header_never_uses_pi_cookie_and_invalid_selectors_are_rejected(client):
    pi_login(client)
    token = client.cookies.get(COOKIE)
    assert_error(client.get(API + "/student/tasks"), 401, "SESSION_REQUIRED")
    assert client.cookies.get(COOKIE) == token
    assert client.get(API + "/student/tasks", headers=PI).status_code == 200
    for headers in [
        {"X-Qingjuan-Client": "Pi"},
        [("X-Qingjuan-Client", "pi"), ("X-Qingjuan-Client", "pi")],
    ]:
        assert_error(client.get(API + "/student/tasks", headers=headers), 422, "VALIDATION_ERROR")


def test_token_copied_to_other_cookie_cannot_cross_policy_or_revoke_owner(client, database):
    web = login(client)
    web_token = client.cookies.get("qj_session")
    client.cookies.set(COOKIE, web_token, domain="127.0.0.1", path="/")
    assert pi_me(client).json()["authenticated"] is False
    assert session_row(database, web_token)["revoked_at"] is None
    assert bootstrap(client)["user"]["id"] == web["user"]["id"]
    pi_login(client)
    pi_token = client.cookies.get(COOKIE)
    client.cookies.set("qj_session", pi_token, domain="127.0.0.1", path="/")
    assert bootstrap(client)["authenticated"] is False
    assert session_row(database, pi_token)["revoked_at"] is None
    assert pi_me(client).json()["authenticated"] is True


def test_pi_cookie_survives_service_restart_and_me_renews_browser_expiry(settings, database):
    with TestClient(create_app(settings), base_url="http://127.0.0.1:5173") as first:
        initial = pi_login(first).json()
        token = first.cookies.get(COOKIE)
    old = datetime.now(UTC) - timedelta(days=400)
    recent = datetime.now(UTC) - timedelta(days=30)
    with database.connect() as connection:
        connection.execute(
            "UPDATE auth.sessions SET created_at=%s,authenticated_at=%s,last_seen_at=%s WHERE token_hash=%s",
            (old, old, recent, token_hash(token)),
        )
    with TestClient(create_app(settings), base_url="http://127.0.0.1:5173") as restarted:
        restarted.cookies.set(COOKIE, token, domain="127.0.0.1", path="/")
        result = pi_me(restarted)
        assert result.json()["user"]["id"] == initial["user"]["id"]
        assert result.json()["csrfToken"] == initial["csrfToken"]
        assert "max-age=31536000" in result.headers["set-cookie"].lower()
        assert restarted.cookies.get(COOKIE) == token
        assert session_row(database, token)["last_seen_at"] > old


def test_secure_pi_cookie_has_host_prefix_and_existing_security_attributes(settings):
    configured = replace(
        settings, cookie_secure=True, allowed_origins=("https://qingjuan.invalid",)
    )
    with TestClient(create_app(configured), base_url="https://qingjuan.invalid") as client:
        header = pi_login(client).headers["set-cookie"].lower()
        assert header.startswith("__host-qj_pi_session=")
        assert all(
            value in header
            for value in [
                "secure",
                "httponly",
                "samesite=lax",
                "path=/",
                f"max-age={PI_COOKIE_SECONDS}",
            ]
        )
        assert "domain=" not in header


def test_pi_logout_revokes_only_pi_and_does_not_clear_web(client, database):
    web = login(client)
    web_token = client.cookies.get("qj_session")
    pi = pi_login(client).json()
    pi_token = client.cookies.get(COOKIE)
    result = client.post(API + "/pi/auth/logout", headers=pi_headers(client, pi["csrfToken"]))
    assert result.status_code == 200 and result.json() == {"authenticated": False}
    assert result.headers["set-cookie"].startswith(COOKIE + "=")
    assert client.cookies.get("qj_session") == web_token
    assert session_row(database, pi_token)["revoked_reason"] == "logout"
    assert bootstrap(client)["user"]["id"] == web["user"]["id"]
    assert (
        client.post(
            API + "/pi/auth/logout", headers={**PI, "Origin": str(client.base_url).rstrip("/")}
        ).status_code
        == 200
    )


@pytest.mark.parametrize("reason", ["password_changed", "password_reset", "disabled"])
def test_existing_account_revocation_covers_pi_and_clears_only_selected_cookie(
    client, database, records, reason
):
    login(client)
    web_token = client.cookies.get("qj_session")
    pi_login(client)
    with database.connect() as connection:
        if reason == "disabled":
            connection.execute(
                "UPDATE public.users SET status='disabled' WHERE id=%s", (records["student"],)
            )
        else:
            repository.revoke_user_sessions(
                connection, records["student"], reason, datetime.now(UTC)
            )
    result = client.get(API + "/student/tasks", headers=PI)
    assert_error(
        result,
        403 if reason == "disabled" else 401,
        "ACCOUNT_DISABLED" if reason == "disabled" else "SESSION_REVOKED",
    )
    assert result.headers["set-cookie"].startswith(COOKIE + "=")
    assert client.cookies.get("qj_session") == web_token
    assert bootstrap(client)["authenticated"] is True
    assert pi_me(client).json()["authenticated"] is False


def test_role_change_defense_revokes_pi_without_weakening_immutable_role_constraint(
    client, database, monkeypatch
):
    pi_login(client)
    token = client.cookies.get(COOKIE)
    original = repository.find_user

    def changed(conn, user_id, **kwargs):
        row = original(conn, user_id, **kwargs)
        return {**row, "role": "teacher"} if row else row

    monkeypatch.setattr(repository, "find_user", changed)
    assert_error(client.get(API + "/student/tasks", headers=PI), 401, "SESSION_REVOKED")
    assert session_row(database, token)["revoked_reason"] == "replaced"


def test_teacher_password_reset_endpoint_revokes_remembered_pi(client, database, records):
    teacher = login(client)
    pi_login(client)
    token = client.cookies.get(COOKIE)
    response = client.post(
        API + f"/teacher/classes/{records['class_a']}/students/{records['student']}/reset-password",
        headers={"Origin": str(client.base_url).rstrip("/"), "X-CSRF-Token": teacher["csrfToken"]},
        json={"newPassword": NEW_PASSWORD},
    )
    assert response.status_code == 200, response.text
    assert response.json()["sessionsRevoked"] is True
    assert session_row(database, token)["revoked_reason"] == "password_reset"
    assert_error(client.get(API + "/student/tasks", headers=PI), 401, "SESSION_REVOKED")


def test_existing_self_password_change_endpoint_revokes_remembered_pi(client, database):
    student = login(client, "fixture.student")
    pi_login(client)
    token = client.cookies.get(COOKIE)
    response = client.put(
        API + "/me/password",
        headers={"Origin": str(client.base_url).rstrip("/"), "X-CSRF-Token": student["csrfToken"]},
        json={"currentPassword": PASSWORD, "newPassword": NEW_PASSWORD},
    )
    assert response.status_code == 200, response.text
    assert session_row(database, token)["revoked_reason"] == "password_changed"
    assert_error(client.get(API + "/student/tasks", headers=PI), 401, "SESSION_REVOKED")


def test_migration_008_preserves_old_web_rows_and_is_repeatable():
    with verification_database(through="007_question_drafts_recognition") as database:
        token, csrf = new_token(), new_token()
        now = datetime.now(UTC)
        with database.connect() as connection:
            connection.execute(
                "INSERT INTO auth.sessions(token_hash,csrf_token,created_at,last_seen_at,idle_expires_at,absolute_expires_at) VALUES(%s,%s,%s,%s,%s,%s)",
                (
                    token_hash(token),
                    csrf,
                    now,
                    now,
                    now + timedelta(minutes=15),
                    now + timedelta(minutes=15),
                ),
            )
            before = dict(connection.execute("SELECT * FROM auth.sessions").fetchone())
        manager = database_manager()
        manager.migrate(database.name)
        manager.migrate(database.name)
        with database.connect() as connection:
            after = dict(connection.execute("SELECT * FROM auth.sessions").fetchone())
            assert after.pop("policy") == "web" and after == before
            for mutation in [
                "idle_expires_at=NULL",
                "absolute_expires_at=NULL",
                "policy='pi_remembered',idle_expires_at=NULL,absolute_expires_at=NULL",
            ]:
                with pytest.raises(CheckViolation), connection.transaction():
                    connection.execute("UPDATE auth.sessions SET " + mutation)
