"""Sparse new AI output, with legacy and teacher choices preserved in isolation."""

import copy
import json
from base64 import b64decode
from dataclasses import replace
from io import BytesIO

import httpx
import pytest
from PIL import Image, features
from psycopg.types.json import Jsonb

from app.config import Settings
from app.modules.question_import_jobs.provider import (
    MAX_AI_KNOWLEDGE_POINTS,
    MatchingFailure,
    MatchingProvider,
    checked_result,
)

from .knowledge_support import kid
from .roster_support import request_write, snapshot_rows
from .test_foundation_api import API, login
from .test_question_import_jobs import (
    job,
    matching_service,
    question,
    save,
    upload,
    v3,
)
from .test_question_import_matching_contract import assert_payload


def candidate(index):
    return {
        "knowledgePointId": str(kid(f"sparse-policy-{index}")),
        "path": ["五年级上册", "验证单元", "第1课验证课", f"验证知识点{index}"],
        "description": "只有直接决定答案时才选择。",
        "boundary": "背景或干扰选项涉及的概念不属于本点考查。",
        "contentScope": "textbook",
    }


def output(count):
    return {
        "suggestions": [
            {
                "knowledgePointId": candidate(index)["knowledgePointId"],
                "reason": "该概念是解答题目所必需的。",
                "evidence": "题目直接要求比较研究对象的变化。",
            }
            for index in range(count)
        ],
        "warnings": [],
    }


def completed_response(value):
    return httpx.Response(
        200,
        json={
            "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(value)}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5},
        },
    )


@pytest.mark.parametrize(
    ("mode", "image_format"),
    [("RGBA", "PNG"), ("P", "PNG"), ("RGBA", "WEBP"), ("RGB", "PNG")],
)
def test_provider_sends_readable_diagram_as_jpeg(mode, image_format):
    if image_format == "WEBP" and not features.check("webp"):
        pytest.skip("Pillow was built without WebP support")

    opaque_color = (40, 100, 160)
    backgrounds = {"RGBA": (0, 0, 0, 0), "P": 0, "RGB": opaque_color}
    ink = {"RGBA": (0, 0, 0, 255), "P": 1, "RGB": (0, 0, 0)}
    with Image.new(mode, (64, 64), backgrounds[mode]) as source, BytesIO() as buffer:
        if mode == "P":
            source.putpalette([0, 0, 0] * 256)
            source.info["transparency"] = 0
        source.paste(ink[mode], (8, 24, 56, 40))
        options = {"lossless": True} if image_format == "WEBP" else {}
        source.save(buffer, format=image_format, **options)
        data = buffer.getvalue()

    captured = []

    def transport(request):
        parts = json.loads(request.content)["messages"][1]["content"]
        captured.extend(part["image_url"]["url"] for part in parts if part["type"] == "image_url")
        return completed_response(output(1))

    provider = MatchingProvider(
        Settings(db_dsn="", matching_api_key="test-only"),
        transport=httpx.MockTransport(transport),
    )
    result = provider.match(
        {}, [candidate(0)], [{"mediaId": "diagram", "fields": ["stem.0"], "data": data}]
    )
    assert len(captured) == result["usage"]["callCount"] == 1
    prefix, encoded = captured[0].split(",", 1)
    assert prefix == "data:image/jpeg;base64"
    with Image.open(BytesIO(b64decode(encoded))) as jpeg:
        assert jpeg.format == "JPEG" and jpeg.mode == "RGB"
        expected_background = opaque_color if mode == "RGB" else (255, 255, 255)
        assert jpeg.getpixel((4, 4)) == pytest.approx(expected_background, abs=5)
        assert jpeg.getpixel((32, 32)) == pytest.approx((0, 0, 0), abs=5)


@pytest.mark.parametrize("count", [0, 1, 2, 3])
def test_new_ai_result_accepts_zero_through_three_without_padding(count):
    result = checked_result(output(count), [candidate(index) for index in range(4)])
    assert MAX_AI_KNOWLEDGE_POINTS == 3
    assert len(result["suggestions"]) == count
    assert [item["knowledgePointId"] for item in result["suggestions"]] == [
        candidate(index)["knowledgePointId"] for index in range(count)
    ]
    if count == 0:
        assert result["warnings"]


@pytest.mark.parametrize("count", [4, 5, 20, 21])
def test_new_ai_result_rejects_excess_instead_of_silently_taking_first_three(count):
    with pytest.raises(ValueError):
        checked_result(output(count), [candidate(index) for index in range(count)])


def test_excess_result_gets_one_bounded_correction_and_keeps_real_usage(settings):
    calls = []

    def transport(request):
        calls.append(json.loads(request.content))
        return completed_response(output(4 if len(calls) == 1 else 1))

    provider = MatchingProvider(
        replace(settings, matching_api_key="test-only-not-a-secret"),
        transport=httpx.MockTransport(transport),
    )
    result = provider.match({}, [candidate(index) for index in range(4)], [])
    assert len(calls) == result["usage"]["callCount"] == 2
    assert result["usage"]["total_tokens"] == 10
    assert len(result["suggestions"]) == 1
    assert result["suggestions"][0]["knowledgePointId"] == candidate(0)["knowledgePointId"]
    assert len(calls[1]["messages"]) == 3


def test_repeated_excess_result_fails_after_two_calls_never_returns_truncated_points(settings):
    calls = []

    def transport(request):
        calls.append(request)
        return completed_response(output(4))

    provider = MatchingProvider(
        replace(settings, matching_api_key="test-only-not-a-secret"),
        transport=httpx.MockTransport(transport),
    )
    with pytest.raises(MatchingFailure) as caught:
        provider.match({}, [candidate(index) for index in range(4)], [])
    assert caught.value.code == "MATCHING_INVALID_RESULT"
    assert len(calls) == caught.value.calls == 2
    assert caught.value.usage["total_tokens"] == 10


