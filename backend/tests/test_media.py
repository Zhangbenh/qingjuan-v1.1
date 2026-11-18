from __future__ import annotations

from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import create_app

from .question_support import (
    create_question,
    image_bytes,
    media_rows,
    question_payload,
    question_snapshot,
    seed_image_task,
    stored_files,
    upload_image,
    uploaded_image,
)
from .roster_support import request_write, snapshot_rows
from .support import ORIGIN
from .test_foundation_api import API, assert_error, bootstrap, headers, login


@pytest.mark.parametrize(
    "fmt,mime,extension",
    [("PNG", "image/png", "png"), ("JPEG", "image/jpeg", "jpg"), ("WEBP", "image/webp", "webp")],
)
def test_supported_static_images_round_trip_original_bytes_and_private_headers(
    client, database, settings, fmt, mime, extension
):
    login(client)
    original = image_bytes(fmt)
    result = uploaded_image(client, original, mime=mime, name="图像验证." + extension)
    assert result["sizeBytes"] == len(original)
    assert result["mimeType"] == mime
    assert "storageKey" not in result
    response = client.get(result["contentUrl"])
    assert response.status_code == 200
    assert response.content == original
    assert response.headers["content-type"] == mime
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "x-trace-id" in response.headers
    row = media_rows(database)[0]
    assert row["size_bytes"] == len(original)
    assert (settings.media_root / row["storage_key"]).read_bytes() == original


def test_upload_larger_than_json_limit_uses_multipart_budget(client, settings):
    login(client)
    original = image_bytes(size=(1024, 1024), uncompressed=True)
    assert 2 * 1024 * 1024 < len(original) < 5 * 1024 * 1024
    result = uploaded_image(client, original)
    assert client.get(result["contentUrl"]).content == original
    raw = b" " * (settings.max_body_bytes + 1)
    response = client.post(
        API + "/teacher/questions",
        headers={**headers(bootstrap(client)["csrfToken"]), "Content-Type": "application/json"},
        content=raw,
    )
    assert_error(response, 413, "PAYLOAD_TOO_LARGE")


