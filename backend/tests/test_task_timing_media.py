"""The existing image path grants only currently readable frozen assignments."""

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.main import create_app
from app.modules.media import repository

from .question_support import (
    create_question,
    question_payload,
    question_snapshot,
    seed_image_task,
    uploaded_image,
)
from .roster_support import snapshot_rows
from .support import ORIGIN
from .test_foundation_api import assert_error, login


def test_timed_images_require_open_window_to_start_but_preserve_started_unsubmitted_readonly(
    client, database, records, settings, monkeypatch
):
    login(client)
    now = datetime.now(UTC) + timedelta(days=1)
    monkeypatch.setattr(repository, "utcnow", lambda: now)
    future = {"opens_at": now + timedelta(hours=1)}
    active = {"opens_at": now - timedelta(hours=1)}
    expired = {"closes_at": now - timedelta(hours=1)}
    cases = [
        ("legacy-open", {}, "not_started", "open", 200),
        ("legacy-closed", {}, "not_started", "closed", 404),
        ("not-open", future, "not_started", "open", 404),
        ("draft-not-open", future, "draft", "open", 404),
        ("limited-unstarted", {"time_limit_minutes": 1}, "not_started", "open", 404),
        ("expired-unstarted", expired, "not_started", "open", 404),
        ("closed-unstarted", active, "not_started", "closed", 404),
        ("active-unlimited", active, "not_started", "open", 200),
        ("active-started", active, "draft", "open", 200),
        ("expired-started", expired, "draft", "open", 200),
        ("closed-started", active, "draft", "closed", 200),
        ("limited-started", {"time_limit_minutes": 1}, "draft", "open", 200),
        ("submitted", active, "submitted", "open", 404),
    ]
    media_cases = []
    for label, timing, student_status, task_status, expected in cases:
        image = uploaded_image(client, name=label + ".png")
        payload = question_payload("essay")
        payload["content"]["stem"] = [{"type": "image", "mediaId": image["mediaId"]}]
        question = create_question(client, payload)
        seed_image_task(
            database,
            records,
            question_snapshot(database, question["id"]),
            timing=timing,
            student_status=student_status,
            task_status=task_status,
        )
        media_cases.append((label, image["contentUrl"], expected))
    before = snapshot_rows(database, "SELECT * FROM public.tasks ORDER BY id")
    with TestClient(
        create_app(settings), base_url=ORIGIN, raise_server_exceptions=False
    ) as student:
        login(student, "fixture.student")
        for label, url, expected in media_cases:
            response = student.get(url)
            assert response.status_code == expected, (label, response.text)
            if expected == 404:
                assert_error(response, 404, "RESOURCE_NOT_FOUND")
            else:
                assert response.headers["cache-control"] == "private, no-store"
        assert snapshot_rows(database, "SELECT * FROM public.tasks ORDER BY id") == before


def test_same_image_is_granted_by_any_eligible_assignment_and_revoked_after_last_submission(
    client, database, records, settings, monkeypatch
):
    login(client)
    now = datetime.now(UTC) + timedelta(days=1)
    monkeypatch.setattr(repository, "utcnow", lambda: now)
    image = uploaded_image(client)
    payload = question_payload("essay")
    payload["content"]["stem"] = [{"type": "image", "mediaId": image["mediaId"]}]
    question = create_question(client, payload)
    snapshot = question_snapshot(database, question["id"])
    seed_image_task(database, records, snapshot, timing={"opens_at": now + timedelta(hours=1)})
    eligible = seed_image_task(
        database,
        records,
        snapshot,
        timing={"closes_at": now - timedelta(hours=1)},
        student_status="draft",
    )
    with TestClient(
        create_app(settings), base_url=ORIGIN, raise_server_exceptions=False
    ) as student:
        login(student, "fixture.student")
        assert student.get(image["contentUrl"]).status_code == 200
        with database.connect() as connection:
            connection.execute(
                "UPDATE public.task_students SET status='submitted',submitted_at=greatest(clock_timestamp(),started_at),submission_source='student' WHERE id=%s",
                (eligible["recipient"],),
            )
        assert_error(student.get(image["contentUrl"]), 404, "RESOURCE_NOT_FOUND")
