"""The release archive is enforced independently of legacy provider configuration."""

import asyncio
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app import config
from app.errors import ApiError
from app.main import create_app

from .question_support import question_payload
from .recognition_support import FakeProvider
from .roster_support import request_write, snapshot_rows
from .support import ORIGIN
from .test_foundation_api import API, assert_error, bootstrap, headers, login
from .test_question_recognitions import upload


@pytest.fixture
def settings(settings):
    # Legacy deployment options must not turn this release back on.
    return replace(settings, recognition_enabled=True, ai_api_key="synthetic-unused-provider-key")


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/teacher/question-recognitions"),
        ("GET", "/teacher/question-recognitions/00000000-0000-0000-0000-000000000001"),
        ("POST", "/teacher/question-recognitions"),
        ("POST", "/teacher/question-recognitions/00000000-0000-0000-0000-000000000001/runs"),
        (
            "GET",
            (
                "/teacher/question-recognitions/00000000-0000-0000-0000-000000000001"
                "/files/00000000-0000-0000-0000-000000000002"
            ),
        ),
    ],
)
def test_archived_http_operations_reject_without_provider_or_body_parsing(
    client, app, method, path
):
    login(client)
    fake = FakeProvider()
    app.state.recognitions.provider = fake
    response = client.request(method, API + path, headers=headers(bootstrap(client)["csrfToken"]))
    assert_error(response, 410, "RECOGNITION_DISABLED")
    assert not app.state.recognitions.configured
    assert app.state.recognition_worker._task is None
    asyncio.run(app.state.recognition_worker.start())
    assert app.state.recognition_worker._task is None
    assert app.state.recognitions.run_once() == 0
    assert fake.calls == fake.match_calls == fake.review_calls == 0


def test_archived_operations_keep_session_role_and_csrf_boundaries(client):
    assert_error(client.get(API + "/teacher/question-recognitions"), 401, "SESSION_REQUIRED")
    login(client, "fixture.student")
    assert_error(client.get(API + "/teacher/question-recognitions"), 403, "FORBIDDEN")


def test_archived_write_requires_csrf_before_unavailability(client):
    login(client)
    failed = client.post(
        API + "/teacher/question-recognitions",
        headers={"Origin": ORIGIN, "Content-Type": "multipart/form-data; boundary=unused"},
    )
    assert_error(failed, 403, "CSRF_INVALID")