def test_upload_size_limits_and_unknown_lengths_leave_no_metadata_or_files(
    client, database, settings
):
    login(client)
    too_big_file = image_bytes() + b"0" * (5 * 1024 * 1024 + 1)
    assert_error(upload_image(client, too_big_file), 413, "FILE_TOO_LARGE")
    boundary = "TEST-BOUNDARY"
    prefix = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="large.png"\r\nContent-Type: image/png\r\n\r\n'
    ).encode()
    suffix = f"\r\n--{boundary}--\r\n".encode()

    def chunks():
        yield prefix
        for _ in range(7):
            yield b"0" * (1024 * 1024)
        yield suffix

    response = client.post(
        API + "/teacher/media",
        headers={
            **headers(bootstrap(client)["csrfToken"]),
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        content=chunks(),
    )
    assert_error(response, 413, "PAYLOAD_TOO_LARGE")
    assert media_rows(database) == []
    assert stored_files(settings.media_root) == {}


@pytest.mark.parametrize(
    "content", [b"", b"not an image", b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xffbroken"]
)
def test_empty_signature_only_or_corrupt_images_are_not_persisted(
    client, database, settings, content
):
    login(client)
    assert_error(upload_image(client, content), 422, "INVALID_IMAGE")
    assert media_rows(database) == []
    assert stored_files(settings.media_root) == {}


def test_unsupported_actual_format_and_animation_are_rejected(client, database, settings):
    login(client)
    assert_error(
        upload_image(client, image_bytes("GIF"), name="pretend.png"), 415, "UNSUPPORTED_MEDIA_TYPE"
    )
    for fmt, mime in [("PNG", "image/png"), ("WEBP", "image/webp")]:
        first, second = Image.new("RGB", (3, 3), "red"), Image.new("RGB", (3, 3), "blue")
        stream = BytesIO()
        first.save(stream, format=fmt, save_all=True, append_images=[second], duration=100, loop=0)
        first.close()
        second.close()
        assert_error(upload_image(client, stream.getvalue(), mime=mime), 422, "INVALID_IMAGE")
    assert media_rows(database) == []
    assert stored_files(settings.media_root) == {}


def test_image_pixel_cap_is_checked_even_when_compressed_file_is_small(client):
    login(client)
    excessive = image_bytes(size=(5001, 5000))
    assert len(excessive) < 5 * 1024 * 1024
    assert_error(upload_image(client, excessive), 422, "INVALID_IMAGE")
    at_cap = image_bytes(size=(5000, 5000))
    allowed = uploaded_image(client, at_cap)
    assert allowed["sizeBytes"] == len(at_cap)


def test_file_names_never_choose_storage_paths_and_uploads_never_overwrite(
    client, database, settings
):
    login(client)
    first_bytes, second_bytes = image_bytes(color=(1, 2, 3)), image_bytes(color=(3, 2, 1))
    first = uploaded_image(client, first_bytes, name="../../图像.png")
    second = uploaded_image(client, second_bytes, name="../../图像.png")
    assert first["mediaId"] != second["mediaId"]
    for row in media_rows(database):
        relative = Path(row["storage_key"])
        assert not relative.is_absolute()
        assert ".." not in relative.parts
        assert (
            (settings.media_root / relative).resolve().is_relative_to(settings.media_root.resolve())
        )
    assert "/" not in first["originalName"] and "\\" not in first["originalName"]
    assert client.get(first["contentUrl"]).content == first_bytes
    assert client.get(second["contentUrl"]).content == second_bytes


def test_multipart_boundary_fields_and_authentication_are_enforced(client, settings):
    anonymous = bootstrap(client)
    denied = client.post(
        API + "/teacher/media",
        headers=headers(anonymous["csrfToken"]),
        files={"file": ("tiny.png", image_bytes(), "image/png")},
    )
    assert_error(denied, 401, "SESSION_REQUIRED")
    state = login(client)
    no_csrf = client.post(
        API + "/teacher/media",
        headers={"Origin": ORIGIN},
        files={"file": ("tiny.png", image_bytes(), "image/png")},
    )
    assert_error(no_csrf, 403, "CSRF_INVALID")
    extra = upload_image(client, extra={"uploadedBy": "forged"})
    assert_error(extra, 422, "VALIDATION_ERROR")
    repeated = client.post(
        API + "/teacher/media",
        headers=headers(state["csrfToken"]),
        files=[
            ("file", ("first.png", image_bytes(), "image/png")),
            ("file", ("second.png", image_bytes(), "image/png")),
        ],
    )
    assert_error(repeated, 422, "VALIDATION_ERROR")
    json_body = client.post(
        API + "/teacher/media", headers=headers(state["csrfToken"]), json={"file": "not-multipart"}
    )
    assert_error(json_body, 415, "UNSUPPORTED_MEDIA_TYPE")
    with TestClient(create_app(settings), base_url=ORIGIN) as student:
        state = login(student, "fixture.student")
        forbidden = student.post(
            API + "/teacher/media",
            headers=headers(state["csrfToken"]),
            files={"file": ("tiny.png", image_bytes(), "image/png")},
        )
        assert_error(forbidden, 403, "FORBIDDEN")


def test_upload_io_and_sql_failures_compensate_without_success_or_incomplete_metadata(
    client, database, settings, monkeypatch
):
    from app.modules.media import repository, storage

    login(client)
    with monkeypatch.context() as patch:
        patch.setattr(
            storage,
            "store_original",
            lambda *args, **kwargs: (_ for _ in ()).throw(PermissionError("fixture disk error")),
        )
        assert_error(upload_image(client), 503, "DEPENDENCY_UNAVAILABLE")
    assert media_rows(database) == []
    assert stored_files(settings.media_root) == {}
    original = repository.insert_media

    def fail_after_insert(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("fixture SQL workflow failure")

    with monkeypatch.context() as patch:
        patch.setattr(repository, "insert_media", fail_after_insert)
        assert_error(upload_image(client), 500, "INTERNAL_ERROR")
    assert media_rows(database) == []
    assert stored_files(settings.media_root) == {}


def test_confirmed_transaction_abort_removes_file_but_unknown_commit_preserves_it(
    client, app, database, settings, monkeypatch
):
    from app.modules.media import repository

    login(client)
    original_transaction = app.state.auth.db.transaction
    original_insert = repository.insert_media
    inserted = [False]

    def mark_inserted(*args, **kwargs):
        result = original_insert(*args, **kwargs)
        inserted[0] = True
        return result

    @contextmanager
    def known_abort():
        with original_transaction() as connection:
            yield connection
            if inserted[0]:
                inserted[0] = False
                raise psycopg.errors.CheckViolation("fixture confirmed server rollback")

    with monkeypatch.context() as patch:
        patch.setattr(repository, "insert_media", mark_inserted)
        patch.setattr(app.state.auth.db, "transaction", known_abort)
        assert_error(upload_image(client), 500, "INTERNAL_ERROR")
    assert media_rows(database) == []
    assert stored_files(settings.media_root) == {}

    @contextmanager
    def unknown_after_commit():
        with original_transaction() as connection:
            yield connection
        if inserted[0]:
            inserted[0] = False
            raise psycopg.OperationalError("fixture commit acknowledgement lost")

    with monkeypatch.context() as patch:
        patch.setattr(repository, "insert_media", mark_inserted)
        patch.setattr(app.state.auth.db, "transaction", unknown_after_commit)
        assert_error(upload_image(client), 503, "DEPENDENCY_UNAVAILABLE")
    rows = media_rows(database)
    assert len(rows) == 1
    original = image_bytes()
    assert (settings.media_root / rows[0]["storage_key"]).read_bytes() == original
    assert client.get(API + f"/media/{rows[0]['id']}/content").content == original


def test_unauthorized_media_and_forged_question_reference_never_grant_access(
    client, settings, database
):
    login(client)
    private = uploaded_image(client)
    with TestClient(create_app(settings), base_url=ORIGIN) as other:
        login(other, "fixture.teacher.b")
        assert_error(other.get(private["contentUrl"]), 404, "RESOURCE_NOT_FOUND")
        assert_error(other.get(API + f"/media/{uuid4()}/content"), 404, "RESOURCE_NOT_FOUND")
        payload = question_payload("essay")
        payload["content"]["stem"].append({"type": "image", "mediaId": private["mediaId"]})
        assert_error(
            request_write(other, "POST", "/teacher/questions", payload), 404, "RESOURCE_NOT_FOUND"
        )
        own = create_question(other, question_payload("essay"))
        assert_error(
            request_write(
                other,
                "PUT",
                f"/teacher/questions/{own['id']}",
                {**payload, "expectedUpdatedAt": own["updatedAt"]},
            ),
            404,
            "RESOURCE_NOT_FOUND",
        )
        assert_error(other.get(private["contentUrl"]), 404, "RESOURCE_NOT_FOUND")
    row = snapshot_rows(database, "SELECT stem FROM public.questions WHERE id=%s", (own["id"],))[0]
    assert all(block["type"] != "image" for block in row["stem"])


def test_image_limit_counts_distinct_ids_across_stem_and_options(client):
    login(client)
    images = [uploaded_image(client) for _ in range(5)]
    payload = question_payload()
    payload["content"]["stem"] = [
        {"type": "image", "mediaId": image["mediaId"]} for image in images[:4]
    ]
    payload["content"]["options"][0]["content"] = [
        {"type": "image", "mediaId": images[0]["mediaId"]}
    ]
    created = create_question(client, payload)
    payload["content"]["options"][1]["content"].append(
        {"type": "image", "mediaId": images[4]["mediaId"]}
    )
    assert_error(
        request_write(
            client,
            "PUT",
            f"/teacher/questions/{created['id']}",
            {**payload, "expectedUpdatedAt": created["updatedAt"]},
        ),
        422,
        "INVALID_QUESTION",
    )


@pytest.mark.parametrize(
    "student_status,task_status,allowed",
    [
        ("not_started", "open", True),
        ("draft", "open", True),
        ("draft", "closed", True),
        ("not_started", "closed", False),
        ("submitted", "open", False),
        ("submitted", "closed", False),
    ],
)
def test_student_media_access_follows_frozen_task_and_question_readability(
    client, database, records, settings, student_status, task_status, allowed
):
    login(client)
    image = uploaded_image(client)
    payload = question_payload("essay")
    payload["content"]["stem"].append({"type": "image", "mediaId": image["mediaId"]})
    question = create_question(client, payload)
    seed_image_task(
        database,
        records,
        question_snapshot(database, question["id"]),
        student_status=student_status,
        task_status=task_status,
    )
    with TestClient(create_app(settings), base_url=ORIGIN) as student:
        login(student, "fixture.student")
        response = student.get(image["contentUrl"])
        if allowed:
            assert response.status_code == 200, response.text
            assert response.content == image_bytes()
        else:
            assert_error(response, 404, "RESOURCE_NOT_FOUND")
    with TestClient(create_app(settings), base_url=ORIGIN) as unassigned:
        login(unassigned, "fixture.student.b")
        assert_error(unassigned.get(image["contentUrl"]), 404, "RESOURCE_NOT_FOUND")


def test_shared_image_remains_readable_if_another_assigned_task_is_readable(
    client, database, settings, records
):
    login(client)
    media = uploaded_image(client)
    payload = question_payload("essay")
    payload["content"]["stem"] = [{"type": "image", "mediaId": media["mediaId"]}]
    question = create_question(client, payload)
    snapshot = question_snapshot(database, question["id"])
    seed_image_task(database, records, snapshot, student_status="submitted", task_status="closed")
    readable = seed_image_task(
        database, records, snapshot, student_status="draft", task_status="closed"
    )
    with TestClient(create_app(settings), base_url=ORIGIN) as student:
        login(student, "fixture.student")
        assert student.get(media["contentUrl"]).status_code == 200
    with database.connect() as connection:
        connection.execute(
            "UPDATE public.class_members SET left_at=clock_timestamp() WHERE user_id=%s AND left_at IS NULL",
            (records["student"],),
        )
        connection.execute(
            "INSERT INTO public.class_members(class_id,user_id,joined_at) VALUES(%s,%s,clock_timestamp())",
            (records["class_b"], records["student"]),
        )
    with TestClient(create_app(settings), base_url=ORIGIN) as transferred:
        login(transferred, "fixture.student")
        assert transferred.get(media["contentUrl"]).status_code == 200
    assert readable["recipient"]


def test_missing_file_is_503_only_after_authorization(client, settings):
    login(client)
    media = uploaded_image(client)
    for path in settings.media_root.rglob("*"):
        if path.is_file():
            path.unlink()
    assert_error(client.get(media["contentUrl"]), 503, "DEPENDENCY_UNAVAILABLE")
    with TestClient(create_app(settings), base_url=ORIGIN) as other:
        login(other, "fixture.teacher.b")
        assert_error(other.get(media["contentUrl"]), 404, "RESOURCE_NOT_FOUND")


def test_actual_image_format_controls_mime_and_storage_extension(client, database):
    login(client)
    result = uploaded_image(client, image_bytes(), mime="text/plain", name="pretend.svg")
    assert result["mimeType"] == "image/png"
    assert media_rows(database)[0]["storage_key"].endswith(".png")
    response = client.get(result["contentUrl"])
    assert response.headers["content-type"] == "image/png"
    assert response.content == image_bytes()


def test_file_limit_is_inclusive_at_five_mib(client):
    login(client)
    base = image_bytes()
    exact = base + b"\0" * (5 * 1024 * 1024 - len(base))
    uploaded = uploaded_image(client, exact)
    assert uploaded["sizeBytes"] == 5 * 1024 * 1024
    assert client.get(uploaded["contentUrl"]).content == exact


def test_partial_file_write_failure_removes_created_bytes(client, database, settings, monkeypatch):
    from app.modules.media import storage

    login(client)

    def failing_flush(*args):
        raise OSError("fixture file flush failure")

    with monkeypatch.context() as patch:
        patch.setattr(storage.os, "fsync", failing_flush)
        assert_error(upload_image(client), 503, "DEPENDENCY_UNAVAILABLE")
    assert media_rows(database) == []
    assert stored_files(settings.media_root) == {}


def test_spooled_form_close_failure_happens_before_any_persistent_write(
    client, database, settings, monkeypatch
):
    from unittest.mock import Mock

    from starlette.datastructures import FormData

    from app.modules.media import repository, storage

    login(client)
    original_close = FormData.close

    async def fail_after_close(form):
        await original_close(form)
        raise OSError("fixture request temporary-file close failure")

    insert = Mock(side_effect=AssertionError("metadata must not be inserted before form closes"))
    store = Mock(side_effect=AssertionError("original must not be stored before form closes"))
    with monkeypatch.context() as patch:
        patch.setattr(FormData, "close", fail_after_close)
        patch.setattr(repository, "insert_media", insert)
        patch.setattr(storage, "store_original", store)
        response = upload_image(client, image_bytes(size=(1024, 1024), uncompressed=True))
    assert_error(response, 503, "DEPENDENCY_UNAVAILABLE")
    insert.assert_not_called()
    store.assert_not_called()
    assert media_rows(database) == []
    assert stored_files(settings.media_root) == {}


def test_failed_cleanup_is_reported_as_orphan_without_false_upload_success(
    client, app, database, settings, monkeypatch
):
    from app.modules.media import repository, storage
    from app.modules.media.audit import audit_storage

    login(client)

    def fail_metadata(*args, **kwargs):
        raise RuntimeError("fixture metadata failure")

    def fail_cleanup(*args, **kwargs):
        raise PermissionError("fixture cleanup failure")

    with monkeypatch.context() as patch:
        patch.setattr(repository, "insert_media", fail_metadata)
        patch.setattr(storage, "remove_original", fail_cleanup)
        assert_error(upload_image(client), 500, "INTERNAL_ERROR")
    assert media_rows(database) == []
    remaining = stored_files(settings.media_root)
    assert len(remaining) == 1
    report = audit_storage(app.state.db, settings.media_root)
    assert set(report["orphanFiles"]) == set(remaining)


def test_preexisting_legal_paper_reference_allows_teacher_access_without_upload_ownership(
    client, database, settings, records
):
    login(client)
    media = uploaded_image(client)
    payload = question_payload("essay")
    payload["content"]["stem"].append({"type": "image", "mediaId": media["mediaId"]})
    question = create_question(client, payload)
    seed_image_task(
        database, records, question_snapshot(database, question["id"]), owner="teacher_b"
    )
    with TestClient(create_app(settings), base_url=ORIGIN) as other:
        login(other, "fixture.teacher.b")
        assert other.get(media["contentUrl"]).content == image_bytes()


def test_disabled_student_loses_image_access_even_when_task_is_assigned(
    client, database, settings, records
):
    login(client)
    media = uploaded_image(client)
    payload = question_payload("essay")
    payload["content"]["stem"].append({"type": "image", "mediaId": media["mediaId"]})
    question = create_question(client, payload)
    seed_image_task(database, records, question_snapshot(database, question["id"]))
    with TestClient(create_app(settings), base_url=ORIGIN) as student:
        login(student, "fixture.student")
        assert student.get(media["contentUrl"]).status_code == 200
        with database.connect() as connection:
            connection.execute(
                "UPDATE public.users SET status='disabled' WHERE id=%s", (records["student"],)
            )
        assert_error(student.get(media["contentUrl"]), 403, "ACCOUNT_DISABLED")
