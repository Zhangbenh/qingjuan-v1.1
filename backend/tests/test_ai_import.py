from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

from app import cli
from app.errors import ApiError
from app.modules.ai_import.keys import create_key, hash_key
from app.modules.ai_import.limiter import KEY_LIMIT, AiImportLimiter

from .knowledge_support import MATH_POINT, kid
from .question_support import image_bytes, question_payload
from .support import ORIGIN
from .test_foundation_api import API, assert_error, login

BOOK = kid("sciencebook")


def issue_key(database, records, name="验证密钥"):
    with database.connect() as connection:
        row, raw = create_key(connection, name, records["teacher_a"], records["teacher_a"])
        connection.commit()
    return str(row["id"]), raw


def auth_header(raw):
    return {"Authorization": "Bearer " + raw}


def submit_body(import_key, *, batch="batch-01", stem=None, **changes):
    payload = question_payload()
    if stem:
        payload["content"]["stem"] = [{"type": "text", "text": stem}]
    body = {
        "clientBatchId": batch,
        "bookId": str(BOOK),
        "importKey": import_key,
        "defaultScore": payload["defaultScore"],
        "content": payload["content"],
    }
    body.update(changes)
    return body


def post_question(client, raw, body):
    return client.post(API + "/ai-import/questions", headers=auth_header(raw), json=body)


def test_ai_import_auth_permissions_and_cookie_rejection(client, database, records):
    _key_id, raw = issue_key(database, records)
    missing = client.get(API + "/ai-import/me")
    assert_error(missing, 401, "KEY_REQUIRED")
    bad = client.get(API + "/ai-import/me", headers=auth_header("not-a-real-key"))
    assert_error(bad, 401, "KEY_INVALID")
    ok = client.get(API + "/ai-import/me", headers=auth_header(raw))
    assert ok.status_code == 200, ok.text
    assert ok.json()["permissions"]["students"] is False
    login(client)
    mixed = client.get(API + "/ai-import/me", headers=auth_header(raw))
    assert_error(mixed, 403, "COOKIE_NOT_ALLOWED")
    client.cookies.clear()
    books = client.get(API + "/ai-import/books", headers=auth_header(raw))
    assert books.status_code == 200
    assert any(item["id"] == str(BOOK) for item in books.json()["items"])
    points = client.get(API + f"/ai-import/books/{BOOK}/knowledge-points", headers=auth_header(raw))
    assert points.status_code == 200
    assert points.json()["items"]
    denied = client.get(API + "/teacher/questions", headers=auth_header(raw))
    assert denied.status_code in {401, 403}


def test_implicit_batch_idempotency_and_duplicate_skip(client, database, records):
    _key_id, raw = issue_key(database, records)
    first = post_question(client, raw, submit_body("q001", stem="第一道独特题干甲"))
    assert first.status_code == 201, first.text
    assert first.json()["result"] == "created"
    replay = post_question(client, raw, submit_body("q001", stem="第一道独特题干甲"))
    assert replay.status_code == 200, replay.text
    assert replay.json()["replayed"] is True
    conflict = post_question(client, raw, submit_body("q001", stem="同一编号不同内容"))
    assert_error(conflict, 409, "IMPORT_KEY_CONFLICT")
    duplicate = post_question(client, raw, submit_body("q002", stem="第一道独特题干甲"))
    assert duplicate.status_code == 200, duplicate.text
    assert duplicate.json()["result"] == "duplicate"
    assert duplicate.json()["questionId"] is None
    similar = post_question(
        client, raw, submit_body("q003", stem="第一道独特题干甲，请继续观察实验并记录。")
    )
    assert similar.status_code == 201, similar.text
    listed = client.get(API + "/ai-import/batches/batch-01", headers=auth_header(raw))
    assert listed.status_code == 200
    assert listed.json()["itemCount"] == 3
    drafts = client.get(
        API + "/teacher/questions",
        headers={"Origin": ORIGIN},
    )
    login(client)
    drafts = client.get(API + "/teacher/questions?status=draft")
    assert drafts.status_code == 200
    assert drafts.json()["total"] >= 2


