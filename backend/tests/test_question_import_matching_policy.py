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
    PROMPT,
    PROMPT_VERSION,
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


def image_focus_candidates():
    ids = (
        "aa42c183-833e-58c0-a2f7-3fd3804cb4fe",
        "7182b8a5-6e7c-58ea-9975-eb3a99e4221c",
        "9011e424-f747-52fa-aac7-2e7543f5dac6",
        "4870772a-854e-52e7-aa17-6fc980f88310",
        "49957748-43d3-5760-85a8-46a31c63c894",
    )
    return [
        candidate(index) | {"knowledgePointId": identifier} for index, identifier in enumerate(ids)
    ] + [candidate(len(ids))]


def output(count, *, wire=False):
    return {
        "suggestions": [
            {
                "knowledgePointId": f"P{index + 1:03}"
                if wire
                else candidate(index)["knowledgePointId"],
                "reason": "该概念是解答题目所必需的。",
                "evidence": "题目直接要求比较研究对象的变化。",
            }
            for index in range(count)
        ],
        "warnings": [],
    }


def text_question():
    return {
        "subject": "科学",
        "questionType": "single",
        "blankCount": 0,
        "stem": [{"type": "text", "text": "改变弹簧的长度，观察和比较拉力大小。"}],
        "options": [
            {"id": "A", "content": [{"type": "text", "text": "拉得越长，拉力越大。"}]},
            {"id": "B", "content": [{"type": "text", "text": "拉力方向始终不变。"}]},
        ],
        "referenceAnswer": "A",
        "rubric": "依据弹簧伸长量比较拉力。",
    }


def provider_for(handler, *, model="qwen3.7-plus"):
    return MatchingProvider(
        Settings(db_dsn="", matching_api_key="test-only", matching_model=model),
        transport=httpx.MockTransport(handler),
    )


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
        response = output(1, wire=True)
        response["suggestions"][0]["evidence"] = "S1|观察和比较拉力大小"
        return completed_response(response)

    question = text_question()
    question["stem"].append({"type": "image", "mediaId": "diagram", "alt": "实验图"})
    result = provider_for(transport).match(
        question, [candidate(0)], [{"mediaId": "diagram", "fields": ["stem.1"], "data": data}]
    )
    assert result["suggestions"][0]["autoFillEligible"] is False
    assert result["warnings"]
    assert len(captured) == result["usage"]["callCount"] == 1
    prefix, encoded = captured[0].split(",", 1)
    assert prefix == "data:image/jpeg;base64"
    with Image.open(BytesIO(b64decode(encoded))) as jpeg:
        assert jpeg.format == "JPEG" and jpeg.mode == "RGB"
        expected_background = opaque_color if mode == "RGB" else (255, 255, 255)
        assert jpeg.getpixel((4, 4)) == pytest.approx(expected_background, abs=5)
        assert jpeg.getpixel((32, 32)) == pytest.approx((0, 0, 0), abs=5)


def test_same_diagram_with_different_question_sends_image_focus_and_known_boundaries():
    candidates = image_focus_candidates()
    original = copy.deepcopy(candidates)
    stems = [
        "图中哪个部件把光能转化为电能供给电动机？",
        "要让小车适应坑洼的月面，应优先调整哪一个部件的结构？",
    ]
    questions = [
        text_question()
        | {
            "options": [
                {"id": "A", "content": [{"type": "text", "text": "P指向的太阳能板"}]},
                {"id": "B", "content": [{"type": "text", "text": "Q指向的车轮"}]},
            ],
            "referenceAnswer": answer,
            "rubric": "",
        }
        for answer in ("A", "B")
    ]
    with Image.new("RGB", (16, 16), "white") as picture, BytesIO() as buffer:
        picture.save(buffer, format="PNG")
        images = [{"mediaId": "diagram", "fields": ["stem.1"], "data": buffer.getvalue()}]
    for prompt_question, stem in zip(questions, stems, strict=True):
        prompt_question["stem"] = [
            {"type": "text", "text": stem},
            {"type": "image", "mediaId": "diagram", "alt": "小车示意图"},
        ]
    requests = []

    def transport(request):
        body = json.loads(request.content)
        requests.append(body)
        index = len(requests) - 1
        response = output(1, wire=True)
        response["suggestions"][0].update(
            knowledgePointId=("P002", "P001")[index], evidence=f"S1|{stems[index]}"
        )
        return completed_response(response)

    provider = provider_for(transport)
    results = [provider.match(prompt_question, candidates, images) for prompt_question in questions]
    assert PROMPT_VERSION == "zip-v3-knowledge-4"
    assert candidates == original
    image_parts = []
    for body, stem, result, expected in zip(
        requests, stems, results, (candidates[1], candidates[0]), strict=True
    ):
        system, user = body["messages"]
        assert all(word in system["content"] for word in ("图上事实", "直接考查", "解题方法"))
        parts = user["content"]
        payload = json.loads(parts[0]["text"])
        assert payload["question"]["stem"][0]["text"] == stem
        assert payload["question"]["stem"][1]["mediaId"] == "diagram"
        assert "stem.1" in parts[1]["text"]
        image_parts.append(parts[2])
        sent = payload["candidates"]
        assert [item["knowledgePointId"] for item in sent] == [
            f"P{index:03}" for index in range(1, len(candidates) + 1)
        ]
        assert all(item.get("matchingBoundary") for item in sent[:-1])
        assert "matchingBoundary" not in sent[-1]
        assert result["suggestions"][0]["knowledgePointId"] == expected["knowledgePointId"]
        assert result["suggestions"][0]["autoFillEligible"] is False
        assert any("配图" in warning for warning in result["warnings"])
    assert image_parts[0] == image_parts[1]


