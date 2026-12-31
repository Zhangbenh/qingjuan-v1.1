"""Sealed AI import batches show needs_reseal after checklist-changing edits."""

from __future__ import annotations

from copy import deepcopy

from app.modules.questions.content import writable

from .question_support import question_payload
from .roster_support import request_write
from .test_ai_import import auth_header, issue_key, post_question, submit_body
from .test_foundation_api import API, assert_error, bootstrap, headers, login

RESEAL_MESSAGE = (
    "本批待重新封批，原清单已失效。请先调用 seal_batch 重新封批，"
    "把新清单展示给用户，得到用户明确同意后再确认。"
)


def _seal(client, raw, batch, keys):
    sealed = client.post(
        API + f"/ai-import/batches/{batch}/seal",
        headers=auth_header(raw),
        json={"expectedImportKeys": keys},
    )
    assert sealed.status_code == 200, sealed.text
    return sealed.json()


def _api_status(client, raw, batch):
    listed = client.get(API + f"/ai-import/batches/{batch}", headers=auth_header(raw))
    assert listed.status_code == 200, listed.text
    page = client.get(API + "/ai-import/batches", headers=auth_header(raw))
    assert page.status_code == 200, page.text
    summary = next(item for item in page.json()["items"] if item["clientBatchId"] == batch)
    assert summary["status"] == listed.json()["status"]
    return listed.json()["status"]


def _web_batch(client, batch):
    login(client)
    page = client.get(API + "/admin/ai-import/batches").json()
    row = next(item for item in page["items"] if item["clientBatchId"] == batch)
    detail = client.get(API + "/admin/ai-import/batches/" + row["id"]).json()
    assert detail["status"] == row["status"]
    client.cookies.clear()
    return row, detail


def _assert_needs_reseal(client, raw, batch):
    assert _api_status(client, raw, batch) == "needs_reseal"
    row, _detail = _web_batch(client, batch)
    assert row["status"] == "needs_reseal"


def _db_row(database, batch):
    with database.connect() as connection:
        return connection.execute(
            "SELECT status, review_invalidated FROM public.ai_import_batches WHERE client_batch_id=%s",
            (batch,),
        ).fetchone()


def _active_count(database):
    with database.connect() as connection:
        return connection.execute(
            "SELECT count(*) AS n FROM public.questions WHERE status='active'"
        ).fetchone()["n"]


def _submit_pair(client, raw, batch, first, second):
    assert (
        post_question(client, raw, submit_body("q001", batch=batch, stem=first)).status_code == 201
    )
    assert (
        post_question(client, raw, submit_body("q002", batch=batch, stem=second)).status_code == 201
    )