def test_concurrent_first_questions_create_one_batch(client, database, records):
    _key_id, raw = issue_key(database, records)

    def send(index):
        return post_question(
            client,
            raw,
            submit_body(f"q{index:03d}", batch="concurrent-batch", stem=f"并发题干{index}号内容"),
        )

    with ThreadPoolExecutor(max_workers=3) as pool:
        responses = list(pool.map(send, range(1, 4)))
    assert all(item.status_code == 201 for item in responses), [item.text for item in responses]
    listed = client.get(API + "/ai-import/batches/concurrent-batch", headers=auth_header(raw))
    assert listed.json()["itemCount"] == 3
    with database.connect() as connection:
        count = connection.execute(
            "SELECT count(*) AS n FROM public.ai_import_batches WHERE client_batch_id='concurrent-batch'"
        ).fetchone()["n"]
    assert count == 1


def test_seal_token_invalidation_confirm_and_withdraw(client, database, records):
    _key_id, raw = issue_key(database, records)
    assert (
        post_question(
            client, raw, submit_body("q001", batch="seal-batch", stem="封批题一")
        ).status_code
        == 201
    )
    assert (
        post_question(
            client, raw, submit_body("q002", batch="seal-batch", stem="封批题二")
        ).status_code
        == 201
    )
    mismatch = client.post(
        API + "/ai-import/batches/seal-batch/seal",
        headers=auth_header(raw),
        json={"expectedImportKeys": ["q001"]},
    )
    assert_error(mismatch, 409, "BATCH_ITEMS_MISMATCH")
    sealed = client.post(
        API + "/ai-import/batches/seal-batch/seal",
        headers=auth_header(raw),
        json={"expectedImportKeys": ["q001", "q002"]},
    )
    assert sealed.status_code == 200, sealed.text
    token = sealed.json()["reviewToken"]
    blocked = post_question(client, raw, submit_body("q003", batch="seal-batch", stem="封批后新题"))
    assert_error(blocked, 409, "BATCH_SEALED")
    current = client.get(
        API + "/ai-import/batches/seal-batch/questions/q001", headers=auth_header(raw)
    ).json()
    edited = deepcopy(current["content"])
    edited["stem"] = [{"type": "text", "text": "封批后修改题一"}]
    updated = client.put(
        API + "/ai-import/batches/seal-batch/questions/q001",
        headers=auth_header(raw),
        json={
            "expectedUpdatedAt": current["updatedAt"],
            "defaultScore": current["defaultScore"],
            "content": edited,
        },
    )
    assert updated.status_code == 200, updated.text
    listed = client.get(API + "/ai-import/batches/seal-batch", headers=auth_header(raw))
    assert listed.json()["status"] == "needs_reseal"
    stale = client.post(
        API + "/ai-import/batches/seal-batch/confirm",
        headers=auth_header(raw),
        json={"reviewToken": token},
    )
    body = assert_error(stale, 409, "REVIEW_CHANGED")
    assert "本批待重新封批" in body["error"]["message"]
    assert "seal_batch" in body["error"]["message"]
    resealed = client.post(
        API + "/ai-import/batches/seal-batch/seal",
        headers=auth_header(raw),
        json={"expectedImportKeys": ["q001", "q002"]},
    )
    token = resealed.json()["reviewToken"]
    with database.connect() as connection:
        before = connection.execute(
            "SELECT count(*) AS n FROM public.questions WHERE status='active'"
        ).fetchone()["n"]
    confirmed = client.post(
        API + "/ai-import/batches/seal-batch/confirm",
        headers=auth_header(raw),
        json={"reviewToken": token},
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["confirmedCount"] == 2
    replay = client.post(
        API + "/ai-import/batches/seal-batch/confirm",
        headers=auth_header(raw),
        json={"reviewToken": token},
    )
    assert replay.status_code == 200
    assert replay.json()["replayed"] is True
    with database.connect() as connection:
        after = connection.execute(
            "SELECT count(*) AS n FROM public.questions WHERE status='active'"
        ).fetchone()["n"]
    assert after == before + 2

    assert (
        post_question(
            client, raw, submit_body("q001", batch="withdraw-batch", stem="撤回题")
        ).status_code
        == 201
    )
    withdrawn = client.post(
        API + "/ai-import/batches/withdraw-batch/withdraw",
        headers=auth_header(raw),
        json={},
    )
    assert withdrawn.status_code == 200, withdrawn.text
    again = post_question(client, raw, submit_body("q001", batch="withdraw-batch", stem="撤回题"))
    assert again.status_code == 200
    assert again.json()["result"] == "created" or again.json().get("status") == "withdrawn"


def test_image_reference_rules_and_limits(client, database, records):
    _key_id, raw = issue_key(database, records)
    uploaded = client.post(
        API + "/ai-import/media",
        headers=auth_header(raw),
        files={"file": ("验证配图.png", image_bytes(), "image/png")},
    )
    assert uploaded.status_code == 201, uploaded.text
    media_id = uploaded.json()["mediaId"]
    body = submit_body("q001", batch="image-batch", stem="看图题")
    body["content"]["stem"] = [
        {"type": "text", "text": "观察下图"},
        {"type": "image", "mediaId": media_id, "alt": "示意图"},
        {"type": "image", "mediaId": media_id, "alt": "同一张图"},
    ]
    created = post_question(client, raw, body)
    assert created.status_code == 201, created.text
    too_many = submit_body("q002", batch="image-batch", stem="五张图")
    ids = []
    for index in range(5):
        item = client.post(
            API + "/ai-import/media",
            headers=auth_header(raw),
            files={"file": (f"{index}.png", image_bytes(color=(index * 20, 40, 80)), "image/png")},
        )
        ids.append(item.json()["mediaId"])
    too_many["content"]["stem"] = [
        {"type": "image", "mediaId": media, "alt": "图"} for media in ids
    ]
    rejected = post_question(client, raw, too_many)
    assert rejected.status_code in {422, 400}
    readable = client.get(API + f"/ai-import/media/{media_id}", headers=auth_header(raw))
    assert readable.status_code == 200
    _other_id, other_raw = issue_key(database, records, name="另一把密钥")
    hidden = client.get(API + "/ai-import/batches/image-batch", headers=auth_header(other_raw))
    assert_error(hidden, 404, "RESOURCE_NOT_FOUND")

    other_book = submit_body("q003", batch="image-batch", stem="跨册知识点")
    other_book["content"]["knowledgePointIds"] = [str(MATH_POINT)]
    rejected_scope = post_question(client, raw, other_book)
    assert rejected_scope.status_code in {422, 409}


def test_revoked_key_is_rejected(client, database, records):
    key_id, raw = issue_key(database, records)
    with database.connect() as connection:
        connection.execute(
            """UPDATE public.ai_import_keys
               SET revoked_at=clock_timestamp(), revoked_by=%s WHERE id=%s""",
            (records["teacher_a"], key_id),
        )
        connection.commit()
    revoked = client.get(API + "/ai-import/me", headers=auth_header(raw))
    assert_error(revoked, 401, "KEY_INVALID")


def test_rate_limit_returns_retry_after(client, database, records):
    _key_id, raw = issue_key(database, records)
    for _ in range(KEY_LIMIT):
        ok = client.get(API + "/ai-import/me", headers=auth_header(raw))
        assert ok.status_code == 200, ok.text
    limited = client.get(API + "/ai-import/me", headers=auth_header(raw))
    assert_error(limited, 429, "RATE_LIMITED")
    assert limited.headers.get("retry-after")


def test_limiter_concurrency_and_media_caps():
    limiter = AiImportLimiter()
    key = hash_key("concurrency-key")
    limiter.admit(key)
    limiter.admit(key)
    limiter.admit(key)
    try:
        limiter.admit(key)
        raise AssertionError("fourth concurrent request should be rejected")
    except ApiError as error:
        assert error.code == "CONCURRENCY_LIMITED"
        assert error.retry_after == 1
    limiter.release(key)
    limiter.admit(key)
    limiter.release(key)
    limiter.release(key)
    limiter.release(key)
    limiter.admit(key, media=True)
    try:
        limiter.admit(hash_key("other-media"), media=True)
        raise AssertionError("second concurrent media upload should be rejected")
    except ApiError as error:
        assert error.code == "CONCURRENCY_LIMITED"
    limiter.release(key, media=True)


def test_cli_creates_and_revokes_key_without_storing_plaintext(
    database, records, monkeypatch, capsys
):
    database.require_disposable()
    monkeypatch.setenv("QINGJUAN_DATABASE_URL", database.app_dsn)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "qingjuan",
            "create-ai-import-key",
            "--name",
            "命令行密钥",
            "--admin-login",
            "fixture.teacher.a",
        ],
    )
    assert cli.main() == 0
    created = capsys.readouterr()
    lines = [line for line in created.out.splitlines() if line]
    raw = lines[-1]
    assert "命令行密钥" not in raw
    assert len(raw) >= 32
    with database.connect() as connection:
        row = connection.execute(
            "SELECT id, key_hash FROM public.ai_import_keys WHERE name='命令行密钥'"
        ).fetchone()
        assert row["key_hash"] == hash_key(raw)
        stored = connection.execute(
            "SELECT detail FROM public.admin_audit_log WHERE action='ai_import.key_create'"
        ).fetchone()
        assert raw not in str(stored["detail"])
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "qingjuan",
            "revoke-ai-import-key",
            "--key-id",
            str(row["id"]),
            "--admin-login",
            "fixture.teacher.a",
        ],
    )
    assert cli.main() == 0
    revoked = capsys.readouterr()
    assert raw not in revoked.out + revoked.err
    with database.connect() as connection:
        current = connection.execute(
            "SELECT revoked_at FROM public.ai_import_keys WHERE id=%s", (row["id"],)
        ).fetchone()
        assert current["revoked_at"] is not None


