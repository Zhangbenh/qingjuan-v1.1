"""Model-only canvas coordinates round-trip to immutable original screenshot pixels."""

import base64
import copy
import json
from io import BytesIO
from types import SimpleNamespace

import httpx
import pytest
from PIL import Image, ImageDraw
from pydantic import ValidationError

from app.modules.question_recognitions.model_image import (
    prepare_model_image,
    restore_source_coordinates,
)
from app.modules.question_recognitions.provider import QwenProvider
from app.modules.question_recognitions.schemas import VisionResult
from app.modules.question_recognitions.storage import crop_bytes


def source_bytes(size=(809, 159)):
    source = Image.new("RGB", size, "white")
    if size == (809, 159):
        ImageDraw.Draw(source).ellipse((244, 35, 260, 110), fill=(190, 230, 238))
    output = BytesIO()
    source.save(output, "PNG")
    return output.getvalue()


def output(box):
    return {
        "singleQuestion": True,
        "coordinateSystem": "normalized_1000",
        "question": {"stem": [{"type": "image", "bbox": box, "alt": "题干配图"}]},
    }


def test_wide_source_letterbox_and_inverse_mapping_preserve_actual_lens_crop():
    original = source_bytes()
    prepared, mime, geometry = prepare_model_image(original, "image/png")
    assert mime == "image/png"
    assert geometry["contentBox"] == [0, 332, 1200, 568]
    assert geometry["sourceWidth"] == 809 and geometry["sourceHeight"] == 159
    with Image.open(BytesIO(prepared)) as canvas:
        assert canvas.size == (1200, 900)
        assert canvas.getpixel((100, 100)) == (255, 255, 255)
    # Thousand-coordinate rounding of original pixel frame[239,30,266,116]
    # after scaling and letterboxing, not a made-up supplier success response.
    raw = output([295, 419, 329, 560])
    before = copy.deepcopy(raw)
    restored = restore_source_coordinates(raw, geometry)
    assert raw == before and source_bytes() == original
    assert restored["providerMetadata"]["originalResult"] == before
    assert restored["providerMetadata"]["geometry"] == geometry
    assert restored["coordinateSystem"] == "normalized_1"
    result = VisionResult.model_validate(restored)
    with Image.open(BytesIO(crop_bytes(original, result.question.stem[0].bbox))) as crop:
        assert crop.size == (27, 86)
        assert crop.getpixel((13, 35)) == (190, 230, 238)


def test_normal_aspect_ratio_does_not_change_bytes_or_output():
    original = source_bytes((800, 600))
    prepared, mime, geometry = prepare_model_image(original, "image/png")
    assert prepared is original and mime == "image/png" and geometry is None
    raw = output([100, 100, 200, 200])
    assert restore_source_coordinates(raw, geometry) is raw


def test_unsupported_layout_keeps_its_actionable_reason_without_unneeded_coordinates():
    _, _, geometry = prepare_model_image(source_bytes(), "image/png")
    raw = {"singleQuestion": False, "unsupportedReason": "包含多道独立题，请先裁切"}
    restored = restore_source_coordinates(raw, geometry)
    result = VisionResult.model_validate(restored)
    assert result.singleQuestion is False
    assert result.unsupportedReason == raw["unsupportedReason"]
    assert restored["providerMetadata"]["originalResult"] == raw


def test_tall_source_has_exact_reversible_portrait_geometry():
    _, _, geometry = prepare_model_image(source_bytes((150, 900)), "image/png")
    assert geometry["canvasWidth"] == 900 and geometry["canvasHeight"] == 1200
    assert geometry["contentBox"] == [350, 0, 550, 1200]
    restored = restore_source_coordinates(output([400, 0, 600, 1000]), geometry)
    assert restored["providerMetadata"]["paddingClippedBlocks"] == 0
    assert restored["question"]["stem"][0]["bbox"] == [0.05, 0.0, 0.95, 1.0]


def test_only_artificial_padding_can_be_intersected_without_guessing_foreground():
    _, _, geometry = prepare_model_image(source_bytes(), "image/png")
    restored = restore_source_coordinates(output([100, 100, 900, 900]), geometry)
    assert restored["question"]["stem"][0]["bbox"] == [0.1, 0.0, 0.9, 1.0]
    assert restored["providerMetadata"]["paddingClippedBlocks"] == 1
    # A box wholly in the added white area is not allowed to become an empty
    # crop or to be moved onto the closest actual picture.
    outside = restore_source_coordinates(output([100, 100, 900, 200]), geometry)
    with pytest.raises(ValidationError):
        VisionResult.model_validate(outside)


@pytest.mark.parametrize(
    "box", [[100.5, 400, 200, 500], [True, 400, 200, 500], [100, 400, 200], [-1, 400, 200, 500]]
)
def test_padding_does_not_weaken_explicit_thousand_coordinate_validation(box):
    _, _, geometry = prepare_model_image(source_bytes(), "image/png")
    restored = restore_source_coordinates(output(box), geometry)
    with pytest.raises(ValidationError):
        VisionResult.model_validate(restored)


def test_provider_sends_canvas_but_returns_original_image_coordinates():
    settings = SimpleNamespace(
        recognition_enabled=True,
        ai_api_key="synthetic-key",
        ai_model="qwen3-vl-plus",
        provider_timeout=10,
        ai_base_url="https://example.invalid/v1",
    )
    captured = []
    raw = output([295, 419, 329, 560])

    def handle(request):
        captured.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps(raw)}, "finish_reason": "stop"}]},
        )

    provider = QwenProvider(settings, transport=httpx.MockTransport(handle))
    restored = provider.recognize(source_bytes(), "image/png")
    url = captured[0]["messages"][1]["content"][0]["image_url"]["url"]
    with Image.open(BytesIO(base64.b64decode(url.split(",", 1)[1]))) as canvas:
        assert canvas.size == (1200, 900)
    assert "整张画布" in captured[0]["messages"][1]["content"][1]["text"]
    assert restored["providerMetadata"]["originalResult"] == raw
    assert VisionResult.model_validate(restored).coordinateSystem == "normalized_1"
