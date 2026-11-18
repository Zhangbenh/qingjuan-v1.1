"""Timing is immutable configuration and read-time availability, without student APIs."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from threading import Event
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.modules.tasks import repository, service

from .paper_support import create_paper, new_item, save_body
from .roster_support import read_ok, request_write, snapshot_rows
from .support import ORIGIN, verification_database
from .task_support import (
    publication_rows,
    publish_body,
    publish_ok,
    seed_recipient_answers,
    task_business,
)
from .test_foundation_api import API, assert_error, bootstrap, headers, login


def iso(value):
    return value.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def test_legacy_three_null_timing_round_trips_and_replays_without_inserting(
    client, database, records
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    task, body = publish_ok(client, paper, [records["class_a"]])
    assert {key: task[key] for key in ("opensAt", "closesAt", "timeLimitMinutes")} == {
        "opensAt": None,
        "closesAt": None,
        "timeLimitMinutes": None,
    }
    assert task["availability"] == "active"
    before = publication_rows(database)
    replay = request_write(
        client,
        "POST",
        "/teacher/tasks",
        {**body, "opensAt": None, "closesAt": None, "timeLimitMinutes": None},
    )
    assert replay.status_code == 200 and replay.json()["replayed"] is True
    assert task_business(replay.json()["task"]) == task_business(task)
    assert publication_rows(database) == before


def test_timing_inputs_are_strict_finite_and_structurally_ordered_before_writes(
    client, database, records
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    future = datetime.now(UTC) + timedelta(days=2)
    invalid = (
        [
            {"timeLimitMinutes": value}
            for value in (True, False, 0, -1, 1.5, "30", 2147483648, [], {})
        ]
        + [
            {field: value}
            for field in ("opensAt", "closesAt")
            for value in (
                "infinity",
                "-infinity",
                "NaN",
                "2026-01-01T00:00:00",
                "2030-01-01T08:00:00+08:00",
                1,
                True,
            )
        ]
        + [
            {"opensAt": iso(future), "closesAt": iso(future)},
            {"opensAt": iso(future), "closesAt": iso(future - timedelta(microseconds=1))},
        ]
    )
    before = publication_rows(database)
    for change in invalid:
        response = request_write(
            client, "POST", "/teacher/tasks", publish_body(paper, [records["class_a"]], **change)
        )
        assert_error(response, 422, "VALIDATION_ERROR")
    for nonfinite in ("NaN", "Infinity", "-Infinity"):
        raw = json.dumps(publish_body(paper, [records["class_a"]]))
        raw = raw[:-1] + ',"timeLimitMinutes":' + nonfinite + "}"
        response = client.post(
            API + "/teacher/tasks",
            headers={**headers(bootstrap(client)["csrfToken"]), "Content-Type": "application/json"},
            content=raw,
        )
        assert_error(response, 400, "INVALID_JSON")
    assert publication_rows(database) == before


def test_same_instant_utc_forms_and_all_three_timing_values_normalize_for_replay(
    client, database, records, monkeypatch
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    now = datetime.now(UTC).replace(microsecond=123000)
    opens, closes = now + timedelta(hours=1), now + timedelta(hours=2)
    monkeypatch.setattr(service, "utcnow", lambda: now)
    task, body = publish_ok(
        client,
        paper,
        [records["class_a"]],
        opensAt=iso(opens),
        closesAt=iso(closes),
        timeLimitMinutes=2147483647,
    )
    assert task["opensAt"] == iso(opens) and task["closesAt"] == iso(closes)
    assert task["timeLimitMinutes"] == 2147483647
    assert task["publishedAt"] == task["serverNow"] == iso(now)
    assert task["availability"] == "scheduled"
    before = publication_rows(database)
    shifted = {
        **body,
        "opensAt": iso(opens).replace(".123000Z", ".123Z"),
        "closesAt": iso(closes).replace(".123000Z", ".123Z"),
    }
    replay = request_write(client, "POST", "/teacher/tasks", shifted)
    assert replay.status_code == 200 and replay.json()["replayed"] is True
    assert task_business(replay.json()["task"]) == task_business(task)
    for change in (
        {"opensAt": iso(opens + timedelta(microseconds=1))},
        {"closesAt": iso(closes + timedelta(microseconds=1))},
        {"timeLimitMinutes": 1},
        {"opensAt": None},
        {"closesAt": None},
        {"timeLimitMinutes": None},
    ):
        response = request_write(client, "POST", "/teacher/tasks", {**body, **change})
        assert_error(response, 409, "PUBLISH_REQUEST_CONFLICT")
    assert publication_rows(database) == before


def test_initial_expired_window_rejects_at_boundary_and_keeps_paper_draft(
    client, database, records, monkeypatch
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    now = datetime.now(UTC)
    monkeypatch.setattr(service, "utcnow", lambda: now)
    before = publication_rows(database)
    for closes in (now, now - timedelta(microseconds=1)):
        response = request_write(
            client,
            "POST",
            "/teacher/tasks",
            publish_body(paper, [records["class_a"]], closesAt=iso(closes)),
        )
        assert_error(response, 409, "PUBLISH_WINDOW_EXPIRED")
        assert publication_rows(database) == before
    valid, _ = publish_ok(
        client,
        paper,
        [records["class_a"]],
        opensAt=iso(now - timedelta(days=1)),
        closesAt=iso(now + timedelta(microseconds=1)),
    )
    assert valid["availability"] == "active"


@pytest.mark.parametrize("phase", ["paper", "roster"])
def test_first_publish_rechecks_clock_after_publication_locks_and_rolls_back_expiry(
    client, database, records, monkeypatch, phase
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    current = [datetime.now(UTC)]
    closes = current[0] + timedelta(seconds=1)
    monkeypatch.setattr(service, "utcnow", lambda: current[0])
    hook = "lock_paper" if phase == "paper" else "lock_memberships"
    original = getattr(repository, hook)

    def elapsed_while_locked(*args, **kwargs):
        row = original(*args, **kwargs)
        current[0] = closes
        return row

    monkeypatch.setattr(repository, hook, elapsed_while_locked)
    before = publication_rows(database)
    response = request_write(
        client,
        "POST",
        "/teacher/tasks",
        publish_body(paper, [records["class_a"]], closesAt=iso(closes)),
    )
    assert_error(response, 409, "PUBLISH_WINDOW_EXPIRED")
    assert publication_rows(database) == before


def test_waiting_for_management_admission_uses_fresh_time_not_http_arrival(
    client, app, database, records, monkeypatch
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    current = [datetime.now(UTC)]
    closes = current[0] + timedelta(seconds=1)
    monkeypatch.setattr(service, "utcnow", lambda: current[0])
    original = app.state.auth.authorized
    entering = Event()

    @contextmanager
    def entering_management(*args, **kwargs):
        if kwargs.get("management_write"):
            entering.set()
        with original(*args, **kwargs) as authorized:
            yield authorized

    monkeypatch.setattr(app.state.auth, "authorized", entering_management)
    before = publication_rows(database)
    with ThreadPoolExecutor(max_workers=1) as executor:
        with database.connect() as independent:
            independent.execute("SELECT pg_advisory_xact_lock(175034,1)")
            future = executor.submit(
                request_write,
                client,
                "POST",
                "/teacher/tasks",
                publish_body(paper, [records["class_a"]], closesAt=iso(closes)),
            )
            assert entering.wait(timeout=5)
            assert not future.done()
            current[0] = closes
        response = future.result(timeout=10)
    assert_error(response, 409, "PUBLISH_WINDOW_EXPIRED")
    assert publication_rows(database) == before


def test_expired_first_requests_check_ownership_then_expiry_before_old_paper_token(
    client, database, records, settings, monkeypatch
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    now = datetime.now(UTC)
    monkeypatch.setattr(service, "utcnow", lambda: now)
    body = publish_body(paper, [records["class_a"]], closesAt=iso(now))
    assert_error(
        request_write(client, "POST", "/teacher/tasks", {**body, "paperId": str(uuid4())}),
        404,
        "RESOURCE_NOT_FOUND",
    )
    saved = request_write(
        client, "PUT", f"/teacher/papers/{paper['id']}", save_body(paper, title="已改名")
    )
    assert saved.status_code == 200
    assert_error(
        request_write(client, "POST", "/teacher/tasks", body), 409, "PUBLISH_WINDOW_EXPIRED"
    )
    with TestClient(create_app(settings), base_url=ORIGIN, raise_server_exceptions=False) as other:
        login(other, "fixture.teacher.b")
        assert_error(
            request_write(other, "POST", "/teacher/tasks", body), 404, "RESOURCE_NOT_FOUND"
        )
    assert snapshot_rows(database, "SELECT id FROM public.tasks") == []


def test_single_server_time_drives_all_four_states_without_mutating_status_scores_or_filters(
    client, database, records, monkeypatch
):
    login(client)
    paper = create_paper(client, [new_item("judge", score=5)])["paper"]
    start = datetime.now(UTC)
    current = [start]
    monkeypatch.setattr(service, "utcnow", lambda: current[0])
    timed, _ = publish_ok(
        client,
        paper,
        [records["class_a"]],
        opensAt=iso(start + timedelta(minutes=1)),
        closesAt=iso(start + timedelta(minutes=2)),
        timeLimitMinutes=1,
    )
    locked = read_ok(client, f"/teacher/papers/{paper['id']}", "PaperDetail")
    legacy, _ = publish_ok(client, locked, [records["class_a"]])
    closed, _ = publish_ok(
        client,
        locked,
        [records["class_a"]],
        opensAt=iso(start + timedelta(minutes=1)),
        closesAt=iso(start + timedelta(minutes=2)),
    )
    result = client.post(
        API + f"/teacher/tasks/{closed['taskId']}/close",
        headers=headers(bootstrap(client)["csrfToken"]),
    )
    assert result.status_code == 200
    seed_recipient_answers(
        database, timed, paper, submitted_scores={records["student"]: [0]}, automatic=True
    )
    before = publication_rows(database)
    for instant, expected in (
        (start + timedelta(minutes=1) - timedelta(microseconds=1), "scheduled"),
        (start + timedelta(minutes=1), "active"),
        (start + timedelta(minutes=2) - timedelta(microseconds=1), "active"),
        (start + timedelta(minutes=2), "expired"),
    ):
        current[0] = instant
        page = read_ok(client, "/teacher/tasks", "TeacherTaskPage")
        by_id = {row["taskId"]: row for row in page["items"]}
        assert page["serverNow"] == iso(instant)
        assert by_id[timed["taskId"]]["availability"] == expected
        assert by_id[timed["taskId"]]["status"] == "open"
        assert by_id[legacy["taskId"]]["availability"] == "active"
        assert by_id[closed["taskId"]]["availability"] == "closed"
        detail = read_ok(client, f"/teacher/tasks/{timed['taskId']}", "TeacherTaskDetail")
        assert detail["serverNow"] == page["serverNow"]
        assert detail["availability"] == expected
        assert detail["progress"]["graded"] == 1
        collection = read_ok(
            client, f"/teacher/tasks/{timed['taskId']}/collection", "CollectionPage"
        )
        assert collection["items"][0]["totalScore"] == 0
        assert collection["items"][0]["gradingStatus"] == "graded"
    open_page = read_ok(
        client,
        "/teacher/tasks",
        "TeacherTaskPage",
        status="open",
        **{"from": timed["publishedAt"], "to": iso(start + timedelta(microseconds=1))},
        page=2,
        pageSize=1,
    )
    assert open_page["total"] == 2 and len(open_page["items"]) == 1
    assert publication_rows(database) == before


def test_successful_request_replays_after_deadline_and_manual_close_without_new_assignments(
    client, database, records, monkeypatch
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    current = [datetime.now(UTC)]
    monkeypatch.setattr(service, "utcnow", lambda: current[0])
    task, body = publish_ok(
        client, paper, [records["class_a"]], closesAt=iso(current[0] + timedelta(seconds=1))
    )
    current[0] += timedelta(seconds=2)
    before = publication_rows(database)
    replay = request_write(client, "POST", "/teacher/tasks", body)
    assert replay.status_code == 200 and replay.json()["replayed"] is True
    assert replay.json()["task"]["availability"] == "expired"
    assert publication_rows(database) == before
    response = client.post(
        API + f"/teacher/tasks/{task['taskId']}/close",
        headers=headers(bootstrap(client)["csrfToken"]),
    )
    assert response.status_code == 200
    closed = publication_rows(database)
    current[0] += timedelta(days=1)
    repeated = request_write(client, "POST", "/teacher/tasks", body)
    assert repeated.status_code == 200 and repeated.json()["task"]["availability"] == "closed"
    assert publication_rows(database) == closed


def test_independent_nullable_timing_settings_are_accepted_without_starting_personal_timer(
    client, database, records
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    future = iso(datetime.now(UTC) + timedelta(days=1))
    for settings in (
        {"opensAt": future},
        {"closesAt": future},
        {"timeLimitMinutes": 1},
    ):
        current = read_ok(client, f"/teacher/papers/{paper['id']}", "PaperDetail")
        task, _ = publish_ok(client, current, [records["class_a"]], **settings)
        for field in ("opensAt", "closesAt", "timeLimitMinutes"):
            assert task[field] == settings.get(field)
    recipients = snapshot_rows(database, "SELECT * FROM public.task_students")
    assert len(recipients) == 3
    assert all(row["status"] == "not_started" and row["started_at"] is None for row in recipients)
    assert snapshot_rows(database, "SELECT id FROM public.answer_records") == []


def test_in_flight_success_replays_after_deadline_when_second_request_waits_for_admission(
    client, database, records, settings, monkeypatch
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    current = [datetime.now(UTC)]
    closes = current[0] + timedelta(seconds=1)
    monkeypatch.setattr(service, "utcnow", lambda: current[0])
    body = publish_body(paper, [records["class_a"]], closesAt=iso(closes))
    inserted, release = Event(), Event()
    original = repository.create_task

    def uncommitted_task(*args, **kwargs):
        result = original(*args, **kwargs)
        inserted.set()
        assert release.wait(timeout=5)
        return result

    monkeypatch.setattr(repository, "create_task", uncommitted_task)
    with TestClient(create_app(settings), base_url=ORIGIN, raise_server_exceptions=False) as other:
        login(other)
        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(request_write, client, "POST", "/teacher/tasks", body)
            assert inserted.wait(timeout=5)
            second = executor.submit(request_write, other, "POST", "/teacher/tasks", body)
            current[0] = closes
            release.set()
            responses = [first.result(timeout=10), second.result(timeout=10)]
    assert sorted(response.status_code for response in responses) == [200, 201]
    assert all(response.json()["task"]["availability"] == "expired" for response in responses)
    assert len(snapshot_rows(database, "SELECT id FROM public.tasks")) == 1
    assert len(snapshot_rows(database, "SELECT id FROM public.task_students")) == 1
    assert snapshot_rows(database, "SELECT id FROM public.answer_records") == []


def test_readiness_rejects_database_missing_the_new_timing_columns(settings):
    with verification_database() as isolated:
        isolated.require_disposable()
        with isolated.connect() as connection:
            connection.execute(
                "ALTER TABLE public.tasks DROP COLUMN opens_at, DROP COLUMN closes_at, "
                "DROP COLUMN time_limit_minutes"
            )
        app_settings = replace(settings, db_dsn=isolated.app_dsn)
        with TestClient(
            create_app(app_settings), base_url=ORIGIN, raise_server_exceptions=False
        ) as client:
            assert client.get("/health/live").status_code == 200
            assert_error(client.get("/health/ready"), 503, "DEPENDENCY_UNAVAILABLE")
