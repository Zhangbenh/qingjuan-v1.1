"""Synthetic ZIP imports only; fixtures always use a disposable PostgreSQL and media root."""

from __future__ import annotations

import copy
import hashlib
import json
import stat
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from decimal import Decimal
from io import BytesIO
from threading import Event
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.errors import ApiError
from app.main import create_app
from app.modules.question_imports import package as package_module
from app.modules.question_imports import repository
from app.modules.question_imports.package import canonical_json, parse_package

from .question_support import create_question, image_bytes, question_payload, stored_files
from .roster_support import snapshot_rows
from .support import ORIGIN
from .test_foundation_api import API, assert_contract, bootstrap, headers, login


def bundle(*, kinds=("single", "multiple", "judge", "blank", "essay"), images=True, version=1):
    questions = []
    assets = {"assets/实验.png": image_bytes()} if images else {}
    for index, kind in enumerate(kinds):
        payload = question_payload(kind)
        if version != 2:
            payload["content"].pop("knowledgePointIds")
        if version == 1:
            payload["content"]["knowledgeTags"] = ["历史知识点"]
        if images:
            block = {"type": "image", "assetPath": "assets/实验.png", "alt": "原图说明"}
            payload["content"]["stem"].append(block)
            if kind in {"single", "multiple"}:
                payload["content"]["options"][0]["content"].append(copy.deepcopy(block))
        questions.append(
            {"importKey": f"q{index}", "sourceNumber": f"{index:03}", "request": payload}
        )
    return {"version": version, "packageId": str(uuid4()), "questions": questions}, assets


def zip_bytes(
    document, assets=None, *, raw_json=None, reverse=False, compression=zipfile.ZIP_DEFLATED
):
    output = BytesIO()
    with zipfile.ZipFile(output, "w", compression=compression) as archive:
        entries = [
            (
                "questions.json",
                raw_json
                if raw_json is not None
                else json.dumps(document, ensure_ascii=False).encode(),
            )
        ]
        entries.extend((assets or {}).items())
        for name, data in reversed(entries) if reverse else entries:
            archive.writestr(name, data)
    return output.getvalue()


def upload(client, data, *, fields=None, name="题包.zip"):
    response = client.post(
        API + "/teacher/questions/import",
        headers=headers(bootstrap(client)["csrfToken"]),
        files={"file": (name, data, "application/zip")},
        data=fields,
    )
    assert_contract(
        response, "QuestionImportResult" if response.status_code == 200 else "ErrorResponse"
    )
    return response


def counts(database):
    return snapshot_rows(
        database,
        "SELECT (SELECT count(*) FROM public.questions) AS questions,(SELECT count(*) FROM public.media_files) AS media,(SELECT count(*) FROM public.question_imports) AS imports",
    )[0]


@pytest.mark.parametrize("has_receipt", [False, True])
def test_v2_is_rejected_on_both_endpoints_even_with_a_successful_receipt(
    client, database, records, settings, has_receipt
):
    from .test_question_import_jobs import upload as upload_v3
    from .test_question_import_jobs import v3

    login(client)
    document, assets = bundle(kinds=("judge",), images=False, version=2)
    if has_receipt:
        # Reproduce an image-free V2 receipt's old hash for this exact fixture.
        # The source fixture's point UUIDs are already canonical and sorted.
        question = create_question(client)
        canonical = canonical_json(json.loads(json.dumps(document), parse_float=Decimal))
        content_hash = hashlib.sha256(
            b"qingjuan-question-import-v2\x00" + len(canonical).to_bytes(8, "big") + canonical
        ).hexdigest()
        with database.connect() as conn:
            repository.insert_receipt(
                conn,
                uuid4(),
                records["teacher_a"],
                document["packageId"],
                content_hash,
                {
                    "questionCount": 1,
                    "mediaCount": 0,
                    "items": [
                        {"importKey": "q0", "questionId": question["id"], "sourceNumber": "000"}
                    ],
                },
            )
    before_counts = counts(database)
    before_receipts = snapshot_rows(database, "SELECT * FROM public.question_imports ORDER BY id")
    for result in (
        upload(client, zip_bytes(document, assets)),
        upload_v3(client, document, assets),
    ):
        assert result.status_code == 422, result.text
        error = result.json()["error"]
        assert error["code"] == "INVALID_IMPORT_PACKAGE"
        assert error["fieldErrors"] == [
            {
                "field": "version",
                "code": "INVALID_IMPORT_PACKAGE",
                "message": "版本2导入已停用，请使用版本3导入包",
            }
        ]
    if has_receipt:
        fresh, assets = v3(kinds=("judge",), images=False)
        fresh["packageId"] = document["packageId"]
        conflict = upload_v3(client, fresh, assets)
        assert conflict.status_code == 409
        assert conflict.json()["error"]["code"] == "IMPORT_PACKAGE_CONFLICT"
    assert counts(database) == before_counts
    assert (
        snapshot_rows(database, "SELECT * FROM public.question_imports ORDER BY id")
        == before_receipts
    )
    assert not snapshot_rows(database, "SELECT id FROM public.question_import_jobs")
    assert not stored_files(settings.media_root)


