from __future__ import annotations

import json
from copy import deepcopy
from uuid import uuid4

import pytest

from .paper_support import (
    create_paper,
    delete_paper,
    history_rows,
    new_item,
    paper_snapshot,
    publish_paper_history,
    save_body,
)
from .question_support import create_question
from .roster_support import read_ok, request_write, snapshot_rows
from .test_foundation_api import API, assert_contract, assert_error, bootstrap, headers, login


def test_empty_paper_draft_and_five_question_types_have_exact_totals_and_id_mapping(
    client, records
):
    login(client)
    empty = create_paper(client)["paper"]
    assert empty["status"] == "draft"
    assert empty["createdBy"] == str(records["teacher_a"])
    assert empty["items"] == []
    assert (empty["questionCount"], empty["fullScore"]) == (0, 0)
    assert "delete" in empty["allowedActions"]
    items = [
        new_item(kind, order=index, score=0.29)
        for index, kind in enumerate(["single", "multiple", "judge", "blank", "essay"], 1)
    ]
    created = create_paper(client, items)
    paper = created["paper"]
    assert paper["questionCount"] == 5
    assert paper["fullScore"] == 1.45
    assert len({row["paperItemId"] for row in paper["items"]}) == 5
    assert {row["clientItemKey"] for row in created["itemIdMap"]} == {
        item["clientItemKey"] for item in items
    }
    assert {row["paperItemId"] for row in created["itemIdMap"]} == {
        item["paperItemId"] for item in paper["items"]
    }
    assert [
        {
            key: value
            for key, value in row["content"].items()
            if key not in {"knowledgeTags", "knowledgeGroups"}
        }
        for row in paper["items"]
    ] == [item["content"] for item in items]
    assert read_ok(client, f"/teacher/papers/{paper['id']}", "PaperDetail") == paper


def test_total_score_can_exceed_single_item_numeric_limit(client):
    login(client)
    paper = create_paper(
        client, [new_item(order=1, score=999999.99), new_item(order=2, score=999999.99)]
    )["paper"]
    assert paper["fullScore"] == 1999999.98
    assert_contract(client.get(API + f"/teacher/papers/{paper['id']}"), "PaperDetail")


def test_large_legal_total_keeps_two_decimal_places(client):
    login(client)
    items = [new_item(order=index, score=999999.99) for index in range(1, 135)]
    items.append(new_item(order=135, score=217729.36))
    paper = create_paper(client, items)["paper"]
    assert paper["fullScore"] == 134217728.02
    assert read_ok(client, "/teacher/papers", "PaperPage")["items"][0]["fullScore"] == 134217728.02


def test_maximum_999_items_round_trip_but_1000_items_are_rejected(client, database):
    login(client)
    items = [new_item(order=index) for index in range(1, 1000)]
    created = create_paper(client, items)
    assert created["paper"]["questionCount"] == 999
    assert created["paper"]["fullScore"] == 289.71
    assert len(created["itemIdMap"]) == 999
    assert (
        len(read_ok(client, f"/teacher/papers/{created['paper']['id']}", "PaperDetail")["items"])
        == 999
    )
    rejected = request_write(
        client,
        "POST",
        "/teacher/papers",
        {"title": "不允许千题", "subject": "科学", "items": [*items, new_item(order=1000)]},
    )
    assert_error(rejected, 422, "VALIDATION_ERROR")
    assert len(snapshot_rows(database, "SELECT id FROM public.papers")) == 1


def test_whole_paper_json_over_two_mib_never_writes_partial_paper(client, database, settings):
    login(client)
    items = [new_item(order=index) for index in range(1, 121)]
    for item in items:
        item["content"]["stem"] = [{"type": "text", "text": "x" * 19000}]
    raw = json.dumps({"title": "超过请求上限", "subject": "科学", "items": items})
    assert len(raw.encode()) > settings.max_body_bytes
    response = client.post(
        API + "/teacher/papers",
        content=raw,
        headers={**headers(bootstrap(client)["csrfToken"]), "Content-Type": "application/json"},
    )
    assert_error(response, 413, "PAYLOAD_TOO_LARGE")
    assert snapshot_rows(database, "SELECT id FROM public.papers") == []
    assert snapshot_rows(database, "SELECT id FROM public.paper_items") == []