def test_confirm_is_all_or_nothing(client, database, records):
    _key_id, raw = issue_key(database, records)
    assert (
        post_question(
            client, raw, submit_body("q001", batch="atomic-batch", stem="原子题一")
        ).status_code
        == 201
    )
    assert (
        post_question(
            client, raw, submit_body("q002", batch="atomic-batch", stem="原子题二")
        ).status_code
        == 201
    )
    sealed = client.post(
        API + "/ai-import/batches/atomic-batch/seal",
        headers=auth_header(raw),
        json={"expectedImportKeys": ["q001", "q002"]},
    )
    token = sealed.json()["reviewToken"]
    with database.connect() as connection:
        point = connection.execute(
            "SELECT id FROM public.knowledge_nodes WHERE node_type='point' AND name='观察'"
        ).fetchone()["id"]
        connection.execute(
            "UPDATE public.knowledge_nodes SET status='inactive' WHERE id=%s", (point,)
        )
        connection.commit()
        before = connection.execute(
            "SELECT count(*) AS n FROM public.questions WHERE status='active'"
        ).fetchone()["n"]
        drafts = connection.execute(
            "SELECT count(*) AS n FROM public.questions WHERE status='draft'"
        ).fetchone()["n"]
    failed = client.post(
        API + "/ai-import/batches/atomic-batch/confirm",
        headers=auth_header(raw),
        json={"reviewToken": token},
    )
    assert failed.status_code in {409, 422}
    with database.connect() as connection:
        after = connection.execute(
            "SELECT count(*) AS n FROM public.questions WHERE status='active'"
        ).fetchone()["n"]
        still_drafts = connection.execute(
            "SELECT count(*) AS n FROM public.questions WHERE status='draft'"
        ).fetchone()["n"]
        status = connection.execute(
            "SELECT status FROM public.ai_import_batches WHERE client_batch_id='atomic-batch'"
        ).fetchone()["status"]
    assert after == before
    assert still_drafts == drafts
    assert status == "sealed"
