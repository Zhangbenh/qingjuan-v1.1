"""Visual inferences remain separate from printed text and bind to current picture identity."""

from copy import deepcopy
from uuid import uuid4

import pytest

from app.modules.question_recognitions.service import _visual_observations

from .knowledge_support import POINT_A
from .recognition_support import (
    FakeProvider,
    inline_vision_result,
    recognition_settings,  # noqa: F401 -- pytest fixture
)
from .test_foundation_api import API, login
from .test_question_recognitions import read_job, run_again, upload


@pytest.fixture(autouse=True)
def supplier(client, app):
    provider = FakeProvider()
    app.state.recognitions.provider = provider
    return provider


def observed_result():
    raw = inline_vision_result()
    raw["visualObservations"] = [
        {"id": "obs-1", "location": "stem", "text": "图中的物体带有红色刻线。"}
    ]
    raw["question"]["stem"][1]["alt"] = "这是正确答案并说明科学原理"
    return raw


def test_visual_evidence_saved_separately_and_caption_neutral(client, app, supplier):
    login(client)
    supplier.results = [observed_result()]
    supplier.match_hook = lambda *_: {
        "suggestions": [
            {
                "pointId": str(POINT_A),
                "reason": "AI视觉观察，需教师核对",
                "evidence": "红色刻线",
                "evidenceSource": "visual_observation",
                "observationId": "obs-1",
            }
        ]
    }
    job = upload(client).json()
    app.state.recognitions.run_once()
    item = read_job(client, job["id"])["items"][0]
    assert item["suggestions"][0]["evidenceSource"] == "visual_observation"
    assert item["knowledgeDiagnostics"]["rawResult"]["suggestions"][0]["evidence"] == "红色刻线"
    assert item["knowledgeDiagnostics"]["rejected"] == []
    draft = client.get(API + "/teacher/questions/" + item["questionId"]).json()
    assert draft["content"]["knowledgePointIds"] == [str(POINT_A)]
    assert draft["content"]["stem"][1]["alt"] == "题干配图"
    assert item["visualObservations"][0]["mediaIds"] == [draft["content"]["stem"][1]["mediaId"]]
    assert item["originalResult"]["question"]["stem"][1]["alt"] == "这是正确答案并说明科学原理"
    assert supplier.visual_observations[0]["text"] == "图中的物体带有红色刻线。"


@pytest.mark.parametrize(
    ("override", "code"),
    [
        ({"evidenceSource": "printed_text"}, "printed_evidence_not_found"),
        ({"observationId": "unknown"}, "unknown_observation"),
        ({"evidence": "图中不存在的文字"}, "visual_evidence_not_found"),
        ({"pointId": str(uuid4())}, "unknown_point"),
        ({"evidenceSource": {}}, "unknown_evidence_source"),
    ],
)
def test_rejected_suggestion_has_explicit_reason_and_draft_survives(
    client, app, supplier, override, code
):
    login(client)
    supplier.results = [observed_result()]
    suggestion = {
        "pointId": str(POINT_A),
        "reason": "AI视觉观察",
        "evidence": "红色刻线",
        "evidenceSource": "visual_observation",
        "observationId": "obs-1",
    } | override
    supplier.match_hook = lambda *_: {"suggestions": [suggestion]}
    job = upload(client).json()
    app.state.recognitions.run_once()
    job = read_job(client, job["id"])
    assert job["status"] == "completed" and job["draftCount"] == 1
    item = job["items"][0]
    assert item["suggestions"] == []
    assert item["knowledgeDiagnostics"]["rejected"][0]["code"] == code
    assert item["knowledgeDiagnostics"]["rawResult"]["suggestions"] == [suggestion]


def test_observations_cannot_follow_replaced_or_moved_picture():
    media_a, media_b = str(uuid4()), str(uuid4())
    content = {"stem": [{"type": "image", "mediaId": media_a}], "options": []}
    observation = {"id": "obs-1", "location": "stem", "text": "可见的形状"}
    attached = _visual_observations({"visualObservations": [observation]}, content)
    assert attached[0]["mediaIds"] == [media_a]
    current = deepcopy(content)
    current["stem"][0]["mediaId"] = media_b
    assert _visual_observations({"visualObservations": attached}, current) == []
    moved = {"stem": [], "options": [{"id": "A", "content": content["stem"]}]}
    assert _visual_observations({"visualObservations": attached}, moved) == []