def test_legacy_provider_environment_is_ignored_without_reading_private_ai_config(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setenv(
        "QINGJUAN_DATABASE_URL", "postgresql://qingjuan_app:synthetic@localhost/example"
    )
    for name, value in {
        "QINGJUAN_RECOGNITION_ENABLED": "true",
        "QINGJUAN_RECOGNITION_ARCHIVED": "false",
        "QINGJUAN_AI_API_KEY": "synthetic-unused-key",
        "QINGJUAN_AI_BASE_URL": "not-a-url",
        "QINGJUAN_AI_MODEL": "",
        "QINGJUAN_AI_TIMEOUT_SECONDS": "not-a-number",
        "QINGJUAN_RECOGNITION_INTERVAL_SECONDS": "not-a-number",
        "QINGJUAN_AI_QUALITY_BUDGET_SECONDS": "not-a-number",
    }.items():
        monkeypatch.setenv(name, value)

    def forbidden_loader():
        raise AssertionError("Archived startup must not read AI configuration")

    monkeypatch.setattr(config, "_recognition_options", forbidden_loader)
    settings = config.Settings.from_env()
    assert settings.recognition_archived and not settings.recognition_enabled
    assert not settings.ai_api_key
    assert settings.ai_base_url == "https://dashscope.aliyuncs.com/compatible-mode/v1"


@pytest.fixture
def historical_draft(settings, database):
    # Explicitly isolated historical feature setup. Production from_env cannot opt out.
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr("app.main.LEGACY_RECOGNITION_HTTP_ENABLED", True)
    historic_app = create_app(
        replace(settings, recognition_archived=False, ai_api_key="", recognition_enabled=True)
    )
    with TestClient(historic_app, base_url=ORIGIN, raise_server_exceptions=False) as connection:
        historic_app.state.recognitions.provider = FakeProvider()
        login(connection)
        response = upload(connection)
        assert response.status_code == 201, response.text
        assert historic_app.state.recognitions.run_once() == 1
        job_id = response.json()["id"]
        job = connection.get(API + "/teacher/question-recognitions/" + job_id).json()
        question_id = job["items"][0]["questionId"]
        detail = connection.get(API + "/teacher/questions/" + question_id).json()
        assert detail["recognition"]["quality"]
    monkeypatch.undo()
    before = snapshot_rows(
        database, "SELECT items FROM public.question_recognition_jobs WHERE id=%s", (job_id,)
    )
    return detail, job_id, before


def test_historical_draft_is_readable_editable_and_confirmable_without_archived_quality_calls(
    client, database, historical_draft
):
    historic, job_id, before = historical_draft
    login(client)
    question_id = historic["id"]
    source = historic["recognition"]["sourceUrl"]
    read = client.get(API + "/teacher/questions/" + question_id)
    assert read.status_code == 200 and read.json()["content"] == historic["content"]
    assert "recognition" not in read.json()
    assert_error(client.get(source), 410, "RECOGNITION_DISABLED")
    picture = next(b for b in historic["content"]["stem"] if b["type"] == "image")
    assert client.get(API + "/media/" + picture["mediaId"] + "/content").status_code == 200
    body = question_payload()
    body["expectedUpdatedAt"] = read.json()["updatedAt"]
    saved = request_write(client, "PUT", "/teacher/questions/" + question_id, body)
    assert saved.status_code == 200, saved.text
    assert "recognition" not in saved.json()
    assert (
        snapshot_rows(
            database, "SELECT items FROM public.question_recognition_jobs WHERE id=%s", (job_id,)
        )
        == before
    )
    activated = request_write(
        client,
        "PATCH",
        "/teacher/questions/" + question_id + "/status",
        {"status": "active", "expectedUpdatedAt": saved.json()["updatedAt"]},
    )
    assert activated.status_code == 200, activated.text
    assert activated.json()["id"] == question_id and activated.json()["status"] == "active"
    assert (
        snapshot_rows(
            database, "SELECT items FROM public.question_recognition_jobs WHERE id=%s", (job_id,)
        )
        == before
    )


def test_stale_quality_write_is_explicitly_archived_and_keeps_history(
    client, database, historical_draft
):
    historic, job_id, before = historical_draft
    login(client)
    response = request_write(
        client,
        "PUT",
        "/teacher/questions/" + historic["id"],
        {
            **question_payload(),
            "expectedUpdatedAt": historic["updatedAt"],
            "qualityReview": {
                "expectedRevision": historic["recognition"]["quality"]["revision"],
                "issueIds": [],
                "confirmSource": True,
                "note": "旧页面的原图核对",
            },
        },
    )
    assert_error(response, 503, "RECOGNITION_ARCHIVED")
    current = client.get(API + "/teacher/questions/" + historic["id"]).json()
    assert (
        current["content"] == historic["content"] and current["updatedAt"] == historic["updatedAt"]
    )
    assert (
        snapshot_rows(
            database, "SELECT items FROM public.question_recognition_jobs WHERE id=%s", (job_id,)
        )
        == before
    )


def test_archived_service_direct_entry_points_cannot_bypass_release_boundary(app):
    service = app.state.recognitions
    for invoke in [
        lambda: service.list(None, None),
        lambda: service.read(None, None),
        lambda: service.create(None, None, None, []),
        lambda: service.run(None, None, None, None),
        lambda: service.file(None, None, None),
    ]:
        with pytest.raises(ApiError, match="RECOGNITION_ARCHIVED"):
            invoke()