@pytest.mark.parametrize(
    "literal,code",
    [
        ("0", "VALIDATION_ERROR"),
        ("1.001", "VALIDATION_ERROR"),
        ("0.290000000000000000001", "VALIDATION_ERROR"),
        ("1e99999999999999999999999", "INVALID_JSON"),
    ],
)
def test_item_score_preserves_raw_decimal_validation(client, literal, code):
    login(client)
    item = new_item(score="RAW_SCORE")
    raw = json.dumps({"title": "分值检查", "subject": "科学", "items": [item]}).replace(
        '"RAW_SCORE"', literal
    )
    response = client.post(
        API + "/teacher/papers",
        content=raw,
        headers={**headers(bootstrap(client)["csrfToken"]), "Content-Type": "application/json"},
    )
    assert_error(response, 400 if code == "INVALID_JSON" else 422, code)


def test_full_replace_removes_missing_items_and_consumes_new_id_map_once(client, database):
    login(client)
    created = create_paper(client, [new_item(order=1), new_item(order=2)])
    before = created["paper"]
    kept = deepcopy(before["items"][0])
    removed_id = before["items"][1]["paperItemId"]
    kept["score"] = 5
    added = new_item(order=2, key="added-later")
    saved = request_write(
        client, "PUT", f"/teacher/papers/{before['id']}", save_body(before, items=[kept, added])
    )
    assert saved.status_code == 200, saved.text
    assert_contract(saved, "PaperSaveResult")
    after = saved.json()["paper"]
    assert saved.json()["itemIdMap"] == [
        {"clientItemKey": "added-later", "paperItemId": after["items"][1]["paperItemId"]}
    ]
    assert after["items"][0]["paperItemId"] == kept["paperItemId"]
    assert removed_id not in {item["paperItemId"] for item in after["items"]}
    assert after["fullScore"] == 5.29
    assert (
        snapshot_rows(database, "SELECT id FROM public.paper_items WHERE id=%s", (removed_id,))
        == []
    )
    no_duplicate = request_write(client, "PUT", f"/teacher/papers/{after['id']}", save_body(after))
    assert no_duplicate.status_code == 200
    assert no_duplicate.json()["itemIdMap"] == []
    assert no_duplicate.json()["paper"] == after
    assert (
        len(
            snapshot_rows(
                database, "SELECT id FROM public.paper_items WHERE paper_id=%s", (after["id"],)
            )
        )
        == 2
    )


def test_source_is_trace_only_and_existing_item_cannot_be_rebound(client, database):
    login(client)
    first, second = create_question(client), create_question(client)
    item = new_item(source=first["id"], content=first["content"], score=9)
    item["content"]["stem"] = [{"type": "text", "text": "卷内独立修改内容"}]
    created = create_paper(client, [item])["paper"]
    assert created["items"][0]["content"]["stem"][0]["text"] == "卷内独立修改内容"
    assert created["items"][0]["score"] == 9
    before = paper_snapshot(database, created["id"])
    for source in [None, second["id"]]:
        rebound = deepcopy(created["items"])
        rebound[0]["sourceQuestionId"] = source
        response = request_write(
            client, "PUT", f"/teacher/papers/{created['id']}", save_body(created, items=rebound)
        )
        assert_error(response, 422, "VALIDATION_ERROR")
        assert paper_snapshot(database, created["id"]) == before


def test_item_explanation_is_optional_preserves_on_omission_and_clears_explicitly(client):
    login(client)
    explanation = "先看实验现象。\n再结合题目条件判断。"
    item = {**new_item(), "explanation": explanation}
    paper = create_paper(client, [item])["paper"]
    target = f"/teacher/papers/{paper['id']}"
    assert read_ok(client, target, "PaperDetail")["items"][0]["explanation"] == explanation

    # Older editing clients omit the new field but can still update the item.
    body = save_body(paper)
    body["items"][0].pop("explanation")
    body["items"][0]["score"] = 5
    saved = request_write(client, "PUT", target, body)
    assert saved.status_code == 200, saved.text
    updated = saved.json()["paper"]
    assert updated["items"][0]["explanation"] == explanation
    assert updated["items"][0]["score"] == 5

    body = save_body(updated)
    for invalid in (None, 1, "长" * 10001):
        body["items"][0]["explanation"] = invalid
        assert_error(request_write(client, "PUT", target, body), 422, "VALIDATION_ERROR")
    body["items"][0]["explanation"] = "说明原理。"
    replaced = request_write(client, "PUT", target, body)
    assert replaced.status_code == 200, replaced.text
    assert_contract(replaced, "PaperSaveResult")
    changed = replaced.json()["paper"]
    assert changed["items"][0]["explanation"] == "说明原理。"
    assert changed["updatedAt"] != updated["updatedAt"]

    body = save_body(changed)
    body["items"][0]["explanation"] = ""
    cleared = request_write(client, "PUT", target, body)
    assert cleared.status_code == 200, cleared.text
    assert "explanation" not in read_ok(client, target, "PaperDetail")["items"][0]