def test_empty_real_adapter_result_leaves_original_draft_unlinked_and_confirm_blocked(
    client, app, database, settings
):
    database.require_disposable()
    login(client)
    document, assets = v3(kinds=("single",), images=False)
    current = job(client, document, assets)
    original = question(client, current["items"][0]["questionId"])
    provider = MatchingProvider(
        replace(settings, matching_api_key="test-only-not-a-secret"),
        transport=httpx.MockTransport(lambda _: completed_response(output(0))),
    )
    service = matching_service(app, provider=provider)
    assert service.run_once() == 1
    matched = client.get(API + "/teacher/question-import-jobs/" + current["id"]).json()
    assert matched["items"][0]["suggestions"] == []
    assert matched["items"][0]["warnings"]
    latest = question(client, original["id"])
    assert latest["status"] == "draft"
    assert latest["content"] == original["content"]
    assert latest["updatedAt"] == original["updatedAt"]
    assert latest["content"]["knowledgePointIds"] == []
    assert (
        snapshot_rows(database, "SELECT count(*) AS n FROM public.question_knowledge_links")[0]["n"]
        == 0
    )
    rejected = request_write(
        client,
        "PATCH",
        "/teacher/questions/" + original["id"] + "/status",
        {"status": "active", "expectedUpdatedAt": latest["updatedAt"]},
    )
    assert rejected.status_code == 422, rejected.text
    assert question(client, original["id"])["status"] == "draft"


def seed_points(database, records, count):
    database.require_disposable()
    values = [candidate(index) for index in range(count)]
    with database.connect() as conn:
        for value in values:
            conn.execute(
                """INSERT INTO public.knowledge_nodes
                   (id,node_type,parent_id,name,content_scope,description,boundary,source_refs,
                    created_by,updated_by)
                   VALUES(%s,'point',%s,%s,'textbook',%s,%s,'[]',%s,%s)""",
                (
                    value["knowledgePointId"],
                    kid("sciencelesson"),
                    value["path"][-1],
                    value["description"],
                    value["boundary"],
                    records["teacher_a"],
                    records["teacher_a"],
                ),
            )
    return values


@pytest.mark.parametrize("count", [4, 5, 20])
def test_legacy_large_suggestions_remain_readable_and_original_package_replays_unchanged(
    client, database, records, count
):
    values = seed_points(database, records, count)
    login(client)
    document, assets = v3(kinds=("single",), images=False)
    current = job(client, document, assets)
    original = question(client, current["items"][0]["questionId"])
    history = [
        {**item, "path": values[index]["path"]}
        for index, item in enumerate(output(count)["suggestions"])
    ]
    with database.connect() as conn:
        conn.execute(
            "UPDATE public.question_import_jobs SET prompt_version=%s,status='completed' WHERE id=%s",
            ("zip-v3-knowledge-1", current["id"]),
        )
        conn.execute(
            "UPDATE public.question_import_items SET status='matched',suggestions_json=%s WHERE id=%s",
            (Jsonb(history), current["items"][0]["id"]),
        )
    before = snapshot_rows(
        database,
        "SELECT * FROM public.question_import_items WHERE job_id=%s",
        (current["id"],),
    )
    batch = assert_payload(
        client.get(API + "/teacher/question-import-jobs/" + current["id"]),
        "QuestionImportJobDetail",
    )
    detail = assert_payload(
        client.get(API + "/teacher/questions/" + original["id"]), "DraftQuestionDetail"
    )
    assert batch["promptVersion"] == "zip-v3-knowledge-1"
    assert batch["items"][0]["suggestions"] == detail["importMatching"]["suggestions"] == history
    assert detail["content"] == original["content"]
    assert detail["updatedAt"] == original["updatedAt"]
    replay = assert_payload(upload(client, document, assets), "QuestionImportJobCreated")
    assert replay["replayed"] is True
    assert replay["createdQuestionCount"] == replay["createdMediaCount"] == 0
    assert replay["job"]["items"][0]["questionId"] == original["id"]
    assert replay["job"]["items"][0]["suggestions"] == history
    assert (
        snapshot_rows(
            database,
            "SELECT * FROM public.question_import_items WHERE job_id=%s",
            (current["id"],),
        )
        == before
    )


@pytest.mark.parametrize("count", [4, 20])
def test_teacher_manual_selection_keeps_original_capacity_and_question_identity(
    client, database, records, count
):
    points = seed_points(database, records, count)
    login(client)
    document, assets = v3(kinds=("single",), images=False)
    current = job(client, document, assets)
    original = question(client, current["items"][0]["questionId"])
    edited = copy.deepcopy(original)
    edited["content"]["knowledgePointIds"] = [point["knowledgePointId"] for point in points]
    saved = save(client, edited)
    assert saved.status_code == 200, saved.text
    approved = request_write(
        client,
        "PATCH",
        "/teacher/questions/" + original["id"] + "/status",
        {"status": "active", "expectedUpdatedAt": saved.json()["updatedAt"]},
    )
    assert approved.status_code == 200, approved.text
    result = approved.json()
    assert result["id"] == original["id"]
    assert set(result["content"]["knowledgePointIds"]) == {
        point["knowledgePointId"] for point in points
    }
    assert len(result["content"]["knowledgePointIds"]) == count
    for key, value in original["content"].items():
        if key not in {"knowledgePointIds", "knowledgeGroups", "knowledgeTags"}:
            assert result["content"][key] == value
    assert result["defaultScore"] == original["defaultScore"]
    reread = question(client, original["id"])
    assert reread["status"] == "active"
    assert len(reread["content"]["knowledgePointIds"]) == count