def test_ai_update_and_withdraw_show_needs_reseal(client, database, records):
    _key_id, raw = issue_key(database, records)
    _submit_pair(client, raw, "reseal-ai", "待重新封批改题甲", "待重新封批改题乙")
    sealed = _seal(client, raw, "reseal-ai", ["q001", "q002"])
    token = sealed["reviewToken"]
    current = client.get(
        API + "/ai-import/batches/reseal-ai/questions/q001", headers=auth_header(raw)
    ).json()
    edited = deepcopy(current["content"])
    edited["stem"] = [{"type": "text", "text": "待重新封批改题甲已改"}]
    updated = client.put(
        API + "/ai-import/batches/reseal-ai/questions/q001",
        headers=auth_header(raw),
        json={
            "expectedUpdatedAt": current["updatedAt"],
            "defaultScore": current["defaultScore"],
            "content": edited,
        },
    )
    assert updated.status_code == 200, updated.text
    _assert_needs_reseal(client, raw, "reseal-ai")
    stored = _db_row(database, "reseal-ai")
    assert stored["status"] == "sealed"
    assert stored["review_invalidated"] is True
    before = _active_count(database)
    refused = client.post(
        API + "/ai-import/batches/reseal-ai/confirm",
        headers=auth_header(raw),
        json={"reviewToken": token},
    )
    body = assert_error(refused, 409, "REVIEW_CHANGED")
    assert body["error"]["message"] == RESEAL_MESSAGE
    assert _active_count(database) == before
    blocked = post_question(
        client, raw, submit_body("q003", batch="reseal-ai", stem="待重新封批后不能加题")
    )
    assert_error(blocked, 409, "BATCH_SEALED")
    failed = client.post(
        API + "/ai-import/batches/reseal-ai/seal",
        headers=auth_header(raw),
        json={"expectedImportKeys": ["q001"]},
    )
    assert_error(failed, 409, "BATCH_ITEMS_MISMATCH")
    assert _api_status(client, raw, "reseal-ai") == "needs_reseal"
    resealed = _seal(client, raw, "reseal-ai", ["q001", "q002"])
    assert resealed["status"] == "sealed"
    assert _api_status(client, raw, "reseal-ai") == "sealed"
    old = client.post(
        API + "/ai-import/batches/reseal-ai/confirm",
        headers=auth_header(raw),
        json={"reviewToken": token},
    )
    assert_error(old, 409, "REVIEW_CHANGED")
    confirmed = client.post(
        API + "/ai-import/batches/reseal-ai/confirm",
        headers=auth_header(raw),
        json={"reviewToken": resealed["reviewToken"]},
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["confirmedCount"] == 2

    _submit_pair(client, raw, "reseal-withdraw-q", "待重新封批撤回甲", "待重新封批撤回乙")
    _seal(client, raw, "reseal-withdraw-q", ["q001", "q002"])
    withdrawn = client.delete(
        API + "/ai-import/batches/reseal-withdraw-q/questions/q002",
        headers=auth_header(raw),
    )
    assert withdrawn.status_code == 200, withdrawn.text
    _assert_needs_reseal(client, raw, "reseal-withdraw-q")
    again = client.delete(
        API + "/ai-import/batches/reseal-withdraw-q/questions/q002",
        headers=auth_header(raw),
    )
    assert again.status_code == 200, again.text
    assert _api_status(client, raw, "reseal-withdraw-q") == "needs_reseal"


def test_web_edit_confirm_delete_and_active_change_show_needs_reseal(client, database, records):
    _key_id, raw = issue_key(database, records)
    _submit_pair(client, raw, "reseal-web-edit", "网页编辑封批甲", "网页编辑封批乙")
    _seal(client, raw, "reseal-web-edit", ["q001", "q002"])
    _row, detail = _web_batch(client, "reseal-web-edit")
    question_id = next(
        item["questionId"] for item in detail["items"] if item["importKey"] == "q001"
    )
    login(client)
    current = client.get(API + f"/teacher/questions/{question_id}").json()
    unchanged = request_write(
        client,
        "PUT",
        f"/teacher/questions/{question_id}",
        {
            "content": writable(current["content"]),
            "defaultScore": current["defaultScore"],
            "expectedUpdatedAt": current["updatedAt"],
        },
    )
    assert unchanged.status_code == 200, unchanged.text
    client.cookies.clear()
    assert _api_status(client, raw, "reseal-web-edit") == "sealed"
    login(client)
    edited = writable(deepcopy(current["content"]))
    edited["stem"] = [{"type": "text", "text": "网页编辑封批甲已改"}]
    saved = request_write(
        client,
        "PUT",
        f"/teacher/questions/{question_id}",
        {
            "content": edited,
            "defaultScore": current["defaultScore"],
            "expectedUpdatedAt": current["updatedAt"],
        },
    )
    assert saved.status_code == 200, saved.text
    client.cookies.clear()
    _assert_needs_reseal(client, raw, "reseal-web-edit")

    _submit_pair(client, raw, "reseal-web-confirm", "网页单独确认甲", "网页单独确认乙")
    sealed = _seal(client, raw, "reseal-web-confirm", ["q001", "q002"])
    _row, detail = _web_batch(client, "reseal-web-confirm")
    first_id = next(item["questionId"] for item in detail["items"] if item["importKey"] == "q001")
    login(client)
    current = client.get(API + f"/teacher/questions/{first_id}").json()
    activated = request_write(
        client,
        "PATCH",
        f"/teacher/questions/{first_id}/status",
        {"status": "active", "expectedUpdatedAt": current["updatedAt"]},
    )
    assert activated.status_code == 200, activated.text
    client.cookies.clear()
    _assert_needs_reseal(client, raw, "reseal-web-confirm")
    before = _active_count(database)
    refused = client.post(
        API + "/ai-import/batches/reseal-web-confirm/confirm",
        headers=auth_header(raw),
        json={"reviewToken": sealed["reviewToken"]},
    )
    assert_error(refused, 409, "REVIEW_CHANGED")
    assert _active_count(database) == before

    login(client)
    active = client.get(API + f"/teacher/questions/{first_id}").json()
    changed = writable(deepcopy(active["content"]))
    changed["stem"] = [{"type": "text", "text": "网页单独确认后又改题"}]
    saved = request_write(
        client,
        "PUT",
        f"/teacher/questions/{first_id}",
        {
            "content": changed,
            "defaultScore": active["defaultScore"],
            "expectedUpdatedAt": active["updatedAt"],
        },
    )
    assert saved.status_code == 200, saved.text
    client.cookies.clear()
    _assert_needs_reseal(client, raw, "reseal-web-confirm")
    resealed = _seal(client, raw, "reseal-web-confirm", ["q001", "q002"])
    assert resealed["status"] == "sealed"
    login(client)
    active = client.get(API + f"/teacher/questions/{first_id}").json()
    archived = request_write(
        client,
        "PATCH",
        f"/teacher/questions/{first_id}/status",
        {"status": "archived", "expectedUpdatedAt": active["updatedAt"]},
    )
    assert archived.status_code == 200, archived.text
    client.cookies.clear()
    _assert_needs_reseal(client, raw, "reseal-web-confirm")

    _submit_pair(client, raw, "reseal-web-delete", "网页删除草稿甲", "网页删除草稿乙")
    _seal(client, raw, "reseal-web-delete", ["q001", "q002"])
    _row, detail = _web_batch(client, "reseal-web-delete")
    delete_id = next(item["questionId"] for item in detail["items"] if item["importKey"] == "q002")
    login(client)
    current = client.get(API + f"/teacher/questions/{delete_id}").json()
    deleted = client.delete(
        API + f"/teacher/questions/{delete_id}",
        params={"expectedUpdatedAt": current["updatedAt"]},
        headers=headers(bootstrap(client)["csrfToken"]),
    )
    assert deleted.status_code == 200, deleted.text
    client.cookies.clear()
    _assert_needs_reseal(client, raw, "reseal-web-delete")


def test_filter_withdraw_end_states_and_idempotent_ops(client, database, records):
    _key_id, raw = issue_key(database, records)
    _submit_pair(client, raw, "filter-sealed", "筛选已封批甲", "筛选已封批乙")
    sealed_token = _seal(client, raw, "filter-sealed", ["q001", "q002"])["reviewToken"]
    _submit_pair(client, raw, "filter-reseal", "筛选待重封甲", "筛选待重封乙")
    _seal(client, raw, "filter-reseal", ["q001", "q002"])
    current = client.get(
        API + "/ai-import/batches/filter-reseal/questions/q001", headers=auth_header(raw)
    ).json()
    edited = deepcopy(current["content"])
    edited["stem"] = [{"type": "text", "text": "筛选待重封甲已改"}]
    assert (
        client.put(
            API + "/ai-import/batches/filter-reseal/questions/q001",
            headers=auth_header(raw),
            json={
                "expectedUpdatedAt": current["updatedAt"],
                "defaultScore": current["defaultScore"],
                "content": edited,
            },
        ).status_code
        == 200
    )
    login(client)
    sealed = client.get(API + "/admin/ai-import/batches?status=sealed").json()
    reseal = client.get(API + "/admin/ai-import/batches?status=needs_reseal").json()
    assert {item["clientBatchId"] for item in sealed["items"]} == {"filter-sealed"}
    assert {item["clientBatchId"] for item in reseal["items"]} == {"filter-reseal"}
    client.cookies.clear()

    withdrawn = client.post(
        API + "/ai-import/batches/filter-reseal/withdraw",
        headers=auth_header(raw),
        json={},
    )
    assert withdrawn.status_code == 200, withdrawn.text
    assert withdrawn.json()["status"] == "withdrawn"
    assert _api_status(client, raw, "filter-reseal") == "withdrawn"
    assert _db_row(database, "filter-reseal")["status"] == "withdrawn"

    replay = post_question(
        client, raw, submit_body("q001", batch="filter-sealed", stem="筛选已封批甲")
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["replayed"] is True
    assert _api_status(client, raw, "filter-sealed") == "sealed"
    stale = client.put(
        API + "/ai-import/batches/filter-sealed/questions/q001",
        headers=auth_header(raw),
        json={
            "expectedUpdatedAt": "2000-01-01T00:00:00Z",
            "defaultScore": 3.5,
            "content": question_payload()["content"],
        },
    )
    assert stale.status_code == 409
    assert _api_status(client, raw, "filter-sealed") == "sealed"

    confirmed = client.post(
        API + "/ai-import/batches/filter-sealed/confirm",
        headers=auth_header(raw),
        json={"reviewToken": sealed_token},
    )
    assert confirmed.status_code == 200, confirmed.text
    _row, detail = _web_batch(client, "filter-sealed")
    question_id = next(
        item["questionId"] for item in detail["items"] if item["importKey"] == "q001"
    )
    login(client)
    active = client.get(API + f"/teacher/questions/{question_id}").json()
    changed = writable(deepcopy(active["content"]))
    changed["stem"] = [{"type": "text", "text": "整批确认后再改题"}]
    saved = request_write(
        client,
        "PUT",
        f"/teacher/questions/{question_id}",
        {
            "content": changed,
            "defaultScore": active["defaultScore"],
            "expectedUpdatedAt": active["updatedAt"],
        },
    )
    assert saved.status_code == 200, saved.text
    archived = request_write(
        client,
        "PATCH",
        f"/teacher/questions/{question_id}/status",
        {"status": "archived", "expectedUpdatedAt": saved.json()["updatedAt"]},
    )
    assert archived.status_code == 200, archived.text
    client.cookies.clear()
    assert _api_status(client, raw, "filter-sealed") == "confirmed"
    stored = _db_row(database, "filter-sealed")
    assert stored["status"] == "confirmed"

    _submit_pair(client, raw, "draft-edit", "封批前改题甲", "封批前改题乙")
    current = client.get(
        API + "/ai-import/batches/draft-edit/questions/q001", headers=auth_header(raw)
    ).json()
    edited = deepcopy(current["content"])
    edited["stem"] = [{"type": "text", "text": "封批前改题甲已改"}]
    assert (
        client.put(
            API + "/ai-import/batches/draft-edit/questions/q001",
            headers=auth_header(raw),
            json={
                "expectedUpdatedAt": current["updatedAt"],
                "defaultScore": current["defaultScore"],
                "content": edited,
            },
        ).status_code
        == 200
    )
    assert _api_status(client, raw, "draft-edit") == "draft"