def test_foreign_or_unknown_item_id_cannot_be_imported_through_save(client, database):
    login(client)
    first = create_paper(client, [new_item()])["paper"]
    second = create_paper(client, [new_item()])["paper"]
    before = paper_snapshot(database, first["id"])
    for foreign_id in [second["items"][0]["paperItemId"], str(uuid4())]:
        forged = deepcopy(first["items"])
        forged[0]["paperItemId"] = foreign_id
        assert_error(
            request_write(
                client, "PUT", f"/teacher/papers/{first['id']}", save_body(first, items=forged)
            ),
            404,
            "RESOURCE_NOT_FOUND",
        )
        assert paper_snapshot(database, first["id"]) == before


@pytest.mark.parametrize(
    "failure", ["duplicate-order", "gapped-order", "duplicate-key", "duplicate-existing-id"]
)
def test_invalid_order_and_id_sets_are_rejected_without_partial_save(client, database, failure):
    login(client)
    paper = create_paper(client, [new_item(order=1), new_item(order=2)])["paper"]
    before = paper_snapshot(database, paper["id"])
    items = deepcopy(paper["items"])
    if failure == "duplicate-order":
        items[1]["order"] = 1
    elif failure == "gapped-order":
        items[1]["order"] = 3
    elif failure == "duplicate-key":
        items = [new_item(order=1, key="same"), new_item(order=2, key="same")]
    else:
        items[1]["paperItemId"] = items[0]["paperItemId"]
    response = request_write(
        client, "PUT", f"/teacher/papers/{paper['id']}", save_body(paper, items=items)
    )
    assert_error(response, 422, "VALIDATION_ERROR")
    assert paper_snapshot(database, paper["id"]) == before


def test_paper_item_reorder_and_subject_change_preserve_ids_and_creation_times(client, database):
    login(client)
    paper = create_paper(client, [new_item(order=1), new_item(order=2)])["paper"]
    original = {str(item["id"]): item for item in paper_snapshot(database, paper["id"])["items"]}
    reordered = list(reversed(deepcopy(paper["items"])))
    for index, item in enumerate(reordered, 1):
        item["order"] = index
    response = request_write(
        client, "PUT", f"/teacher/papers/{paper['id']}", save_body(paper, items=reordered)
    )
    assert response.status_code == 200, response.text
    after_reorder = response.json()["paper"]
    assert [item["paperItemId"] for item in after_reorder["items"]] == [
        item["paperItemId"] for item in reordered
    ]
    changed_items = deepcopy(after_reorder["items"])
    for item in changed_items:
        item["content"]["subject"] = "数学"
        from .knowledge_support import MATH_POINT

        item["content"]["knowledgePointIds"] = [str(MATH_POINT)]
    changed = request_write(
        client,
        "PUT",
        f"/teacher/papers/{paper['id']}",
        save_body(after_reorder, items=changed_items, subject="数学"),
    )
    assert changed.status_code == 200, changed.text
    assert_contract(changed, "PaperSaveResult")
    for row in paper_snapshot(database, paper["id"])["items"]:
        assert row["id"] in {item["id"] for item in original.values()}
        old = original[str(row["id"])]
        assert row["created_at"] == old["created_at"]
        assert row["updated_at"] > old["updated_at"]
        assert row["question_snapshot"]["subject"] == "数学"


def test_whole_save_cas_noop_and_old_token_order(client, database):
    login(client)
    paper = create_paper(client, [new_item()])["paper"]
    original = paper_snapshot(database, paper["id"])
    same = request_write(client, "PUT", f"/teacher/papers/{paper['id']}", save_body(paper))
    assert same.status_code == 200
    assert same.json()["paper"] == paper
    assert paper_snapshot(database, paper["id"]) == original
    updated = request_write(
        client, "PUT", f"/teacher/papers/{paper['id']}", save_body(paper, title="新标题")
    )
    assert updated.status_code == 200
    assert_error(
        request_write(
            client, "PUT", f"/teacher/papers/{paper['id']}", save_body(paper, title="旧标题覆盖")
        ),
        409,
        "UPDATE_CONFLICT",
    )
    assert_error(delete_paper(client, paper["id"], paper["updatedAt"]), 409, "UPDATE_CONFLICT")


