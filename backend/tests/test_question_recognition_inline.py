"""Inline model coordinates produce correctly placed private crops without dual references."""

import json
from dataclasses import replace
from io import BytesIO

import httpx
import pytest
from PIL import Image

from app.modules.question_recognitions.provider import REVIEW_PROMPT, QwenProvider

from .knowledge_support import POINT_A
from .recognition_support import (
    FakeProvider,
    inline_vision_result,
    recognition_settings,  # noqa: F401 -- pytest fixture
)
from .roster_support import snapshot_rows
from .test_foundation_api import API, login
from .test_question_recognitions import count_questions, read_job, run_again, upload


@pytest.fixture(autouse=True)
def supplier(client, app):
    fake = FakeProvider()
    app.state.recognitions.provider = fake
    return fake


def test_provider_inline_images_to_draft_crops_and_knowledge(client, app, settings):
    login(client)
    raw = inline_vision_result(score=2)
    raw["question"]["stem"][1]["bbox"] = [0.1, 0.1, 0.6, 0.4]
    raw["question"]["options"][0]["content"] = [
        {"type": "text", "text": "选项图前"},
        {"type": "image", "bbox": [0.1, 0.6, 0.3, 0.8], "alt": "选项A配图"},
        {"type": "text", "text": "选项图后"},
    ]
    calls = []

    def remote(request):
        calls.append(request)
        body = json.loads(request.content)
        result = (
            {"issues": []}
            if body["messages"][0]["content"] == REVIEW_PROMPT
            else raw
            if isinstance(body["messages"][1]["content"], list)
            else {
                "suggestions": [
                    {"pointId": str(POINT_A), "reason": "考查观察记录", "evidence": "观察实验"}
                ]
            }
        )
        return httpx.Response(
            200,
            json={
                "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(result)}}]
            },
        )

    app.state.recognitions.provider = QwenProvider(
        replace(settings, ai_api_key="synthetic-test-key"), transport=httpx.MockTransport(remote)
    )
    source_image = Image.new("RGB", (100, 100))
    source_image.paste((240, 40, 20), (10, 10, 60, 40))
    source_image.paste((20, 180, 40), (10, 60, 30, 80))
    buffer = BytesIO()
    source_image.save(buffer, format="PNG")
    job = upload(client, images=[buffer.getvalue()]).json()
    app.state.recognitions.run_once()
    item = read_job(client, job["id"])["items"][0]
    assert item["status"] == "succeeded" and len(calls) == 3
    draft = client.get(API + "/teacher/questions/" + item["questionId"]).json()
    content = draft["content"]
    assert content["knowledgePointIds"] == [str(POINT_A)] and draft["defaultScore"] == 2
    assert "bbox" not in content["stem"][1] and "regionId" not in content["stem"][1]
    for block, size, color in [
        (content["stem"][1], (50, 30), (240, 40, 20)),
        (content["options"][0]["content"][1], (20, 20), (20, 180, 40)),
    ]:
        response = client.get(API + "/media/" + block["mediaId"] + "/content")
        assert response.status_code == 200
        with Image.open(BytesIO(response.content)) as crop:
            assert crop.size == size and crop.getpixel((0, 0)) == color
    assert [b["type"] for b in content["options"][0]["content"]] == ["text", "image", "text"]
    assert not any("未自动加入" in warning for warning in item["warnings"])


def test_same_inline_box_deduplicates_and_reuses_media_on_rerun(client, app, supplier, database):
    login(client)
    raw = inline_vision_result()
    raw["question"]["options"][0]["content"].append(
        {"type": "image", "regionId": "option-image", "bbox": [0, 0, 1, 1], "alt": "再次引用"}
    )
    supplier.results = [raw]
    job = upload(client).json()
    app.state.recognitions.run_once()
    job = read_job(client, job["id"])
    content = job["items"][0]["latestResult"]["content"]
    media_id = content["stem"][1]["mediaId"]
    assert media_id == content["options"][0]["content"][1]["mediaId"]
    assert run_again(client, job).status_code == 202
    app.state.recognitions.run_once()
    latest = read_job(client, job["id"])["items"][0]["latestResult"]["content"]
    assert latest["stem"][1]["mediaId"] == media_id
    assert snapshot_rows(database, "SELECT count(*) AS n FROM public.media_files")[0]["n"] == 1


@pytest.mark.parametrize(
    "bad",
    [
        "no_location",
        "unknown_reference",
        "bad_box",
        "conflicting_inline_id",
        "conflicting_legacy_id",
        "five_boxes",
        "bad_unused_legacy",
    ],
)
def test_inline_locations_are_strict_and_never_partially_saved(
    client, app, supplier, database, bad
):
    login(client)
    raw = inline_vision_result()
    image = raw["question"]["stem"][1]
    if bad == "no_location":
        image.pop("bbox")
    elif bad == "unknown_reference":
        image.pop("bbox")
        image["regionId"] = "absent"
    elif bad == "bad_box":
        image["bbox"] = [0, 0, 1000, 1000]
    elif bad == "conflicting_inline_id":
        image["regionId"] = "same"
        raw["question"]["stem"].append(
            {"type": "image", "regionId": "same", "bbox": [0.1, 0.1, 0.8, 0.8]}
        )
    elif bad == "conflicting_legacy_id":
        image["regionId"] = "same"
        raw["regions"] = [{"id": "same", "bbox": [0.1, 0.1, 0.8, 0.8]}]
    elif bad == "five_boxes":
        raw["question"]["stem"] = [raw["question"]["stem"][0]] + [
            {"type": "image", "bbox": [index * 0.18, 0.1, index * 0.18 + 0.1, 0.4]}
            for index in range(5)
        ]
    else:
        raw["regions"] = [{"id": "unused", "bbox": [-1, 0, 1, 1]}]
    supplier.results = [raw]
    job = upload(client).json()
    app.state.recognitions.run_once()
    job = read_job(client, job["id"])
    assert job["status"] == "failed" and count_questions(database) == 0
    assert snapshot_rows(database, "SELECT count(*) AS n FROM public.media_files")[0]["n"] == 0
