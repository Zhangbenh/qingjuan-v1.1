"""A matched ZIP question becomes an ordinary source with an independent paper snapshot."""

from .knowledge_support import POINT_A
from .paper_support import create_paper, new_item
from .roster_support import request_write
from .test_foundation_api import API, login
from .test_question_import_jobs import Provider, job, matching_service, question, save, v3


def test_import_draft_confirmation_and_paper_source_preserve_id_and_snapshot(client, app):
    login(client)
    document, assets = v3(kinds=("essay",), images=True)
    batch = job(client, document, assets)
    question_id = batch["items"][0]["questionId"]
    draft = question(client, question_id)
    draft["content"]["knowledgePointIds"] = [str(POINT_A)]
    item = new_item(content=draft["content"], source=question_id, score=3.5)
    refused = request_write(
        client,
        "POST",
        "/teacher/papers",
        {"title": "尚未确认的导入题", "subject": "科学", "description": "", "items": [item]},
    )
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "STATE_CONFLICT"

    service = matching_service(app, provider=Provider())
    assert service.run_once() == 1
    draft = question(client, question_id)
    matching = draft["importMatching"]
    assert draft["content"]["knowledgePointIds"] == []
    draft["content"]["knowledgePointIds"] = [str(POINT_A)]
    saved = save(
        client,
        draft,
        knowledgeMatchingReview={
            "runId": matching["runId"],
            "basedOnUpdatedAt": matching["basedOnUpdatedAt"],
        },
    )
    assert saved.status_code == 200, saved.text
    confirmed = request_write(
        client,
        "PATCH",
        f"/teacher/questions/{question_id}/status",
        {"status": "active", "expectedUpdatedAt": saved.json()["updatedAt"]},
    )
    assert confirmed.status_code == 200, confirmed.text
    active = confirmed.json()
    assert active["id"] == question_id

    result = create_paper(
        client,
        [new_item(content=active["content"], source=question_id, score=3.5)],
        title="导入确认后手工组卷",
    )
    paper = result["paper"]
    snapshot = paper["items"][0]["content"]
    assert paper["items"][0]["sourceQuestionId"] == question_id
    assert snapshot["knowledgePointIds"] == [str(POINT_A)]
    assert snapshot["stem"] == active["content"]["stem"]

    active["content"]["stem"][0]["text"] = "题库之后修改，已经保存的卷内副本必须不变。"
    updated = save(client, active)
    assert updated.status_code == 200, updated.text
    reread = client.get(API + f"/teacher/papers/{paper['id']}")
    assert reread.status_code == 200, reread.text
    assert reread.json()["items"][0]["content"] == snapshot
    assert reread.json()["items"][0]["sourceQuestionId"] == question_id
