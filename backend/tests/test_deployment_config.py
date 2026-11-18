"""Subpath deployment keeps internal routes, private-media authorization and cookies intact."""

from dataclasses import replace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import config
from app.errors import ApiError
from app.main import create_app
from app.modules.questions.content import writable
from app.security import LoginLimiter

from .question_support import image_bytes, uploaded_image
from .recognition_support import BOOK_ID, FakeProvider
from .roster_support import request_write
from .support import ORIGIN
from .test_foundation_api import API, bootstrap, headers, login


@pytest.fixture
def deployment_env(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setenv(
        "QINGJUAN_DATABASE_URL",
        "dbname=qingjuan_verify_config user=qingjuan_app password=fictional",
    )
    for name in (
        "EXTERNAL_PATH_PREFIX",
        "RATE_IP_LIMIT",
        "RATE_ACCOUNT_LIMIT",
        "RATE_WINDOW_SECONDS",
        "ALLOWED_ORIGINS",
        "COOKIE_SECURE",
        "KNOWLEDGE_MAINTAINER_IDS",
    ):
        monkeypatch.delenv("QINGJUAN_" + name, raising=False)


def test_deployment_defaults_preserve_existing_local_behavior(deployment_env):
    settings = config.Settings.from_env()
    assert settings.external_path_prefix == ""
    assert (settings.rate_ip_limit, settings.rate_account_limit, settings.rate_window_seconds) == (
        30,
        5,
        300,
    )


def test_environment_configures_classroom_login_budget(deployment_env, monkeypatch):
    monkeypatch.setenv("QINGJUAN_EXTERNAL_PATH_PREFIX", "/qingjuan")
    monkeypatch.setenv("QINGJUAN_RATE_IP_LIMIT", "50")
    monkeypatch.setenv("QINGJUAN_RATE_ACCOUNT_LIMIT", "2")
    monkeypatch.setenv("QINGJUAN_RATE_WINDOW_SECONDS", "60")
    settings = config.Settings.from_env()
    assert settings.external_path_prefix == "/qingjuan"
    assert settings.rate_account_limit == 2
    clock = [0.0]
    limiter = LoginLimiter(settings, clock=lambda: clock[0])
    for number in range(50):
        limiter.before(f"student.{number}", "shared-school-exit")
        limiter.succeeded(f"student.{number}")
    with pytest.raises(ApiError) as rejected:
        limiter.before("student.next", "shared-school-exit")
    assert rejected.value.code == "RATE_LIMITED" and rejected.value.retry_after == 60
    clock[0] = 61.0
    limiter.before("student.next", "shared-school-exit")


@pytest.mark.parametrize(
    "prefix",
    [
        "/",
        "qingjuan",
        "/qingjuan/",
        "//qingjuan",
        "/qingjuan//api",
        "/../qingjuan",
        "/qingjuan/.",
        "/qingjuan%2fapi",
        "/qingjuan?next=other",
        "/qingjuan#other",
        "https://other.example/qingjuan",
        "/qingjuan\\api",
        "/qingjuan\r\nX-Header:value",
        "/青卷",
        "/" + "x" * 200,
    ],
)
def test_external_prefix_rejects_ambiguous_or_non_path_values(deployment_env, monkeypatch, prefix):
    monkeypatch.setenv("QINGJUAN_EXTERNAL_PATH_PREFIX", prefix)
    with pytest.raises(ValueError, match="External path prefix"):
        config.Settings.from_env()


@pytest.mark.parametrize("prefix", ["", "/qingjuan", "/school-1/qingjuan_test"])
def test_external_prefix_accepts_canonical_path_segments(deployment_env, monkeypatch, prefix):
    monkeypatch.setenv("QINGJUAN_EXTERNAL_PATH_PREFIX", prefix)
    assert config.Settings.from_env().external_path_prefix == prefix


@pytest.mark.parametrize("name", ["IP_LIMIT", "ACCOUNT_LIMIT", "WINDOW_SECONDS"])
@pytest.mark.parametrize("value", ["0", "-1", "bad"])
def test_invalid_environment_limits_fail_startup(deployment_env, monkeypatch, name, value):
    monkeypatch.setenv("QINGJUAN_RATE_" + name, value)
    with pytest.raises(ValueError):
        config.Settings.from_env()


@pytest.fixture
def historical_recognition_settings(settings):
    """Retain subpath coverage for the preserved feature, outside the default archived release."""
    return replace(settings, recognition_archived=False)


@pytest.mark.parametrize("prefix", ["", "/qingjuan"])
def test_media_and_all_recognition_context_urls_use_external_prefix(
    historical_recognition_settings, prefix
):
    app = create_app(replace(historical_recognition_settings, external_path_prefix=prefix))
    original = image_bytes(size=(8, 6))
    with TestClient(app, base_url=ORIGIN, raise_server_exceptions=False) as client:
        app.state.recognitions.provider = FakeProvider()
        login(client)
        media = uploaded_image(client, original)
        assert media["contentUrl"] == f"{prefix}/api/v1/media/{media['mediaId']}/content"
        assert client.get(media["contentUrl"][len(prefix) :]).content == original
        response = client.post(
            API + "/teacher/question-recognitions",
            headers=headers(bootstrap(client)["csrfToken"]),
            data={"requestId": str(uuid4()), "subject": "科学", "bookId": str(BOOK_ID)},
            files={"files": ("source.png", original, "image/png")},
        )
        assert response.status_code == 201, response.text
        job = response.json()
        expected_source = (
            f"{prefix}/api/v1/teacher/question-recognitions/{job['id']}"
            f"/files/{job['items'][0]['fileId']}"
        )
        assert job["items"][0]["sourceUrl"] == expected_source
        assert client.get(expected_source[len(prefix) :]).content == original
        assert app.state.recognitions.run_once() == 1
        read_job = client.get(API + "/teacher/question-recognitions/" + job["id"]).json()
        assert read_job["items"][0]["sourceUrl"] == expected_source
        question_id = read_job["items"][0]["questionId"]
        draft = client.get(API + "/teacher/questions/" + question_id).json()
        assert draft["recognition"]["sourceUrl"] == expected_source
        # Both the no-op and changed save paths rebuild the question's recognition context.
        payload = {
            "content": writable(draft["content"]),
            "defaultScore": draft["defaultScore"],
            "expectedUpdatedAt": draft["updatedAt"],
        }
        saved = request_write(client, "PUT", "/teacher/questions/" + question_id, payload)
        assert saved.status_code == 200, saved.text
        assert saved.json()["recognition"]["sourceUrl"] == expected_source
        payload["content"]["rubric"] = "调整评分说明"
        saved = request_write(client, "PUT", "/teacher/questions/" + question_id, payload)
        assert saved.status_code == 200, saved.text
        assert saved.json()["recognition"]["sourceUrl"] == expected_source
        # Changed content needs a fresh source attestation, including when the
        # application is mounted below an external path prefix.
        payload["expectedUpdatedAt"] = saved.json()["updatedAt"]
        payload["qualityReview"] = {
            "expectedRevision": saved.json()["recognition"]["quality"]["revision"],
            "issueIds": [],
            "confirmSource": True,
            "note": "测试夹具已核对评分说明与原题内容。",
        }
        saved = request_write(client, "PUT", "/teacher/questions/" + question_id, payload)
        assert saved.status_code == 200, saved.text
        assert saved.json()["recognition"]["sourceUrl"] == expected_source
        confirmed = request_write(
            client,
            "PATCH",
            "/teacher/questions/" + question_id + "/status",
            {"status": "active", "expectedUpdatedAt": saved.json()["updatedAt"]},
        )
        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json()["recognition"]["sourceUrl"] == expected_source
        if prefix:
            assert client.get(prefix + API + "/me").status_code == 404
        assert request_write(client, "POST", "/auth/logout", None).status_code == 200
        assert client.get(expected_source[len(prefix) :]).status_code == 401
        assert client.get(media["contentUrl"][len(prefix) :]).status_code == 401


def test_subpath_secure_cookie_keeps_host_only_root_path(settings):
    origin = "https://school.example"
    app = create_app(
        replace(
            settings,
            allowed_origins=(origin,),
            external_path_prefix="/qingjuan",
            cookie_secure=True,
        )
    )
    with TestClient(app, base_url=origin, raise_server_exceptions=False) as client:
        response = client.get(API + "/me")
    assert response.status_code == 200
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("__Host-qj_session=")
    assert "Path=/;" in cookie and "Secure" in cookie and "HttpOnly" in cookie
    assert "Domain=" not in cookie and "Path=/qingjuan" not in cookie
