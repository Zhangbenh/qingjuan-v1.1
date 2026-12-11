from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

from .question_support import (
    create_question,
    question_payload,
    question_snapshot,
    seed_image_task,
    stored_files,
    uploaded_image,
)
from .roster_support import read_ok, request_write, snapshot_rows
from .support import ORIGIN
from .test_foundation_api import API, assert_contract, assert_error, bootstrap, headers, login


@pytest.mark.parametrize("kind", ["single", "multiple", "judge", "blank", "essay"])
def test_five_question_types_round_trip_without_changing_answer_text(
    client, database, records, kind
):
    login(client)
    payload = question_payload(kind)
    created = create_question(client, payload)
    assert created["createdBy"] == str(records["teacher_a"])
    assert created["status"] == "active"
    assert {
        key: value
        for key, value in created["content"].items()
        if key not in {"knowledgeTags", "knowledgeGroups"}
    } == payload["content"]
    assert isinstance(created["defaultScore"], int | float)
    assert read_ok(client, f"/teacher/questions/{created['id']}", "QuestionDetail") == created
    saved = request_write(
        client,
        "PUT",
        f"/teacher/questions/{created['id']}",
        {**payload, "expectedUpdatedAt": created["updatedAt"]},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["updatedAt"] == created["updatedAt"]
    sql_row = snapshot_rows(
        database,
        "SELECT question_type,reference_answer FROM public.questions WHERE id=%s",
        (created["id"],),
    )[0]
    assert sql_row["question_type"] == kind
    assert sql_row["reference_answer"] == payload["content"]["referenceAnswer"]


@pytest.mark.parametrize(
    "kind,change",
    [
        ("single", {"referenceAnswer": "MISSING"}),
        (
            "single",
            {
                "options": [
                    {"id": "A", "content": [{"type": "text", "text": "甲"}]},
                    {"id": "A", "content": [{"type": "text", "text": "乙"}]},
                ]
            },
        ),
        ("multiple", {"referenceAnswer": ["A", "MISSING"]}),
        ("blank", {"blankCount": 3}),
        ("essay", {"stem": [{"type": "text", "text": "   "}]}),
    ],
)
def test_cross_field_question_errors_leave_database_unchanged(client, database, kind, change):
    login(client)
    payload = question_payload(kind)
    payload["content"].update(change)
    response = request_write(client, "POST", "/teacher/questions", payload)
    assert_error(response, 422, "INVALID_QUESTION")
    assert snapshot_rows(database, "SELECT id FROM public.questions") == []


@pytest.mark.parametrize(
    "kind,change",
    [
        ("judge", {"referenceAnswer": True}),
        ("multiple", {"referenceAnswer": "A,B"}),
        ("blank", {"referenceAnswer": "温度,质量"}),
        ("single", {"createdBy": "forged"}),
    ],
)
def test_question_field_shapes_are_not_coerced_or_accepted_as_extra_fields(client, kind, change):
    login(client)
    payload = question_payload(kind)
    payload["content"].update(change)
    assert_error(
        request_write(client, "POST", "/teacher/questions", payload), 422, "VALIDATION_ERROR"
    )


@pytest.mark.parametrize("literal", ["0", "-1", "1.001", "1000000", "0.100000000000000000001"])
def test_score_checks_original_json_decimal_before_float_or_sql_rounding(client, literal):
    login(client)
    payload = question_payload(defaultScore="RAW_SCORE")
    raw = json.dumps(payload, ensure_ascii=False).replace('"RAW_SCORE"', literal)
    response = client.post(
        API + "/teacher/questions",
        headers={**headers(bootstrap(client)["csrfToken"]), "Content-Type": "application/json"},
        content=raw.encode(),
    )
    assert_error(response, 422, "VALIDATION_ERROR")


@pytest.mark.parametrize(
    "literal,value", [("0.1", 0.1), ("0.29", 0.29), ("1e-2", 0.01), ("999999.99", 999999.99)]
)
def test_legal_decimal_scores_are_json_numbers(client, literal, value):
    login(client)
    raw = json.dumps(question_payload(defaultScore="RAW_SCORE"), ensure_ascii=False).replace(
        '"RAW_SCORE"', literal
    )
    response = client.post(
        API + "/teacher/questions",
        headers={**headers(bootstrap(client)["csrfToken"]), "Content-Type": "application/json"},
        content=raw.encode(),
    )
    assert response.status_code == 201, response.text
    assert response.json()["defaultScore"] == value
    assert_contract(response, "QuestionDetail")


@pytest.mark.parametrize("literal", ["NaN", "Infinity", "-Infinity", "1e99999999999999999999999"])
def test_nonstandard_or_unrepresentable_json_numbers_are_invalid_json(client, literal):
    login(client)
    raw = json.dumps(question_payload(defaultScore="RAW_SCORE"), ensure_ascii=False).replace(
        '"RAW_SCORE"', literal
    )
    response = client.post(
        API + "/teacher/questions",
        headers={**headers(bootstrap(client)["csrfToken"]), "Content-Type": "application/json"},
        content=raw.encode(),
    )
    assert_error(response, 400, "INVALID_JSON")


def test_question_list_filters_literal_keywords_and_excludes_other_teachers(client):
    login(client)
    for text in ["含有%和_的题目", "普通实验题"]:
        payload = question_payload()
        payload["content"]["stem"] = [{"type": "text", "text": text}]
        create_question(client, payload)
    literal_percent = read_ok(client, "/teacher/questions", "QuestionPage", keyword="%")
    assert literal_percent["total"] == 1
    assert literal_percent["items"][0]["stemPreview"] == "含有%和_的题目"
    assert read_ok(client, "/teacher/questions", "QuestionPage", keyword="_")["total"] == 1
    assert (
        read_ok(
            client,
            "/teacher/questions",
            "QuestionPage",
            subject="科学",
            questionType="single",
            knowledgeNodeIds=question_payload()["content"]["knowledgePointIds"][0],
        )["total"]
        == 2
    )
    assert read_ok(client, "/teacher/questions", "QuestionPage", questionType="essay")["total"] == 0
    assert read_ok(client, "/teacher/questions", "QuestionPage", page=99, pageSize=1) == {
        "items": [],
        "page": 99,
        "pageSize": 1,
        "total": 2,
        "permissions": {"canEdit": True},
    }
    assert all(
        "referenceAnswer" not in row and "rubric" not in row for row in literal_percent["items"]
    )
    client.cookies.clear()
    login(client, "fixture.teacher.b")
    shared = read_ok(client, "/teacher/questions", "QuestionPage")
    assert shared["total"] == 2
    assert shared["permissions"]["canEdit"] is False


def test_question_details_and_writes_are_owner_only(client, settings):
    login(client)
    created = create_question(client)
    with TestClient(create_app(settings), base_url=ORIGIN) as other:
        login(other, "fixture.teacher.b")
        visible = other.get(API + f"/teacher/questions/{created['id']}")
        assert visible.status_code == 200
        assert visible.json()["allowedActions"] == ["read"]
        assert_error(
            request_write(
                other,
                "PUT",
                f"/teacher/questions/{created['id']}",
                {**question_payload(), "expectedUpdatedAt": created["updatedAt"]},
            ),
            403,
            "FORBIDDEN",
        )
        assert_error(
            request_write(
                other,
                "PATCH",
                f"/teacher/questions/{created['id']}/status",
                {"status": "archived", "expectedUpdatedAt": created["updatedAt"]},
            ),
            403,
            "FORBIDDEN",
        )
    with TestClient(create_app(settings), base_url=ORIGIN) as student:
        login(student, "fixture.student")
        assert_error(student.get(API + "/teacher/questions"), 403, "FORBIDDEN")
        assert_error(student.get(API + f"/teacher/questions/{created['id']}"), 403, "FORBIDDEN")


def test_archive_restore_and_old_timestamp_cannot_overwrite_new_content(client):
    login(client)
    created = create_question(client)
    archived = request_write(
        client,
        "PATCH",
        f"/teacher/questions/{created['id']}/status",
        {"status": "archived", "expectedUpdatedAt": created["updatedAt"]},
    )
    assert archived.status_code == 200
    assert_contract(archived, "QuestionDetail")
    assert archived.json()["id"] == created["id"]
    assert "edit" not in archived.json()["allowedActions"]
    assert_error(
        request_write(
            client,
            "PUT",
            f"/teacher/questions/{created['id']}",
            {**question_payload(), "expectedUpdatedAt": created["updatedAt"]},
        ),
        409,
        "UPDATE_CONFLICT",
    )
    assert_error(
        request_write(
            client,
            "PUT",
            f"/teacher/questions/{created['id']}",
            {**question_payload(), "expectedUpdatedAt": archived.json()["updatedAt"]},
        ),
        409,
        "STATE_CONFLICT",
    )
    assert read_ok(client, "/teacher/questions", "QuestionPage")["total"] == 0
    assert read_ok(client, "/teacher/questions", "QuestionPage", status="archived")["total"] == 1
    same = request_write(
        client,
        "PATCH",
        f"/teacher/questions/{created['id']}/status",
        {"status": "archived", "expectedUpdatedAt": archived.json()["updatedAt"]},
    )
    assert same.json() == archived.json()
    assert_error(
        request_write(
            client,
            "PATCH",
            f"/teacher/questions/{created['id']}/status",
            {"status": "active", "expectedUpdatedAt": created["updatedAt"]},
        ),
        409,
        "UPDATE_CONFLICT",
    )
    restored = request_write(
        client,
        "PATCH",
        f"/teacher/questions/{created['id']}/status",
        {"status": "active", "expectedUpdatedAt": archived.json()["updatedAt"]},
    )
    assert restored.status_code == 200
    assert restored.json()["content"] == created["content"]


def test_question_edit_racing_archive_uses_one_row_cas(client, settings):
    login(client)
    created = create_question(client)
    barrier = Barrier(2)
    with TestClient(create_app(settings), base_url=ORIGIN) as other:
        login(other)

        def edit():
            barrier.wait(timeout=5)
            body = question_payload(defaultScore=8)
            return request_write(
                client,
                "PUT",
                f"/teacher/questions/{created['id']}",
                {**body, "expectedUpdatedAt": created["updatedAt"]},
            )

        def archive():
            barrier.wait(timeout=5)
            return request_write(
                other,
                "PATCH",
                f"/teacher/questions/{created['id']}/status",
                {"status": "archived", "expectedUpdatedAt": created["updatedAt"]},
            )

        with ThreadPoolExecutor(max_workers=2) as executor:
            first, second = executor.submit(edit), executor.submit(archive)
            outcomes = [first.result(timeout=15), second.result(timeout=15)]
    assert sorted(response.status_code for response in outcomes) == [200, 409]
    conflict = next(response for response in outcomes if response.status_code == 409)
    assert_error(conflict, 409, "UPDATE_CONFLICT")


def test_question_image_replacement_preserves_nonempty_historical_snapshot_and_answer(
    client, database, records, settings
):
    login(client)
    old = uploaded_image(client)
    payload = question_payload("essay")
    payload["content"]["stem"].append({"type": "image", "mediaId": old["mediaId"], "alt": "原始图"})
    created = create_question(client, payload)
    history = seed_image_task(
        database,
        records,
        question_snapshot(database, created["id"]),
        student_status="submitted",
        source_question_id=created["id"],
    )
    item_before = snapshot_rows(
        database, "SELECT * FROM public.paper_items WHERE id=%s", (history["item"],)
    )
    recipient_before = snapshot_rows(
        database, "SELECT * FROM public.task_students WHERE id=%s", (history["recipient"],)
    )
    answers_before = snapshot_rows(
        database,
        "SELECT * FROM public.answer_records WHERE task_student_id=%s",
        (history["recipient"],),
    )
    files_before = stored_files(settings.media_root)
    replacement = uploaded_image(client)
    changed = deepcopy(payload)
    changed["content"]["stem"] = [
        {"type": "text", "text": "替换后的新题干"},
        {"type": "image", "mediaId": replacement["mediaId"], "alt": "新图"},
    ]
    updated = request_write(
        client,
        "PUT",
        f"/teacher/questions/{created['id']}",
        {**changed, "expectedUpdatedAt": created["updatedAt"]},
    )
    assert updated.status_code == 200, updated.text
    archived = request_write(
        client,
        "PATCH",
        f"/teacher/questions/{created['id']}/status",
        {"status": "archived", "expectedUpdatedAt": updated.json()["updatedAt"]},
    )
    assert archived.status_code == 200
    assert (
        snapshot_rows(database, "SELECT * FROM public.paper_items WHERE id=%s", (history["item"],))
        == item_before
    )
    assert (
        snapshot_rows(
            database, "SELECT * FROM public.task_students WHERE id=%s", (history["recipient"],)
        )
        == recipient_before
    )
    assert (
        snapshot_rows(
            database,
            "SELECT * FROM public.answer_records WHERE task_student_id=%s",
            (history["recipient"],),
        )
        == answers_before
    )
    after = stored_files(settings.media_root)
    assert all(after[key] == value for key, value in files_before.items())
    assert client.get(old["contentUrl"]).status_code == 200


def test_pure_image_stem_has_a_truthful_list_preview(client):
    login(client)
    media = uploaded_image(client)
    payload = question_payload("essay")
    payload["content"]["stem"] = [
        {"type": "text", "text": "   "},
        {"type": "image", "mediaId": media["mediaId"]},
    ]
    created = create_question(client, payload)
    result = read_ok(client, "/teacher/questions", "QuestionPage")
    assert result["items"][0]["id"] == created["id"]
    assert result["items"][0]["stemPreview"] == "图片题干"


def test_question_update_failure_rolls_back_content_and_timestamp(client, database, monkeypatch):
    from app.modules.questions import repository

    login(client)
    created = create_question(client)
    before = snapshot_rows(database, "SELECT * FROM public.questions WHERE id=%s", (created["id"],))
    original = repository.update_question

    def fail_after_update(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("fixture question failure after SQL update")

    with monkeypatch.context() as patch:
        patch.setattr(repository, "update_question", fail_after_update)
        response = request_write(
            client,
            "PUT",
            f"/teacher/questions/{created['id']}",
            {
                **question_payload("essay", defaultScore=9),
                "expectedUpdatedAt": created["updatedAt"],
            },
        )
    assert_error(response, 500, "INTERNAL_ERROR")
    assert (
        snapshot_rows(database, "SELECT * FROM public.questions WHERE id=%s", (created["id"],))
        == before
    )