def test_text_with_known_points_keeps_plain_prompt_candidate_shape_and_prefill():
    candidates = image_focus_candidates()

    def transport(request):
        body = json.loads(request.content)
        system, user = body["messages"]
        assert system["content"] == PROMPT
        assert len(user["content"]) == 1
        payload = json.loads(user["content"][0]["text"])
        assert payload["candidates"] == [
            item | {"knowledgePointId": f"P{index:03}"}
            for index, item in enumerate(candidates, start=1)
        ]
        response = output(1, wire=True)
        response["suggestions"][0]["evidence"] = "S1|改变弹簧的长度"
        return completed_response(response)

    result = provider_for(transport).match(text_question(), candidates, [])
    assert result["suggestions"][0]["knowledgePointId"] == candidates[0]["knowledgePointId"]
    assert result["suggestions"][0]["autoFillEligible"] is True
    assert result["warnings"] == []


@pytest.mark.parametrize("model", ["qwen3.7-plus", "qwen3.7-plus-2026-05-26", "qwen3-vl-plus"])
def test_wire_candidates_use_short_ids_and_map_back_to_real_points(model):
    candidates = [candidate(7), candidate(2)]

    def transport(request):
        body = json.loads(request.content)
        payload = json.loads(body["messages"][1]["content"][0]["text"])
        candidates_sent = payload["candidates"]
        ids = [row["knowledgePointId"] for row in candidates_sent]
        assert ids == ["P001", "P002"]
        assert [row["path"] for row in candidates_sent] == [row["path"] for row in candidates]
        assert all(
            point["knowledgePointId"] not in request.content.decode() for point in candidates
        )
        response_format = body["response_format"]
        if model.startswith("qwen3.7-plus"):
            schema = response_format["json_schema"]["schema"]
            suggestion_schema = schema["properties"]["suggestions"]["items"]
            assert response_format["type"] == "json_schema"
            assert suggestion_schema["properties"]["knowledgePointId"]["enum"] == ids
        else:
            assert response_format["type"] == "json_object"
        response = output(2, wire=True)
        response["suggestions"][0]["evidence"] = "S1|改变弹簧的长度"
        response["suggestions"][1]["evidence"] = "OA1|拉得越长，拉力越大。"
        return completed_response(response)

    suggestions = provider_for(transport, model=model).match(text_question(), candidates, [])[
        "suggestions"
    ]
    assert [row["knowledgePointId"] for row in suggestions] == [
        row["knowledgePointId"] for row in candidates
    ]
    assert [row["autoFillEligible"] for row in suggestions] == [True, True]


@pytest.mark.parametrize(
    ("basis", "warnings", "eligible"),
    [
        ("S1|改变弹簧的长度", [], True),
        ("OA1|拉得越长，拉力越大。", [], True),
        ("R1|依据弹簧伸长量比较拉力", [], True),
        ("S1|改变弹簧的长度", ["两个相邻考点都可能解释题意。"], False),
        ("S1|改变弹簧的颜色", [], False),
        ("OB1|拉力方向始终不变。", [], False),
        ("证据只是模型的概括。", [], False),
    ],
)
def test_only_grounded_text_evidence_without_uncertainty_can_prefill(basis, warnings, eligible):
    def transport(_):
        response = output(1, wire=True)
        response["warnings"] = warnings
        response["suggestions"][0]["evidence"] = basis
        return completed_response(response)

    result = provider_for(transport).match(text_question(), [candidate(0)], [])
    assert result["suggestions"][0]["knowledgePointId"] == candidate(0)["knowledgePointId"]
    assert result["suggestions"][0]["autoFillEligible"] is eligible
    assert bool(result["warnings"]) is not eligible
    assert result["usage"]["callCount"] == 1