def test_student_and_anonymous_cannot_upload(client, app):
    document, assets = bundle()
    response = upload(client, zip_bytes(document, assets))
    assert response.status_code == 401
    login(client, "fixture.student")
    response = upload(client, zip_bytes(document, assets))
    assert response.status_code == 403


def test_canonical_digest_ignores_zip_metadata_keys_and_score_spelling():
    document, assets = bundle(kinds=("judge",))
    raw = json.dumps(document, ensure_ascii=False).encode()
    alternate = raw.replace(b'"defaultScore": 3.5', b'"defaultScore": 3.500')
    with (
        parse_package(BytesIO(zip_bytes(document, assets))) as first,
        parse_package(BytesIO(zip_bytes(None, assets, raw_json=alternate, reverse=True))) as second,
    ):
        assert first.content_hash == second.content_hash
    assert canonical_json({"b": 2, "a": [True, "2"]}) == canonical_json({"a": [True, "2"], "b": 2})


@pytest.mark.parametrize(
    "raw",
    [
        b'{"version":1,"version":1}',
        b'{"value":NaN}',
        b'{"value":Infinity}',
        b'{"value":1e9999999999999999999}',
        b'{"bad":',
    ],
)
def test_duplicate_nonfinite_and_malformed_json_rejected(raw):
    with pytest.raises(ApiError) as failure:
        parse_package(BytesIO(zip_bytes(None, raw_json=raw)))
    assert failure.value.code == "INVALID_IMPORT_PACKAGE"


@pytest.mark.parametrize(
    "name",
    [
        "../escape.png",
        "/assets/a.png",
        "assets/../a.png",
        "assets\\a.png",
        "assets/folder/a.png",
        "assets/package.zip",
        "other.json",
    ],
)
def test_unsafe_or_non_image_zip_entries_are_rejected(name):
    document, _ = bundle(images=False)
    with pytest.raises(ApiError):
        parse_package(BytesIO(zip_bytes(document, {name: b"bad"})))


def test_symlink_duplicate_alias_and_actual_expansion_bounds(monkeypatch):
    document, _ = bundle(images=False)
    output = BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr("questions.json", json.dumps(document))
        link = zipfile.ZipInfo("assets/a.png")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive.writestr(link, "/tmp/elsewhere")
    with pytest.raises(ApiError):
        parse_package(BytesIO(output.getvalue()))
    with pytest.raises(ApiError):
        parse_package(
            BytesIO(
                zip_bytes(document, {"assets/a.png": image_bytes(), "assets/A.PNG": image_bytes()})
            )
        )
    monkeypatch.setattr(package_module, "MAX_EXPANDED_BYTES", 50)
    with pytest.raises(ApiError):
        parse_package(BytesIO(zip_bytes(document)))


