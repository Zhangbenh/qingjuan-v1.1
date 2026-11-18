from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Event
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.db import Database
from app.main import create_app
from app.modules.classes import repository as class_repository
from app.modules.tasks import repository

from .paper_support import create_paper, new_item, save_body
from .roster_support import create_class, read_ok, request_write, snapshot_rows
from .support import ORIGIN
from .task_support import (
    publication_rows,
    publish_body,
    publish_ok,
    seed_recipient_answers,
    task_business,
)
from .test_foundation_api import API, assert_error, bootstrap, headers, login
from .test_roster_concurrency import race


@pytest.mark.parametrize(
    "phase", ["lock-paper", "task", "first-recipient", "last-recipient", "result-read", "close"]
)
def test_publication_and_close_partial_sql_failures_roll_back_every_business_record(
    client, database, records, monkeypatch, phase
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    task = None
    if phase == "close":
        task, _ = publish_ok(client, paper, [records["class_a"], records["class_b"]])
        seed_recipient_answers(database, task, paper, draft_ids=[records["student"]])
    before = publication_rows(database)
    name = {
        "lock-paper": "lock_paper_status",
        "task": "create_task",
        "result-read": "read_task",
        "close": "close_task",
    }.get(phase, "create_recipient")
    original = getattr(repository, name)
    calls = 0

    def fault_after_sql(*args, **kwargs):
        nonlocal calls
        result = original(*args, **kwargs)
        calls += 1
        if phase != "last-recipient" or calls == 2:
            raise RuntimeError("temporary publication partial-write failure")
        return result

    monkeypatch.setattr(repository, name, fault_after_sql)
    if phase == "close":
        response = client.post(
            API + f"/teacher/tasks/{task['taskId']}/close",
            headers=headers(bootstrap(client)["csrfToken"]),
        )
    else:
        response = request_write(
            client,
            "POST",
            "/teacher/tasks",
            publish_body(paper, [records["class_a"], records["class_b"]]),
        )
    assert_error(response, 500, "INTERNAL_ERROR")
    assert calls == (2 if phase == "last-recipient" else 1)
    assert publication_rows(database) == before


def test_publish_forces_read_committed_even_when_pool_sessions_default_to_serializable(
    settings, records, monkeypatch
):
    original_configure, original_create = Database.configure, repository.create_task
    seen = []

    def serializable_session(conn):
        original_configure(conn)
        conn.execute("SET default_transaction_isolation='serializable'")

    def inspect_transaction(conn, *args, **kwargs):
        defaults = conn.execute("SHOW default_transaction_isolation").fetchone()
        isolation = conn.execute("SHOW transaction_isolation").fetchone()
        seen.append((next(iter(defaults.values())), next(iter(isolation.values()))))
        return original_create(conn, *args, **kwargs)

    monkeypatch.setattr(Database, "configure", staticmethod(serializable_session))
    monkeypatch.setattr(repository, "create_task", inspect_transaction)
    with TestClient(create_app(settings), base_url=ORIGIN, raise_server_exceptions=False) as client:
        login(client)
        paper = create_paper(client, [new_item()])["paper"]
        publish_ok(client, paper, [records["class_a"]])
    assert seen == [("serializable", "read committed")]


def test_publish_waits_for_database_request_lock_held_by_independent_connection(
    client, database, records, monkeypatch
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    body = publish_body(paper, [records["class_a"]])
    attempted = Event()
    original = repository.lock_request

    def observed(conn, request_id):
        attempted.set()
        return original(conn, request_id)

    monkeypatch.setattr(repository, "lock_request", observed)
    with ThreadPoolExecutor(max_workers=1) as executor:
        with database.connect() as independent:
            original(independent, UUID(body["requestId"]))
            future = executor.submit(request_write, client, "POST", "/teacher/tasks", body)
            assert attempted.wait(timeout=5)
            assert not future.done()
        response = future.result(timeout=10)
    assert response.status_code == 201, response.text
    assert len(snapshot_rows(database, "SELECT id FROM public.tasks")) == 1


@pytest.mark.parametrize("different_paper", [False, True])
def test_primary_key_fallback_rolls_back_then_rechecks_in_a_fresh_transaction(
    client, database, records, monkeypatch, different_paper
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    task, original_body = publish_ok(client, paper, [records["class_a"]])
    current = read_ok(client, f"/teacher/papers/{paper['id']}", "PaperDetail")
    target = create_paper(client, [new_item()])["paper"] if different_paper else current
    body = {
        **original_body,
        "paperId": target["id"],
        "expectedPaperUpdatedAt": target["updatedAt"],
    }
    before = publication_rows(database)
    original_find = repository.find_task
    transactions = []

    def initially_unseen(conn, task_id, *, lock=False):
        transactions.append(conn.execute("SELECT txid_current() AS id").fetchone()["id"])
        if len(transactions) == 1:
            # Exercise the PK safety net as if an external writer had committed
            # outside the cooperative request-lock protocol after our lookup.
            return None
        return original_find(conn, task_id, lock=lock)

    monkeypatch.setattr(repository, "find_task", initially_unseen)
    response = request_write(client, "POST", "/teacher/tasks", body)
    if different_paper:
        assert_error(response, 409, "PUBLISH_REQUEST_CONFLICT")
    else:
        assert response.status_code == 200 and response.json()["replayed"] is True
        assert response.json()["task"]["taskId"] == task["taskId"]
    assert len(transactions) == 2 and transactions[0] != transactions[1]
    assert publication_rows(database) == before


@pytest.mark.parametrize("changed_payload", [False, True])
def test_concurrent_same_request_across_independent_apps_creates_one_complete_distribution(
    client, database, records, settings, changed_payload
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    body = publish_body(paper, [records["class_a"], records["class_b"]])
    with TestClient(create_app(settings), base_url=ORIGIN, raise_server_exceptions=False) as other:
        login(other)
        second = {**body, "title": "同编号不同标题"} if changed_payload else deepcopy(body)
        responses = race(
            lambda: request_write(client, "POST", "/teacher/tasks", body),
            lambda: request_write(other, "POST", "/teacher/tasks", second),
        )
    assert sorted(response.status_code for response in responses) == (
        [201, 409] if changed_payload else [200, 201]
    )
    if changed_payload:
        assert_error(
            next(response for response in responses if response.status_code == 409),
            409,
            "PUBLISH_REQUEST_CONFLICT",
        )
    else:
        assert task_business(responses[0].json()["task"]) == task_business(
            responses[1].json()["task"]
        )
        assert {response.json()["replayed"] for response in responses} == {False, True}
    assert len(snapshot_rows(database, "SELECT id FROM public.tasks")) == 1
    assert len(snapshot_rows(database, "SELECT id FROM public.task_students")) == 2
    assert snapshot_rows(database, "SELECT id FROM public.answer_records") == []


def test_distinct_requests_can_publish_the_same_locked_paper_without_changing_it(
    client, database, records, settings
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    publish_ok(client, paper, [records["class_a"]])
    locked = read_ok(client, f"/teacher/papers/{paper['id']}", "PaperDetail")
    before = snapshot_rows(database, "SELECT * FROM public.papers ORDER BY id")
    left, right = (
        publish_body(locked, [records["class_a"]]),
        publish_body(locked, [records["class_b"]]),
    )
    with TestClient(create_app(settings), base_url=ORIGIN, raise_server_exceptions=False) as other:
        login(other)
        responses = race(
            lambda: request_write(client, "POST", "/teacher/tasks", left),
            lambda: request_write(other, "POST", "/teacher/tasks", right),
        )
    assert all(response.status_code == 201 for response in responses)
    assert {response.json()["task"]["taskId"] for response in responses} == {
        left["requestId"],
        right["requestId"],
    }
    assert len(snapshot_rows(database, "SELECT id FROM public.tasks")) == 3
    assert snapshot_rows(database, "SELECT * FROM public.papers ORDER BY id") == before


@pytest.mark.parametrize("other_operation", ["save", "archive"])
def test_first_publication_competing_with_paper_change_has_one_atomic_winner(
    client, database, records, settings, other_operation
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    body = publish_body(paper, [records["class_a"], records["class_b"]])
    with TestClient(create_app(settings), base_url=ORIGIN, raise_server_exceptions=False) as other:
        login(other)

        def change():
            if other_operation == "save":
                return request_write(
                    other,
                    "PUT",
                    f"/teacher/papers/{paper['id']}",
                    save_body(paper, title="另一个窗口的新卷"),
                )
            return request_write(
                other,
                "PATCH",
                f"/teacher/papers/{paper['id']}/status",
                {"status": "archived", "expectedUpdatedAt": paper["updatedAt"]},
            )

        published, changed = race(
            lambda: request_write(client, "POST", "/teacher/tasks", body), change
        )
    if published.status_code == 201:
        assert_error(changed, 409, "UPDATE_CONFLICT")
        assert len(snapshot_rows(database, "SELECT id FROM public.task_students")) == 2
        assert (
            read_ok(client, f"/teacher/papers/{paper['id']}", "PaperDetail")["status"] == "locked"
        )
    else:
        assert changed.status_code == 200, changed.text
        assert_error(published, 409, "UPDATE_CONFLICT")
        assert snapshot_rows(database, "SELECT id FROM public.tasks") == []
        assert snapshot_rows(database, "SELECT id FROM public.task_students") == []
        current = read_ok(client, f"/teacher/papers/{paper['id']}", "PaperDetail")
        assert current["status"] == ("draft" if other_operation == "save" else "archived")


@pytest.mark.parametrize("change", ["disable", "transfer"])
def test_publication_competing_with_student_changes_freezes_one_complete_scope(
    client, database, records, settings, change
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    target = create_class(client)
    source_path = f"/teacher/classes/{records['class_a']}/students/{records['student']}"
    student = read_ok(client, source_path, "StudentDetail")
    body = publish_body(paper, [records["class_a"]])
    with TestClient(create_app(settings), base_url=ORIGIN, raise_server_exceptions=False) as other:
        login(other)

        def change_student():
            if change == "disable":
                return request_write(
                    other,
                    "PATCH",
                    source_path,
                    {"status": "disabled", "expectedUpdatedAt": student["updatedAt"]},
                )
            return request_write(
                other,
                "POST",
                source_path + "/transfer",
                {"sourceMembershipId": student["membershipId"], "targetClassId": target["id"]},
            )

        published, changed = race(
            lambda: request_write(client, "POST", "/teacher/tasks", body), change_student
        )
    assert changed.status_code == 200, changed.text
    if published.status_code == 201:
        frozen = read_ok(client, f"/teacher/tasks/{body['requestId']}/collection", "CollectionPage")
        assert frozen["total"] == 1
        assert frozen["items"][0]["student"]["classId"] == str(records["class_a"])
        assert frozen["items"][0]["student"]["number"] == "FIXTURE-001"
    else:
        assert_error(published, 409, "SCOPE_CONFLICT")
        assert snapshot_rows(database, "SELECT id FROM public.tasks") == []
        assert read_ok(client, f"/teacher/papers/{paper['id']}", "PaperDetail")["status"] == "draft"


def test_publication_and_other_manager_teaching_changes_observe_management_lock_before_actor_locks(
    client, database, records, settings, monkeypatch
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    body = publish_body(paper, [records["class_b"]])
    publishing, release, manager_entered = Event(), Event(), Event()
    original_request, original_classes = repository.lock_request, class_repository.lock_classes

    def paused_request(conn, request_id):
        publishing.set()
        assert release.wait(timeout=5)
        return original_request(conn, request_id)

    def observed_manager(conn, class_ids):
        manager_entered.set()
        return original_classes(conn, class_ids)

    monkeypatch.setattr(repository, "lock_request", paused_request)
    monkeypatch.setattr(class_repository, "lock_classes", observed_manager)
    with TestClient(
        create_app(settings), base_url=ORIGIN, raise_server_exceptions=False
    ) as manager:
        login(manager, "fixture.teacher.b")
        before = read_ok(
            manager, f"/teacher/classes/{records['class_b']}/teachers", "ClassTeachersResult"
        )
        payload = {
            "teachers": [
                {"teacherId": str(records["teacher_a"]), "subject": "科学"},
                {"teacherId": str(records["teacher_b"]), "subject": "科学"},
            ],
            "expectedUpdatedAt": before["classUpdatedAt"],
        }
        with ThreadPoolExecutor(max_workers=2) as executor:
            publication = executor.submit(request_write, client, "POST", "/teacher/tasks", body)
            try:
                assert publishing.wait(timeout=5)
                update = executor.submit(
                    request_write,
                    manager,
                    "PUT",
                    f"/teacher/classes/{records['class_b']}/teachers",
                    payload,
                )
                # Manager admission must wait before locking teacher B, the class, or teacher A.
                assert not manager_entered.wait(timeout=0.1)
            finally:
                release.set()
            published, configured = publication.result(timeout=10), update.result(timeout=10)
        assert published.status_code == 201, published.text
        assert configured.status_code == 200, configured.text
        assert manager_entered.is_set()
    assert len(snapshot_rows(database, "SELECT id FROM public.task_students")) == 1


def test_publication_competing_with_removing_subject_teacher_does_not_reauthorize_old_relationship(
    client, database, records, settings
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    body = publish_body(paper, [records["class_b"]])
    with TestClient(
        create_app(settings), base_url=ORIGIN, raise_server_exceptions=False
    ) as manager:
        login(manager, "fixture.teacher.b")
        before = read_ok(
            manager, f"/teacher/classes/{records['class_b']}/teachers", "ClassTeachersResult"
        )
        payload = {
            "teachers": [{"teacherId": str(records["teacher_b"]), "subject": "科学"}],
            "expectedUpdatedAt": before["classUpdatedAt"],
        }
        published, revoked = race(
            lambda: request_write(client, "POST", "/teacher/tasks", body),
            lambda: request_write(
                manager, "PUT", f"/teacher/classes/{records['class_b']}/teachers", payload
            ),
        )
    assert revoked.status_code == 200, revoked.text
    if published.status_code == 201:
        assert (
            read_ok(client, f"/teacher/tasks/{body['requestId']}", "TeacherTaskDetail")["progress"][
                "expected"
            ]
            == 1
        )
        assert request_write(client, "POST", "/teacher/tasks", body).status_code == 200
    else:
        assert_error(published, 404, "RESOURCE_NOT_FOUND")
        assert snapshot_rows(database, "SELECT id FROM public.tasks") == []
    locked_or_draft = read_ok(client, f"/teacher/papers/{paper['id']}", "PaperDetail")
    assert_error(
        request_write(
            client, "POST", "/teacher/tasks", publish_body(locked_or_draft, [records["class_b"]])
        ),
        404,
        "RESOURCE_NOT_FOUND",
    )


def test_concurrent_close_keeps_one_end_time_and_does_not_modify_recipients(
    client, database, records, settings
):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    task, _ = publish_ok(client, paper, [records["class_a"]])
    frozen = snapshot_rows(database, "SELECT * FROM public.task_students")
    with TestClient(create_app(settings), base_url=ORIGIN, raise_server_exceptions=False) as other:
        login(other)
        responses = race(
            lambda: client.post(
                API + f"/teacher/tasks/{task['taskId']}/close",
                headers=headers(bootstrap(client)["csrfToken"]),
            ),
            lambda: other.post(
                API + f"/teacher/tasks/{task['taskId']}/close",
                headers=headers(bootstrap(other)["csrfToken"]),
            ),
        )
    assert all(response.status_code == 200 for response in responses)
    assert responses[0].json() == responses[1].json()
    assert snapshot_rows(database, "SELECT * FROM public.task_students") == frozen


def test_collection_packet_remains_consistent_when_independent_student_write_commits_before_response(
    client, database, records, monkeypatch
):
    login(client)
    paper = create_paper(client, [new_item("judge", score=5)])["paper"]
    task, _ = publish_ok(client, paper, [records["class_a"]])
    read_packet, release = Event(), Event()
    original = repository.collection

    def hold_packet(*args, **kwargs):
        result = original(*args, **kwargs)
        read_packet.set()
        assert release.wait(timeout=5)
        return result

    monkeypatch.setattr(repository, "collection", hold_packet)
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(client.get, API + f"/teacher/tasks/{task['taskId']}/collection")
        try:
            assert read_packet.wait(timeout=5)
            # This independent connection represents the future student transaction,
            # and does not acquire the publisher's user/session lock.
            seed_recipient_answers(
                database,
                task,
                paper,
                submitted_scores={records["student"]: [0]},
                automatic=True,
            )
        finally:
            release.set()
        response = future.result(timeout=10)
    assert response.status_code == 200
    assert response.json()["progress"]["submitted"] == 0
    assert response.json()["items"][0]["answerStatus"] == "not_started"
    monkeypatch.setattr(repository, "collection", original)
    current = read_ok(client, f"/teacher/tasks/{task['taskId']}/collection", "CollectionPage")
    assert current["progress"]["submitted"] == current["progress"]["graded"] == 1
    assert current["items"][0]["answerStatus"] == "submitted"
    assert current["items"][0]["totalScore"] == 0
