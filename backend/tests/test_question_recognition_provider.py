"""No remote calls: verify exact provider protocol, bounded parsing and redacted failures."""

import json
from dataclasses import replace
from decimal import Decimal

import httpx
import pytest

from app.errors import ApiError
from app.modules.question_recognitions.provider import QwenProvider


def test_qwen_rest_image_json_mode_and_no_credential_echo(settings):
    captured = []

    def handle(request):
        captured.append(request)
        return httpx.Response(
            200,
            json={"choices": [{"finish_reason": "stop", "message": {"content": '{"value":2.50}'}}]},
        )

    configured = replace(settings, ai_api_key="synthetic-private-key")
    provider = QwenProvider(configured, transport=httpx.MockTransport(handle))
    assert provider.recognize(b"fake-image-bytes", "image/png") == {"value": Decimal("2.50")}
    assert len(captured) == 1
    payload = json.loads(captured[0].content)
    assert (
        payload["model"] == "qwen3-vl-plus"
        and payload["enable_thinking"] is False
        and payload["stream"] is False
    )
    assert payload["response_format"] == {"type": "json_object"}
    assert payload["messages"][1]["content"][0]["image_url"]["url"].startswith(
        "data:image/png;base64,"
    )
    # Neutral captions must not discard original experimental conditions/notes.
    prompt = payload["messages"][0]["content"]
    assert "原图已有的图注、说明、实验条件必须逐字保留为邻近图片的text文字块" in prompt
    assert "alt始终使用“题干配图”或“选项A配图”等中性位置名称" in prompt
    assert "禁止再放四图合并图或重复任何选项图" in prompt
    assert '"stem":[{"type":"text","text":"原有题干文字"}]' in prompt
    assert "本文不提供虚构示例坐标" in prompt
    assert captured[0].headers["authorization"] == "Bearer synthetic-private-key"


@pytest.mark.parametrize("content", ["not JSON", '{"a":1,"a":2}', '{"value":NaN}', "[1,2]"])
def test_provider_rejects_invalid_model_json(settings, content):
    def handle(_):
        return httpx.Response(
            200, json={"choices": [{"finish_reason": "stop", "message": {"content": content}}]}
        )

    provider = QwenProvider(
        replace(settings, ai_api_key="private-key"), transport=httpx.MockTransport(handle)
    )
    with pytest.raises(ApiError, match="RECOGNITION_INVALID_RESULT"):
        provider.recognize(b"x", "image/png")


@pytest.mark.parametrize("status", [401, 403, 429, 500, 503])
def test_provider_error_does_not_retry_or_expose_remote_body(settings, status):
    requests = []

    def handle(request):
        requests.append(request)
        return httpx.Response(status, text="remote-secret-key-and-private-provider-diagnostics")

    provider = QwenProvider(
        replace(settings, ai_api_key="private-key"), transport=httpx.MockTransport(handle)
    )
    with pytest.raises(ApiError) as error:
        provider.recognize(b"x", "image/png")
    assert error.value.code == "DEPENDENCY_UNAVAILABLE" and len(requests) == 1
    assert "remote-secret" not in str(error.value.body("trace"))


def test_provider_rejects_truncated_output(settings):
    def handle(_):
        return httpx.Response(
            200,
            json={"choices": [{"finish_reason": "length", "message": {"content": '{"value":1}'}}]},
        )

    provider = QwenProvider(
        replace(settings, ai_api_key="private-key"), transport=httpx.MockTransport(handle)
    )
    with pytest.raises(ApiError, match="RECOGNITION_INVALID_RESULT"):
        provider.recognize(b"x", "image/png")


def test_provider_timeout_is_explicit_without_retry(settings):
    calls = []

    def handle(request):
        calls.append(request)
        raise httpx.ReadTimeout("remote-secret")

    provider = QwenProvider(
        replace(settings, ai_api_key="private-key"), transport=httpx.MockTransport(handle)
    )
    with pytest.raises(ApiError, match="DEPENDENCY_UNAVAILABLE"):
        provider.recognize(b"x", "image/png")
    assert len(calls) == 1


def test_knowledge_protocol_separates_printed_text_from_image_observations(settings):
    captured = []

    def handle(request):
        captured.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "choices": [{"finish_reason": "stop", "message": {"content": '{"suggestions":[]}'}}]
            },
        )

    provider = QwenProvider(
        replace(settings, ai_api_key="synthetic-private-key"), transport=httpx.MockTransport(handle)
    )
    observations = [{"id": "obs-1", "location": "option:C", "text": "镜片中央较厚、边缘较薄"}]
    candidate = {"pointId": "existing-point", "name": "镜片形状"}
    assert provider.match("哪种镜片适合放大？", [candidate], visual_observations=observations) == {
        "suggestions": []
    }
    message = json.loads(captured[0]["messages"][1]["content"])
    assert message == {
        "questionText": "哪种镜片适合放大？",
        "visualObservations": observations,
        "evidenceAnchors": [],
        "candidates": [candidate],
    }
    assert "镜片中央较厚" not in message["questionText"]
    provider.match("无配图题目", [candidate])
    assert json.loads(captured[1]["messages"][1]["content"])["visualObservations"] == []


def test_knowledge_protocol_uses_authoritative_evidence_anchor_ids(settings):
    captured = []

    def handle(request):
        captured.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": '{"suggestions":[{"pointId":"existing-point","reason":"图形观察待教师核对","evidenceId":"visual-1"}]}'
                        },
                    }
                ]
            },
        )

    provider = QwenProvider(
        replace(settings, ai_api_key="synthetic-private-key"), transport=httpx.MockTransport(handle)
    )
    anchors = [
        {"id": "text-1", "source": "printed_text", "text": "选择放大镜镜片"},
        {
            "id": "visual-1",
            "source": "visual_observation",
            "text": "镜片中央厚、边缘薄",
            "observationId": "obs-1",
        },
    ]
    serialized_before = json.dumps(anchors, ensure_ascii=False)
    response = provider.match(
        "选择放大镜镜片",
        [{"pointId": "existing-point", "name": "镜片形状"}],
        evidence_anchors=anchors,
    )
    message = json.loads(captured[0]["messages"][1]["content"])
    assert message["evidenceAnchors"] == anchors
    assert json.dumps(anchors, ensure_ascii=False) == serialized_before
    assert response["suggestions"][0]["evidenceId"] == "visual-1"
    prompt = captured[0]["messages"][0]["content"]
    assert "你不要重新抄写证据、不要重标依据来源" in prompt
    assert "候选知识点的名称、description、boundary是目录解释，不能当作题目原文或图片观察" in prompt