def test_count_json_and_file_byte_limits_are_enforced(monkeypatch):
    document, assets = bundle(kinds=("judge",))
    document["questions"] *= 101
    with pytest.raises(ApiError):
        parse_package(BytesIO(zip_bytes(document, assets)))
    document, assets = bundle(kinds=("judge",))
    monkeypatch.setattr(package_module, "MAX_JSON_BYTES", 10)
    with pytest.raises(ApiError):
        parse_package(BytesIO(zip_bytes(document, assets)))
    monkeypatch.setattr(package_module, "MAX_ZIP_BYTES", 10)
    with pytest.raises(ApiError) as failure:
        parse_package(BytesIO(zip_bytes(document, assets)))
    assert failure.value.code == "PAYLOAD_TOO_LARGE"


def test_per_question_four_unique_images_and_one_hundred_questions(client, database):
    from .test_question_import_jobs import upload as upload_v3

    login(client)
    document, assets = bundle(kinds=("essay",), images=False, version=3)
    assets = {f"assets/a{index}.png": image_bytes() for index in range(5)}
    document["questions"][0]["request"]["content"]["stem"].extend(
        {"type": "image", "assetPath": path} for path in assets
    )
    rejected = upload_v3(client, document, assets)
    assert rejected.status_code == 422
    assert counts(database) == {"questions": 0, "media": 0, "imports": 0}
    document["questions"][0]["request"]["content"]["stem"].pop()
    assets.pop("assets/a4.png")
    accepted = upload_v3(client, document, assets)
    assert accepted.status_code == 202, accepted.text
    document, assets = bundle(kinds=("judge",) * 100, images=False, version=3)
    response = upload_v3(client, document, assets)
    assert response.status_code == 202 and response.json()["job"]["questionCount"] == 100


def test_archive_encryption_duplicate_names_and_media_count_rejected():
    document, _ = bundle(images=False)
    duplicate = BytesIO()
    with zipfile.ZipFile(duplicate, "w") as archive:
        archive.writestr("questions.json", json.dumps(document))
        archive.writestr("assets/a.png", image_bytes())
        with pytest.warns(UserWarning, match="Duplicate name"):
            archive.writestr("assets/a.png", image_bytes())
    with pytest.raises(ApiError):
        parse_package(BytesIO(duplicate.getvalue()))
    data = bytearray(zip_bytes(document))
    # Mark both local and central records encrypted; no password/decryption is attempted.
    local, central = data.index(b"PK\x03\x04"), data.index(b"PK\x01\x02")
    data[local + 6] |= 1
    data[central + 8] |= 1
    with pytest.raises(ApiError):
        parse_package(BytesIO(data))
    assets = {f"assets/a{index}.png": image_bytes() for index in range(401)}
    with pytest.raises(ApiError):
        parse_package(BytesIO(zip_bytes(document, assets)))


def test_busy_admission_returns_retry_after_and_is_released_after_failure(client, app, monkeypatch):
    login(client)
    document, assets = bundle()
    data = zip_bytes(document, assets)
    csrf = bootstrap(client)["csrfToken"]
    entered, release = Event(), Event()

    def pending(*_):
        entered.set()
        assert release.wait(5)
        raise ApiError("DEPENDENCY_UNAVAILABLE")

    original = app.state.question_imports.import_file
    monkeypatch.setattr(app.state.question_imports, "import_file", pending)
    with ThreadPoolExecutor(max_workers=2) as pool:
        active = pool.submit(
            client.post,
            API + "/teacher/questions/import",
            headers=headers(csrf),
            files={"file": ("a.zip", data, "application/zip")},
        )
        try:
            assert entered.wait(5)
            busy = client.post(
                API + "/teacher/questions/import",
                headers=headers(csrf),
                files={"file": ("b.zip", data, "application/zip")},
            )
            assert busy.status_code == 429 and busy.headers["retry-after"] == "1"
        finally:
            release.set()
        assert active.result(timeout=5).status_code == 503
    monkeypatch.setattr(app.state.question_imports, "import_file", original)
    rejected = upload(client, data)
    assert rejected.status_code == 422
    assert rejected.json()["error"]["code"] == "IMPORT_VERSION_CONVERSION_REQUIRED"