@pytest.mark.parametrize("ids", [["P999"], ["P001", "P001"], [candidate(0)["knowledgePointId"]]])
def test_wire_rejects_unknown_duplicate_and_raw_database_ids(ids):
    calls = []

    def transport(request):
        calls.append(request)
        response = output(len(ids), wire=True)
        for item, identifier in zip(response["suggestions"], ids, strict=True):
            item["knowledgePointId"] = identifier
        return completed_response(response)

    with pytest.raises(MatchingFailure) as caught:
        provider_for(transport).match(text_question(), [candidate(0), candidate(1)], [])
    assert caught.value.code == "MATCHING_INVALID_RESULT"
    assert len(calls) == caught.value.calls == 2


def test_text_shortlist_retains_matching_point_beyond_first_twenty_four():
    candidates = [candidate(index) for index in range(30)]
    target = candidates[-1]
    target["path"][-1] = "弹簧伸长量与拉力"
    target["description"] = "改变弹簧的长度，观察和比较拉力大小。"

    def transport(request):
        body = json.loads(request.content)
        payload = json.loads(body["messages"][1]["content"][0]["text"])
        selected = payload["candidates"]
        assert len(selected) == 24
        identifier = next(
            row["knowledgePointId"] for row in selected if row["path"] == target["path"]
        )
        response = output(1, wire=True)
        response["suggestions"][0].update(knowledgePointId=identifier, evidence="S1|改变弹簧的长度")
        return completed_response(response)

    result = provider_for(transport).match(text_question(), candidates, [])
    assert result["suggestions"][0]["knowledgePointId"] == target["knowledgePointId"]
    assert result["suggestions"][0]["autoFillEligible"] is True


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
        return completed_response(output(4 if len(calls) == 1 else 1, wire=True))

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
        return completed_response(output(4, wire=True))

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


def test_new_prefill_flags_reach_both_reader_endpoints_without_saving_links(client, app, database):
    database.require_disposable()
    login(client)
    document, assets = v3(kinds=("single", "single", "single"))
    stems = ["纯文字题，比较弹簧长度与拉力。", "同一条件可能对应两个考点。", "观察图中的现象。"]
    for index, source in enumerate(document["questions"]):
        content = source["request"]["content"]
        content["stem"][0]["text"] = stems[index]
        if index != 2:
            content["stem"] = content["stem"][:1]
            for option in content["options"]:
                option["content"] = [
                    block for block in option["content"] if block["type"] == "text"
                ]
    current = job(client, document, assets)

    def transport(request):
        parts = json.loads(request.content)["messages"][1]["content"]
        stem = json.loads(parts[0]["text"])["question"]["stem"][0]["text"]
        response = output(1, wire=True)
        response["suggestions"][0]["evidence"] = f"S1|{stem}"
        if stem == stems[1]:
            response["warnings"] = ["两个相邻考点都可能解释题意。"]
        return completed_response(response)

    service = matching_service(app, provider=provider_for(transport))
    for _ in stems:
        assert service.run_once() == 1
    matched = assert_payload(
        client.get(API + "/teacher/question-import-jobs/" + current["id"]),
        "QuestionImportJobDetail",
    )
    items = sorted(matched["items"], key=lambda item: item["importKey"])
    assert matched["matchedCount"] == 3
    assert [item["suggestions"][0]["autoFillEligible"] for item in items] == [True, False, False]
    assert [bool(item["warnings"]) for item in items] == [False, True, True]
    for item in items:
        detail = assert_payload(
            client.get(API + "/teacher/questions/" + item["questionId"]), "DraftQuestionDetail"
        )
        assert detail["importMatching"]["suggestions"] == item["suggestions"]
        assert detail["content"]["knowledgePointIds"] == []
    assert (
        snapshot_rows(database, "SELECT count(*) AS n FROM public.question_knowledge_links")[0]["n"]
        == 0
    )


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