def test_copy_uses_new_paper_and_item_ids_and_bounded_default_title(client):
    login(client)
    paper = create_paper(client, [new_item(order=1), new_item(order=2)], title="长" * 200)["paper"]
    copied = request_write(
        client,
        "POST",
        f"/teacher/papers/{paper['id']}/copy",
        {"expectedUpdatedAt": paper["updatedAt"]},
    )
    assert copied.status_code == 201, copied.text
    assert_contract(copied, "PaperDetail")
    clone = copied.json()
    assert clone["id"] != paper["id"]
    assert clone["title"] == "长" * 196 + "（副本）"
    assert clone["status"] == "draft"
    assert not {item["paperItemId"] for item in clone["items"]}.intersection(
        item["paperItemId"] for item in paper["items"]
    )
    assert [item["content"] for item in clone["items"]] == [
        item["content"] for item in paper["items"]
    ]


def test_archive_is_readonly_without_restore_and_unreferenced_draft_deletion_is_atomic(
    client, database
):
    login(client)
    draft = create_paper(client, [new_item()])["paper"]
    deleted = delete_paper(client, draft["id"], draft["updatedAt"])
    assert deleted.status_code == 200
    assert_contract(deleted, "PaperDeleteResult")
    assert paper_snapshot(database, draft["id"]) == {"paper": [], "items": []}
    archived_draft = create_paper(client, [new_item()])["paper"]
    archived = request_write(
        client,
        "PATCH",
        f"/teacher/papers/{archived_draft['id']}/status",
        {"status": "archived", "expectedUpdatedAt": archived_draft["updatedAt"]},
    )
    assert archived.status_code == 200
    assert "edit" not in archived.json()["allowedActions"]
    assert_error(
        request_write(
            client, "PUT", f"/teacher/papers/{archived_draft['id']}", save_body(archived.json())
        ),
        409,
        "PAPER_LOCKED",
    )
    assert_error(
        delete_paper(client, archived_draft["id"], archived_draft["updatedAt"]),
        409,
        "UPDATE_CONFLICT",
    )
    assert_error(
        delete_paper(client, archived_draft["id"], archived.json()["updatedAt"]),
        409,
        "PAPER_LOCKED",
    )
    assert_error(
        request_write(
            client,
            "PATCH",
            f"/teacher/papers/{archived_draft['id']}/status",
            {"status": "draft", "expectedUpdatedAt": archived.json()["updatedAt"]},
        ),
        422,
        "VALIDATION_ERROR",
    )


def test_locked_paper_copy_and_archive_keep_nonempty_task_and_answers_and_delete_precedence(
    client, database, records
):
    login(client)
    explanation = "卷内原解析"
    paper = create_paper(client, [{**new_item(), "explanation": explanation}])["paper"]
    publish_paper_history(database, records, paper)
    locked = read_ok(client, f"/teacher/papers/{paper['id']}", "PaperDetail")
    before = history_rows(database)
    assert before["task_students"] and before["answer_records"]
    assert_error(delete_paper(client, paper["id"], paper["updatedAt"]), 409, "UPDATE_CONFLICT")
    assert_error(delete_paper(client, paper["id"], locked["updatedAt"]), 409, "PAPER_REFERENCED")
    edited = save_body(locked)
    edited["items"][0]["explanation"] = ""
    assert_error(
        request_write(client, "PUT", f"/teacher/papers/{paper['id']}", edited),
        409,
        "PAPER_LOCKED",
    )
    copied = request_write(
        client,
        "POST",
        f"/teacher/papers/{paper['id']}/copy",
        {"expectedUpdatedAt": locked["updatedAt"]},
    )
    assert copied.status_code == 201
    assert copied.json()["status"] == "draft"
    assert copied.json()["items"][0]["explanation"] == explanation
    assert history_rows(database) == before
    archived = request_write(
        client,
        "PATCH",
        f"/teacher/papers/{paper['id']}/status",
        {"status": "archived", "expectedUpdatedAt": locked["updatedAt"]},
    )
    assert archived.status_code == 200
    assert history_rows(database) == before
    assert_error(
        delete_paper(client, paper["id"], archived.json()["updatedAt"]), 409, "PAPER_REFERENCED"
    )
