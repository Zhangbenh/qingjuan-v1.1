"""Draft creation, safe confirmation and existing complete-question boundaries."""

import pytest

from .knowledge_support import POINT_A, POINT_B
from .paper_support import new_item
from .question_support import question_payload
from .roster_support import request_write
from .test_foundation_api import API, assert_contract, assert_error, bootstrap, headers, login


def create_draft(client, **changes):
    body = {"status": "draft", "content": {"subject": "科学"}, "defaultScore": None, **changes}
    response = request_write(client, "POST", "/teacher/questions", body)
    assert response.status_code == 201, response.text
    assert_contract(response, "QuestionReadDetail")
    return response.json()


def test_empty_draft_round_trip_and_incomplete_confirmation(client):
    login(client, "fixture.teacher.a")
    draft = create_draft(client)
    assert draft["status"] == "draft"
    assert draft["defaultScore"] is None
    assert draft["content"]["questionType"] is None
    assert draft["content"]["referenceAnswer"] is None
    assert draft["content"]["blankCount"] is None
    assert draft["content"]["knowledgePointIds"] == []
    assert set(draft["allowedActions"]) == {"read", "edit", "activate", "delete"}
    assert client.get(API + "/teacher/questions").json()["total"] == 0
    assert client.get(API + "/teacher/questions?status=draft").json()["total"] == 1
    assert client.get(API + "/teacher/questions?status=all").json()["total"] == 1
    failed = request_write(
        client,
        "PATCH",
        f"/teacher/questions/{draft['id']}/status",
        {"status": "active", "expectedUpdatedAt": draft["updatedAt"]},
    )
    assert_error(failed, 422, "INVALID_QUESTION")
    current = client.get(API + f"/teacher/questions/{draft['id']}").json()
    assert current == draft


@pytest.mark.parametrize("kind", ["single", "multiple", "judge", "blank", "essay"])
def test_complete_then_confirm_same_draft_id(client, kind):
    login(client, "fixture.teacher.a")
    draft = create_draft(client)
    response = request_write(
        client,
        "PUT",
        f"/teacher/questions/{draft['id']}",
        {**question_payload(kind), "expectedUpdatedAt": draft["updatedAt"]},
    )
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved["status"] == "draft"
    assert saved["updatedAt"] != draft["updatedAt"]
    stale = request_write(
        client,
        "PATCH",
        f"/teacher/questions/{draft['id']}/status",
        {"status": "active", "expectedUpdatedAt": draft["updatedAt"]},
    )
    assert_error(stale, 409, "UPDATE_CONFLICT")
    response = request_write(
        client,
        "PATCH",
        f"/teacher/questions/{draft['id']}/status",
        {"status": "active", "expectedUpdatedAt": saved["updatedAt"]},
    )
    assert response.status_code == 200, response.text
    confirmed = response.json()
    assert confirmed["id"] == draft["id"]
    assert confirmed["status"] == "active"
    assert confirmed["confirmedBy"] == confirmed["createdBy"]
    assert confirmed["confirmedAt"]
    refused = request_write(
        client,
        "PUT",
        f"/teacher/questions/{draft['id']}",
        {
            "content": {"subject": "科学"},
            "defaultScore": None,
            "expectedUpdatedAt": confirmed["updatedAt"],
        },
    )
    assert_error(refused, 422, "VALIDATION_ERROR")


def test_default_creation_stays_complete_and_rejects_missing_fields(client):
    login(client, "fixture.teacher.a")
    rejected = request_write(client, "POST", "/teacher/questions", {"content": {"subject": "科学"}})
    assert_error(rejected, 422, "VALIDATION_ERROR")
    normal = request_write(client, "POST", "/teacher/questions", question_payload())
    assert normal.status_code == 201 and normal.json()["status"] == "active"


def test_draft_cannot_archive_or_get_selected_for_paper(client):
    login(client, "fixture.teacher.a")
    body = question_payload()
    draft = create_draft(client, **body)
    archived = request_write(
        client,
        "PATCH",
        f"/teacher/questions/{draft['id']}/status",
        {"status": "archived", "expectedUpdatedAt": draft["updatedAt"]},
    )
    assert_error(archived, 409, "STATE_CONFLICT")
    item = new_item(source=draft["id"], content=draft["content"])
    paper = request_write(
        client,
        "POST",
        "/teacher/papers",
        {"title": "不允许草稿来源", "subject": "科学", "description": "", "items": [item]},
    )
    assert_error(paper, 409, "STATE_CONFLICT")


def test_draft_excluded_from_knowledge_counts_and_disabled_selection_refused(client, database):
    login(client, "fixture.teacher.a")
    draft = create_draft(client, **question_payload())
    usage = client.get(API + f"/teacher/knowledge-nodes/{POINT_A}/usage").json()
    assert usage["myQuestions"] == {"active": 0, "archived": 0, "total": 0}
    with database.connect() as conn:
        conn.execute("UPDATE public.knowledge_nodes SET status='inactive' WHERE id=%s", (POINT_B,))
    response = request_write(
        client,
        "PATCH",
        f"/teacher/questions/{draft['id']}/status",
        {"status": "active", "expectedUpdatedAt": draft["updatedAt"]},
    )
    assert_error(response, 422, "INVALID_KNOWLEDGE_SELECTION")
    assert client.get(API + f"/teacher/questions/{draft['id']}").json()["status"] == "draft"


def test_delete_only_own_draft_with_current_token(client):
    login(client, "fixture.teacher.a")
    draft = create_draft(client)
    bad = request_write(
        client,
        "PUT",
        f"/teacher/questions/{draft['id']}",
        {
            "content": {"subject": "科学", "stem": [{"type": "text", "text": "草稿修改"}]},
            "expectedUpdatedAt": draft["updatedAt"],
        },
    )
    saved = bad.json()
    stale = client.delete(
        API + f"/teacher/questions/{draft['id']}",
        params={"expectedUpdatedAt": draft["updatedAt"]},
        headers=headers(bootstrap(client)["csrfToken"]),
    )
    assert_error(stale, 409, "UPDATE_CONFLICT")
    deleted = client.delete(
        API + f"/teacher/questions/{draft['id']}",
        params={"expectedUpdatedAt": saved["updatedAt"]},
        headers=headers(bootstrap(client)["csrfToken"]),
    )
    assert deleted.status_code == 200 and deleted.json() == {"id": draft["id"], "deleted": True}
    assert client.get(API + f"/teacher/questions/{draft['id']}").status_code == 404
