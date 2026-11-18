from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from threading import Event

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.modules.auth import service

from .support import NEW_PASSWORD, ORIGIN, PASSWORD
from .test_foundation_api import API, assert_error, bootstrap, headers, login, session_row


@pytest.fixture(params=["web", "pi"])
def channel(request):
    if request.param == "pi":
        return API + "/pi", {"X-Qingjuan-Client": "pi"}, "qj_pi_session"
    return API, {}, "qj_session"


def make_client(app):
    return TestClient(app, base_url=ORIGIN, raise_server_exceptions=False)


def pause_next_password_check(monkeypatch):
    paused, resume = Event(), Event()
    verify = service.verify_password

    def pause_once(password_hash, password):
        if not paused.is_set():
            paused.set()
            assert resume.wait(timeout=12), "password check was never released"
        return verify(password_hash, password)

    monkeypatch.setattr(service, "verify_password", pause_once)
    return paused, resume


def login_in_background(executor, client, channel):
    prefix, client_headers, _ = channel
    anonymous = client.get(prefix + "/me", headers=client_headers)
    assert anonymous.status_code == 200
    csrf = anonymous.json()["csrfToken"]
    request_headers = headers(csrf, **client_headers)
    attempt = executor.submit(
        client.post,
        prefix + "/auth/login",
        headers=request_headers,
        json={"loginName": "fixture.student", "password": PASSWORD},
    )
    return attempt, request_headers


def test_waiting_password_check_does_not_hold_the_only_database_connection(
    settings, monkeypatch, channel
):
    app = create_app(replace(settings, pool_max_size=1, pool_timeout=0.5))
    # Only the first client owns the application lifespan. All requests share one pool.
    with (
        make_client(app) as teacher,
        closing(make_client(app)) as student,
        closing(make_client(app)) as visitor,
        ThreadPoolExecutor(max_workers=1) as executor,
    ):
        login(teacher)
        paused, resume = pause_next_password_check(monkeypatch)
        attempt, _ = login_in_background(executor, student, channel)
        try:
            assert paused.wait(timeout=5), "student login did not reach verification"
            read = teacher.get(API + "/teacher/classes")
            assert read.status_code == 200, read.text
            assert bootstrap(visitor)["authenticated"] is False
            assert not attempt.done()
        finally:
            resume.set()
        response = attempt.result(timeout=5)
        assert response.status_code == 200, response.text


def test_password_changed_during_verification_rejects_the_old_password(
    settings, database, monkeypatch, channel
):
    app = create_app(settings)
    with (
        make_client(app) as current,
        closing(make_client(app)) as contender,
        ThreadPoolExecutor(max_workers=2) as executor,
    ):
        signed_in = login(current, "fixture.student")
        current_token = current.cookies.get("qj_session")
        paused, resume = pause_next_password_check(monkeypatch)
        attempt, request_headers = login_in_background(executor, contender, channel)
        try:
            assert paused.wait(timeout=5), "old password login did not reach verification"
            change = executor.submit(
                current.put,
                API + "/me/password",
                headers=headers(signed_in["csrfToken"]),
                json={"currentPassword": PASSWORD, "newPassword": NEW_PASSWORD},
            )
            changed = change.result(timeout=4)
            assert changed.status_code == 200, changed.text
            assert not attempt.done()
        finally:
            resume.set()

        assert_error(attempt.result(timeout=5), 401, "INVALID_CREDENTIALS")
        assert session_row(database, current_token)["revoked_reason"] == "password_changed"
        prefix, _, cookie = channel
        assert session_row(database, contender.cookies.get(cookie))["user_id"] is None
        response = contender.post(
            prefix + "/auth/login",
            headers=request_headers,
            json={"loginName": "fixture.student", "password": NEW_PASSWORD},
        )
        assert response.status_code == 200, response.text
        assert response.json()["user"]["id"] == signed_in["user"]["id"]


def test_anonymous_logout_during_verification_cannot_create_a_login(
    settings, database, monkeypatch, channel
):
    app = create_app(settings)
    with (
        make_client(app) as contender,
        closing(make_client(app)) as same_browser,
        ThreadPoolExecutor(max_workers=2) as executor,
    ):
        paused, resume = pause_next_password_check(monkeypatch)
        attempt, request_headers = login_in_background(executor, contender, channel)
        prefix, _, cookie = channel
        try:
            assert paused.wait(timeout=5), "login did not reach verification"
            anonymous_token = contender.cookies.get(cookie)
            same_browser.cookies.set(cookie, anonymous_token, domain="127.0.0.1", path="/")
            logout = executor.submit(
                same_browser.post, prefix + "/auth/logout", headers=request_headers
            )
            response = logout.result(timeout=4)
            assert response.status_code == 200, response.text
            assert not attempt.done()
        finally:
            resume.set()

        assert_error(attempt.result(timeout=5), 403, "CSRF_INVALID")
        assert session_row(database, anonymous_token)["revoked_reason"] == "logout"