def test_multipart_extra_duplicate_fields_csrf_and_source_are_rejected(client, database):
    login(client)
    document, assets = bundle()
    data = zip_bytes(document, assets)
    token = bootstrap(client)["csrfToken"]
    extra = upload(client, data, fields={"teacherId": str(uuid4())})
    assert extra.status_code == 422
    duplicated = client.post(
        API + "/teacher/questions/import",
        headers=headers(token),
        files=[("file", ("a.zip", data)), ("file", ("b.zip", data))],
    )
    assert duplicated.status_code == 422
    for request_headers in (
        headers("wrong"),
        {**headers(token), "Origin": "https://invalid.example"},
    ):
        response = client.post(
            API + "/teacher/questions/import",
            headers=request_headers,
            files={"file": ("a.zip", data)},
        )
        assert response.status_code == 403
    assert counts(database) == {"questions": 0, "media": 0, "imports": 0}


def test_http_actual_stream_and_file_limits_release_admission(settings):
    for constrained in (
        replace(settings, import_max_body_bytes=200),
        replace(settings, import_max_file_bytes=10),
    ):
        app = create_app(constrained)
        with TestClient(app, base_url=ORIGIN, raise_server_exceptions=False) as client:
            login(client)
            token = bootstrap(client)["csrfToken"]
            body = (
                b'--test-boundary\r\nContent-Disposition: form-data; name="file"; filename="a.zip"\r\nContent-Type: application/zip\r\n\r\n'
                + b"z" * 300
                + b"\r\n--test-boundary--\r\n"
            )
            for _ in range(2):
                response = client.post(
                    API + "/teacher/questions/import",
                    headers={
                        **headers(token),
                        "Content-Type": "multipart/form-data; boundary=test-boundary",
                        "Content-Length": "1",
                    },
                    content=(body[index : index + 30] for index in range(0, len(body), 30)),
                )
                assert response.status_code == 413, response.text


@pytest.mark.parametrize(
    "change",
    ["version", "uuid", "duplicate_key", "numeric_source", "unknown_top", "zero_questions"],
)
def test_manifest_version_identity_and_shape_are_strict(change):
    document, assets = bundle(images=False)
    if change == "version":
        document["version"] = 3
    elif change == "uuid":
        document["packageId"] = "not-a-uuid"
    elif change == "duplicate_key":
        document["questions"][1]["importKey"] = document["questions"][0]["importKey"]
    elif change == "numeric_source":
        document["questions"][0]["sourceNumber"] = 1
    elif change == "unknown_top":
        document["unexpected"] = "not allowed"
    else:
        document["questions"] = []
    with pytest.raises(ApiError):
        parse_package(BytesIO(zip_bytes(document, assets)))


def test_field_errors_are_bounded_and_bad_batch_can_be_fixed_with_same_id(client, database):
    from .test_question_import_jobs import upload as upload_v3

    login(client)
    document, assets = bundle(kinds=("single",) * 100, images=False, version=3)
    for item in document["questions"]:
        item["request"]["content"]["referenceAnswer"] = "missing-option"
        item["request"]["defaultScore"] = -1
    failed = upload_v3(client, document, assets)
    assert failed.status_code == 422 and len(failed.json()["error"]["fieldErrors"]) == 100
    assert counts(database)["questions"] == 0
    for item in document["questions"]:
        item["request"]["content"]["referenceAnswer"] = "A"
        item["request"]["defaultScore"] = 5
    fixed = upload_v3(client, document, assets)
    assert fixed.status_code == 202, fixed.text
    assert counts(database)["questions"] == 100


def test_content_hash_distinguishes_text_order_path_and_bytes():
    document, assets = bundle(kinds=("judge", "essay"))
    with parse_package(BytesIO(zip_bytes(document, assets))) as original:
        old_hash = original.content_hash
    changed = copy.deepcopy(document)
    changed["questions"].reverse()
    with parse_package(BytesIO(zip_bytes(changed, assets))) as parsed:
        assert parsed.content_hash != old_hash
    changed = copy.deepcopy(document)
    changed["questions"][0]["request"]["content"]["stem"][0]["text"] += " "
    with parse_package(BytesIO(zip_bytes(changed, assets))) as parsed:
        assert parsed.content_hash != old_hash
    with parse_package(
        BytesIO(zip_bytes(document, {"assets/实验.png": image_bytes(color=(12, 34, 56))}))
    ) as parsed:
        assert parsed.content_hash != old_hash