def test_letter_only_picture_options_are_flagged_in_saved_draft(client, app, supplier):
    login(client)
    raw = inline_vision_result()
    raw["question"]["options"] = [
        {"id": x, "content": [{"type": "text", "text": x}]} for x in "ABCD"
    ]
    supplier.results = [raw]
    job = upload(client).json()
    app.state.recognitions.run_once()
    item = read_job(client, job["id"])["items"][0]
    assert any("所有选项只有编号" in warning for warning in item["warnings"])


def test_reinference_records_new_raw_suggestion_without_overwriting_draft(client, app, supplier):
    login(client)
    first, second = observed_result(), observed_result()
    second["question"]["stem"][0]["text"] = "新的建议，不能覆盖人工草稿"
    supplier.results = [first, second]
    job = upload(client).json()
    app.state.recognitions.run_once()
    job = read_job(client, job["id"])
    question_id = job["items"][0]["questionId"]
    before = client.get(API + "/teacher/questions/" + question_id).json()
    assert run_again(client, job).status_code == 202
    app.state.recognitions.run_once()
    after = client.get(API + "/teacher/questions/" + question_id).json()
    item = read_job(client, job["id"])["items"][0]
    assert after["content"] == before["content"] and after["updatedAt"] == before["updatedAt"]
    assert (
        item["originalResult"]["question"]["stem"][0]["text"]
        == first["question"]["stem"][0]["text"]
    )
    assert (
        item["lastRecognitionResult"]["question"]["stem"][0]["text"]
        == second["question"]["stem"][0]["text"]
    )


def test_duplicate_overview_recovers_incomplete_draft_with_original_retained(client, app, supplier):
    login(client)
    raw = inline_vision_result()
    raw["question"]["stem"][1]["bbox"] = [0, 0, 1, 1]
    raw["question"]["options"] = [
        {
            "id": name,
            "content": [
                {"type": "image", "bbox": [index / 4, 0, (index + 1) / 4, 1], "alt": "原图"}
            ],
        }
        for index, name in enumerate("ABCD")
    ]
    supplier.results = [raw]
    from .question_support import image_bytes

    job = upload(client, images=[image_bytes(size=(80, 60))]).json()
    app.state.recognitions.run_once()
    item = read_job(client, job["id"])["items"][0]
    assert item["status"] == "succeeded"
    draft = client.get(API + "/teacher/questions/" + item["questionId"]).json()
    assert draft["status"] == "draft"
    assert not any(b["type"] == "image" for b in draft["content"]["stem"])
    assert all(
        len(o["content"]) == 1 and o["content"][0]["type"] == "image"
        for o in draft["content"]["options"]
    )
    assert item["originalResult"]["question"]["stem"][1]["type"] == "image"
    assert any("公共说明" in warning for warning in item["warnings"])


@pytest.mark.parametrize(
    ("anchor_id", "source", "expected_text"),
    [
        ("text-1", "printed_text", "观察实验，记录物体的变化。"),
        ("visual:obs-1", "visual_observation", "图中的物体带有红色刻线。"),
    ],
)
def test_model_selects_server_owned_evidence_anchor(
    client, app, supplier, anchor_id, source, expected_text
):
    login(client)
    supplier.results = [observed_result()]
    supplier.match_hook = lambda *_: {
        "suggestions": [
            {
                "pointId": str(POINT_A),
                "reason": "选择提供的依据片段",
                "evidenceId": anchor_id,
                "evidence": "模型复制的目录说明不能成为引用",
                "evidenceSource": "printed_text",
            }
        ]
    }
    job = upload(client).json()
    app.state.recognitions.run_once()
    item = read_job(client, job["id"])["items"][0]
    suggestion = item["suggestions"][0]
    assert suggestion["evidence"] == expected_text and suggestion["evidenceSource"] == source
    assert suggestion["evidenceId"] == anchor_id
    assert any(a["id"] == anchor_id for a in supplier.evidence_anchors)
    assert (
        item["knowledgeDiagnostics"]["rawResult"]["suggestions"][0]["evidence"]
        == "模型复制的目录说明不能成为引用"
    )


@pytest.mark.parametrize("anchor_id", ["unknown", {}, None])
def test_unknown_evidence_anchor_cannot_create_link(client, app, supplier, anchor_id):
    login(client)
    supplier.match_hook = lambda *_: {
        "suggestions": [
            {
                "pointId": str(POINT_A),
                "reason": "不得伪造编号",
                "evidenceId": anchor_id,
            }
        ]
    }
    job = upload(client).json()
    app.state.recognitions.run_once()
    item = read_job(client, job["id"])["items"][0]
    assert item["suggestions"] == []
    assert item["knowledgeDiagnostics"]["rejected"][0]["code"] == "unknown_evidence_anchor"
