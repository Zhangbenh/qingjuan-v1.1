"""Reversible model-only presentation for very wide or tall question screenshots.

The private source and all stored crop coordinates continue to refer to the
original normalized image. Padding is only a supplier input adaptation.
"""

import copy
import math
from decimal import Decimal
from io import BytesIO

from PIL import Image, UnidentifiedImageError


def prepare_model_image(image_bytes, mime_type):
    """Letterbox extreme aspect ratios without stretching, adding no annotations."""
    try:
        source = Image.open(BytesIO(image_bytes))
    except (UnidentifiedImageError, OSError):
        # The service validates actual images before this adapter. Keeping opaque
        # bytes unchanged also permits protocol tests using a mock image payload.
        return image_bytes, mime_type, None
    with source:
        width, height = source.size
        if width <= 3 * height and height <= 3 * width:
            return image_bytes, mime_type, None
        long_side = 1200 if max(width, height) <= 1200 else 1600
        if width > height:
            canvas_width, canvas_height = long_side, long_side * 3 // 4
        else:
            canvas_width, canvas_height = long_side * 3 // 4, long_side
        scale = min(canvas_width / width, canvas_height / height)
        content_width, content_height = max(1, round(width * scale)), max(1, round(height * scale))
        left, top = (canvas_width - content_width) // 2, (canvas_height - content_height) // 2
        content = source.convert("RGBA").resize(
            (content_width, content_height), Image.Resampling.LANCZOS
        )
        canvas = Image.new("RGB", (canvas_width, canvas_height), "white")
        canvas.paste(content, (left, top), content)
        output = BytesIO()
        canvas.save(output, format="PNG")
        geometry = {
            "version": 1,
            "sourceWidth": width,
            "sourceHeight": height,
            "canvasWidth": canvas_width,
            "canvasHeight": canvas_height,
            "contentBox": [left, top, left + content_width, top + content_height],
        }
        return output.getvalue(), "image/png", geometry


def _picture_blocks(result):
    regions = result.get("regions")
    if isinstance(regions, list):
        yield from (region for region in regions if isinstance(region, dict))
    question = result.get("question")
    if not isinstance(question, dict):
        return
    groups = [question.get("stem")]
    options = question.get("options")
    if isinstance(options, list):
        groups.extend(option.get("content") for option in options if isinstance(option, dict))
    for group in groups:
        if isinstance(group, list):
            yield from (
                block for block in group if isinstance(block, dict) and block.get("type") == "image"
            )


def restore_source_coordinates(result, geometry):
    """Undo the declared canvas transform; retain untouched supplier JSON for review.

    Only artificial padding may be removed by intersection. A box wholly outside
    the actual source is invalid; no foreground-driven crop repair is attempted.
    """
    if geometry is None:
        return result
    restored = copy.deepcopy(result)
    restored["providerMetadata"] = {
        "imagePresentation": "letterbox_v1",
        "geometry": geometry,
        "originalResult": copy.deepcopy(result),
    }
    blocks = [block for block in _picture_blocks(restored) if block.get("bbox") is not None]
    if not blocks:
        # Unsupported/text-only results have no geometry to undo. Retain their
        # original status/reason and the normal schema's existing validation.
        return restored
    system = result.get("coordinateSystem")
    if not isinstance(system, str) or system not in {"normalized_1", "normalized_1000"}:
        restored["coordinateSystem"] = "invalid_provider_geometry"
        return restored
    factor = 1000 if system == "normalized_1000" else 1
    for block in blocks:
        box = block["bbox"]
        if (
            not isinstance(box, list)
            or len(box) != 4
            or any(
                isinstance(value, bool)
                or not isinstance(value, (int, float, Decimal))
                or not math.isfinite(value)
                or not 0 <= value <= factor
                or (system == "normalized_1000" and type(value) is not int)
                for value in box
            )
            or not (box[0] < box[2] and box[1] < box[3])
        ):
            restored["coordinateSystem"] = "invalid_provider_geometry"
            return restored
    left, top, right, bottom = geometry["contentBox"]
    clipped = 0
    for block in blocks:
        x0, y0, x1, y1 = (float(value) / factor for value in block["bbox"])
        box = (
            x0 * geometry["canvasWidth"],
            y0 * geometry["canvasHeight"],
            x1 * geometry["canvasWidth"],
            y1 * geometry["canvasHeight"],
        )
        intersection = (
            max(left, box[0]),
            max(top, box[1]),
            min(right, box[2]),
            min(bottom, box[3]),
        )
        if intersection[0] >= intersection[2] or intersection[1] >= intersection[3]:
            restored["coordinateSystem"] = "invalid_provider_geometry"
            return restored
        clipped += intersection != box
        block["bbox"] = [
            (intersection[0] - left) / (right - left),
            (intersection[1] - top) / (bottom - top),
            (intersection[2] - left) / (right - left),
            (intersection[3] - top) / (bottom - top),
        ]
    restored["providerMetadata"]["paddingClippedBlocks"] = clipped
    restored["coordinateSystem"] = "normalized_1"
    return restored
