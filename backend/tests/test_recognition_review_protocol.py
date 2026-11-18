"""Read-only comparison and local correction protocol; no supplier or production data."""

import json
from copy import deepcopy
from dataclasses import replace
from io import BytesIO

import httpx
import pytest
from PIL import Image, ImageDraw

from app.errors import ApiError
from app.modules.question_recognitions.provider import QwenProvider
from app.modules.question_recognitions.regions import (
    annotate_regions,
    build_regions,
    current_image_panel,
)
from app.modules.question_recognitions.review import apply_corrections, validate_review


def picture():
    image = Image.new("RGB", (240, 120), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((80, 28, 155, 88), fill="#3b82b6")
    draw.line((10, 10, 220, 10), fill="black")
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def content():
    return {
        "questionType": "single",
        "subject": "科学",
        "stem": [
            {"type": "text", "text": "观察下图后选择。"},
            {"type": "image", "mediaId": "immutable-1", "alt": "题干配图"},
        ],
        "options": [
            {"id": "A", "content": [{"type": "text", "text": "甲"}]},
            {"id": "B", "content": [{"type": "text", "text": "乙"}]},
        ],
        "referenceAnswer": "A",
        "rubric": "",
        "blankCount": 0,
        "knowledgePointIds": [],
    }


def raw():
    return {
        "coordinateSystem": "normalized_1000",
        "question": {"stem": [{"type": "image", "bbox": [300, 200, 700, 800]}], "options": []},
    }


def issue(field="stem.0.text", code="TEXT_MISMATCH"):
    return {
        "code": code,
        "field": field,
        "regionIds": [],
        "message": "原图与保存文字有一处差异。",
        "severity": "blocking",
        "sourceText": "观察原图后选择。" if code.startswith("TEXT_") else None,
        "actualText": "观察下图后选择。" if code.startswith("TEXT_") else None,
    }


def test_regions_bind_current_media_and_offer_stable_fixed_candidates():
    source = picture()
    data = content()
    before = deepcopy(data)
    regions = build_regions(source, data, raw())
    figure = next(r for r in regions if r.get("field") == "stem.1")
    assert figure["bbox"] == [0.3, 0.2, 0.7, 0.8] and figure["mediaIds"] == ["immutable-1"]
    assert all("bbox" not in r for r in regions if r["kind"] == "text")
    candidates = [r for r in regions if r["kind"] == "candidate"]
    assert candidates
    assert any(r["bbox"][0] < 80 / 240 and r["bbox"][2] > 155 / 240 for r in candidates)
    assert len(regions) <= 60 and data == before
    assert regions == build_regions(source, data, raw())


def test_old_source_boxes_cannot_follow_replaced_or_moved_manual_picture():
    source = picture()
    original = content()
    regions = build_regions(source, original, raw())
    same = build_regions(source, original, None, known_regions=regions)
    assert next(r for r in same if r.get("field") == "stem.1")["bbox"] == [0.3, 0.2, 0.7, 0.8]
    changed = deepcopy(original)
    changed["stem"][1]["mediaId"] = "new-manual-id"
    later = build_regions(source, changed, raw(), known_regions=regions)
    assert "bbox" not in next(r for r in later if r.get("field") == "stem.1")
    moved = deepcopy(original)
    moved["options"][0]["content"].append(moved["stem"].pop())
    later = build_regions(source, moved, raw(), known_regions=regions)
    assert "bbox" not in next(r for r in later if r.get("field") == "options.A.content.1")
    no_proof = build_regions(source, original, raw(), known_regions=[])
    assert "bbox" not in next(r for r in no_proof if r.get("field") == "stem.1")


@pytest.mark.parametrize(
    "bad",
    [
        None,
        [],
        {"coordinateSystem": [], "question": {}},
        {"question": {"stem": None, "options": None}, "regions": None},
    ],
)
def test_malformed_legacy_diagnostics_do_not_create_coordinates(bad):
    regions = build_regions(picture(), content(), bad)
    assert "bbox" not in next(r for r in regions if r.get("field") == "stem.1")


def test_picture_bindings_not_lost_in_long_text_and_overlay_preserves_source():
    data = content()
    data["stem"] = [{"type": "text", "text": str(i)} for i in range(200)] + data["stem"][1:]
    source = picture()
    before = bytes(source)
    regions = build_regions(source, data, raw())
    assert any(r.get("field") == "stem.200" for r in regions) and len(regions) <= 60
    overlay = annotate_regions(source, regions)
    assert overlay and source == before
    with Image.open(BytesIO(overlay)) as image:
        assert image.format == "JPEG"


def test_review_empty_or_local_issue_is_valid_but_unknown_paths_and_ids_are_rejected():
    data = content()
    regions = build_regions(picture(), data, raw())
    assert validate_review({"issues": []}, data, regions) == []
    got = validate_review({"issues": [issue("stem.0")]}, data, regions)
    assert got[0]["field"] == "stem.0.text" and got[0]["state"] == "open"
    for change in [
        {"field": "defaultScore"},
        {"regionIds": ["invented"]},
        {"code": "UNKNOWN"},
        {"severity": "critical"},
        {"message": ""},
    ]:
        assert validate_review({"issues": [issue() | change]}, data, regions) is None
    assert validate_review({"issues": [issue(), issue()]}, data, regions) is None
    assert validate_review({"issues": [], "passed": True}, data, regions) is None
    assert validate_review({"issues": [issue()] * 31}, data, regions) is None


def test_text_difference_requires_exact_current_field_and_verbatim_source_evidence():
    data = content()
    regions = build_regions(picture(), data, raw())
    for change in [{"actualText": ""}, {"actualText": "模型虚构的当前文字"}, {"actualText": None}]:
        assert validate_review({"issues": [issue() | change]}, data, regions) is None
    assert validate_review({"issues": [issue() | {"sourceText": 1}]}, data, regions) is None
    old_protocol = issue()
    del old_protocol["sourceText"]
    assert validate_review({"issues": [old_protocol]}, data, regions) is None
    unknown = validate_review({"issues": [issue() | {"sourceText": None}]}, data, regions)
    assert unknown[0]["code"] == "EVIDENCE_UNCERTAIN" and unknown[0]["severity"] == "warning"


def test_identical_transcription_cannot_be_rewritten_for_scientific_wording_preferences():
    data = content()
    data["stem"][0]["text"] = "使用扁担挑物。"
    fake = issue() | {
        "sourceText": "使用扁担挑物。",
        "actualText": "使用扁担挑物。",
        "message": "将扁担改为挑担更科学；当前文字与原图一致。",
    }
    assert validate_review({"issues": [fake]}, data, []) == []


@pytest.mark.parametrize("prefix", ["（ ）17.", ") 17．", "第17题 "])
def test_only_known_source_label_cleanup_is_nonblocking(prefix):
    data = content()
    got = validate_review(
        {"issues": [issue() | {"sourceText": prefix + data["stem"][0]["text"]}]}, data, []
    )
    assert got[0]["code"] == "EVIDENCE_UNCERTAIN" and got[0]["severity"] == "warning"
    assert "规范化等价" in got[0]["message"]
    # Removing an actual condition is still a real discrepancy, even beside a label.
    got = validate_review(
        {"issues": [issue() | {"sourceText": prefix + "在室温条件下，观察下图后选择。"}]},
        data,
        [],
    )
    assert got[0]["code"] == "TEXT_MISMATCH" and got[0]["severity"] == "blocking"


def test_adjacent_caption_is_preserved_text_not_missing_image_pixels():
    data = content()
    data["stem"].append({"type": "text", "text": "显微镜操作照片"})
    caption = issue("stem.2.text", "CAPTION_MISMATCH") | {
        "sourceText": "题17图  显微镜操作照片",
        "actualText": "显微镜操作照片",
    }
    got = validate_review({"issues": [caption]}, data, [])
    assert got[0]["code"] == "EVIDENCE_UNCERTAIN" and got[0]["severity"] == "warning"
    image = caption | {"code": "IMAGE_TRUNCATED", "field": "stem.1"}
    got = validate_review({"issues": [image]}, data, [])
    assert got[0]["code"] == "EVIDENCE_UNCERTAIN" and "相邻文字完整保留" in got[0]["message"]
    # A real lost word cannot be hidden by general substring/whitespace filtering.
    caption["sourceText"] = "题17图 显微镜装片操作照片"
    got = validate_review({"issues": [caption]}, data, [])
    assert got[0]["code"] == "CAPTION_MISMATCH" and got[0]["severity"] == "blocking"
    differing_image_caption = image | {"sourceText": "题17图 显微镜装片操作照片"}
    got = validate_review({"issues": [differing_image_caption]}, data, [])
    assert got[0]["code"] == "OTHER" and got[0]["severity"] == "blocking"
    absent_image_caption = image | {"actualText": None}
    got = validate_review({"issues": [absent_image_caption]}, data, [])
    assert got[0]["code"] == "OTHER" and got[0]["severity"] == "blocking"
    assert validate_review({"issues": [image | {"actualText": ""}]}, data, []) is None
    data["stem"].insert(2, {"type": "text", "text": "另有实验条件"})
    assert validate_review({"issues": [image]}, data, []) is None


def test_actual_pixel_defects_stay_blocking_and_semantic_uncertainty_cannot_autorewrite():
    data = content()
    got = validate_review({"issues": [issue("stem.1", "IMAGE_TRUNCATED")]}, data, [])
    assert got[0]["code"] == "IMAGE_TRUNCATED" and got[0]["severity"] == "blocking"
    dispute = issue("stem.0.text", "EVIDENCE_UNCERTAIN")
    got = validate_review({"issues": [dispute]}, data, [])
    assert got[0]["severity"] == "warning"
    assert validate_review({"issues": [issue("stem.0.text", "ANSWER_MISMATCH")]}, data, []) is None


def test_correction_changes_only_authorized_fields_without_mutating_original():
    data = content()
    before = deepcopy(data)
    regions = build_regions(picture(), data, raw())
    got = apply_corrections(
        data,
        {"edits": [{"field": "stem.0.text", "newText": "校正后的题干。"}]},
        regions,
        issues=[issue() | {"sourceText": "校正后的题干。"}],
    )
    assert got[0]["stem"][0]["text"] == "校正后的题干。" and got[2] == ["stem.0.text"]
    assert got[0]["options"] == data["options"] and data == before
    assert (
        apply_corrections(
            data,
            {"edits": [{"field": "referenceAnswer", "newReferenceAnswer": "B"}]},
            regions,
            issues=[issue()],
        )
        is None
    )


def test_text_patch_must_use_this_review_source_text_instead_of_new_wording():
    data = content()
    evidence = issue() | {"sourceText": "观察原图后选择。"}
    accepted = apply_corrections(
        data,
        {"edits": [{"field": "stem.0.text", "newText": evidence["sourceText"]}]},
        [],
        issues=[evidence],
    )
    assert accepted[0]["stem"][0]["text"] == evidence["sourceText"]
    for proof, text in [
        (evidence, "观察照片并分析实验结论。"),
        (evidence | {"sourceText": None}, "观察原图后选择。"),
        (evidence | {"actualText": "伪造的当前内容"}, "观察原图后选择。"),
        (evidence | {"code": "EVIDENCE_UNCERTAIN"}, "观察原图后选择。"),
    ]:
        assert (
            apply_corrections(
                data, {"edits": [{"field": "stem.0.text", "newText": text}]}, [], issues=[proof]
            )
            is None
        )
    numbered = evidence | {"sourceText": "（ ）17.观察原图后选择。"}
    assert (
        apply_corrections(
            data,
            {"edits": [{"field": "stem.0.text", "newText": "观察原图后选择。"}]},
            [],
            issues=[numbered],
        )[0]["stem"][0]["text"]
        == "观察原图后选择。"
    )
    # A reference answer is an inference, not a verbatim source-text replacement.
    assert (
        apply_corrections(
            data,
            {"edits": [{"field": "referenceAnswer", "newReferenceAnswer": "B"}]},
            [],
            issues=[issue("referenceAnswer", "ANSWER_MISMATCH")],
        )[0]["referenceAnswer"]
        == "B"
    )
    assert (
        apply_corrections(
            data,
            {"edits": [{"field": "stem.0.text", "newText": "越权"}]},
            [],
            issues=[issue("content")],
        )
        is None
    )


@pytest.mark.parametrize(
    "edits",
    [
        [{"field": "status", "newText": "active"}],
        [{"field": "stem.0.text", "newText": "甲"}, {"field": "stem.0", "newText": "乙"}],
        [{"field": "stem.0.text", "newText": "甲", "bbox": [0, 0, 1, 1]}],
        [{"field": "stem.1", "regionId": "made-up"}],
        [{"field": "stem.1", "regionId": "made-up", "bbox": [0, 0, 1, 1]}],
        [{"field": "referenceAnswer", "newReferenceAnswer": "Z"}],
    ],
)
def test_correction_invalid_extra_or_repeated_fields_are_atomic(edits):
    data = content()
    before = deepcopy(data)
    regions = build_regions(picture(), data, raw())
    assert apply_corrections(data, {"edits": edits}, regions) is None and data == before


def test_image_correction_selects_existing_candidate_without_free_coordinates():
    data = content()
    regions = build_regions(picture(), data, raw())
    candidate = next(r for r in regions if r["kind"] == "candidate")
    got = apply_corrections(
        data,
        {"edits": [{"field": "stem.1", "regionId": candidate["id"]}]},
        regions,
        issues=[issue("stem.1", "IMAGE_TRUNCATED")],
    )
    assert got[0] == data and got[1][0]["bbox"] == candidate["bbox"] and got[2] == ["stem.1"]
    assert got[1][0]["location"] == "stem" and got[1][0]["blockIndex"] == 1
    own = next(r for r in regions if r.get("field") == "stem.1")
    assert apply_corrections(
        data, {"edits": [{"field": "stem.1", "regionId": own["id"]}]}, regions
    ) == (data, [], [])


def test_review_and_correction_provider_have_source_overlay_no_prior_reason_and_one_request(
    settings,
):
    captured = []

    def respond(request):
        captured.append(request)
        body = {"issues": []} if len(captured) == 1 else {"edits": []}
        return httpx.Response(
            200,
            json={"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(body)}}]},
        )

    provider = QwenProvider(
        replace(settings, ai_api_key="synthetic-secret"), transport=httpx.MockTransport(respond)
    )
    data = content()
    regions = build_regions(picture(), data, raw())
    assert provider.review(
        picture(),
        "image/png",
        data,
        regions,
        [],
        [
            {
                "pointId": "one",
                "name": "点",
                "reason": "first verdict confirmation",
                "confidence": 1,
                "evidence": "原文",
            }
        ],
        timeout_seconds=2,
        current_images={"immutable-1": picture()},
    ) == {"issues": []}
    assert provider.correct(
        picture(),
        "image/png",
        data,
        [issue()],
        regions,
        timeout_seconds=3,
        current_images={"immutable-1": picture()},
    ) == {"edits": []}
    assert len(captured) == 2
    first = json.loads(captured[0].content)
    parts = first["messages"][1]["content"]
    assert len([p for p in parts if p["type"] == "image_url"]) == 3
    body = json.loads(parts[-1]["text"])
    assert body["question"] == data and body["regions"][0]["displayId"] == "R1"
    assert (
        "reason" not in body["knowledgeEvidence"][0]
        and "confidence" not in body["knowledgeEvidence"][0]
    )
    assert (
        captured[0].extensions["timeout"]["read"] == 2
        and captured[1].extensions["timeout"]["read"] == 3
    )
    assert "不生成坐标" in first["messages"][0]["content"]


@pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf"), True])
def test_invalid_explicit_budget_never_calls_supplier(settings, timeout):
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(500)

    provider = QwenProvider(
        replace(settings, ai_api_key="synthetic-secret"), transport=httpx.MockTransport(respond)
    )
    with pytest.raises(ApiError):
        provider.review(
            b"opaque",
            "image/png",
            content(),
            [],
            timeout_seconds=timeout,
            current_images={"immutable-1": picture()},
        )
    assert calls == []


def test_current_image_panel_deduplicates_references_and_ignores_unused_files():
    data = content()
    data["options"][0]["content"].append(deepcopy(data["stem"][1]))
    panel, metadata = current_image_panel(
        data, {"immutable-1": picture(), "unrelated-private-file": b"never send"}
    )
    assert panel and metadata == [
        {"displayId": "M1", "mediaId": "immutable-1", "fields": ["stem.1", "options.A.content.1"]}
    ]
    with Image.open(BytesIO(panel)) as image:
        assert image.height == 270


@pytest.mark.parametrize("images", [None, {}, {"immutable-1": b"not-an-image"}])
def test_missing_actual_pixels_fail_before_cloud_review(settings, images):
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(200, json={})

    provider = QwenProvider(
        replace(settings, ai_api_key="synthetic-secret"), transport=httpx.MockTransport(respond)
    )
    with pytest.raises(ApiError) as error:
        provider.review(picture(), "image/png", content(), [], current_images=images)
    assert error.value.code == "DEPENDENCY_UNAVAILABLE" and calls == []
