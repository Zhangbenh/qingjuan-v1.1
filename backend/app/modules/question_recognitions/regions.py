"""Bounded source regions and pixel candidates for review; no guessed text coordinates.

Pixel candidates are suggestions, not a layout/OCR model or an accuracy claim.
The original bytes and geometry remain the source of all saved image crops.
"""

from __future__ import annotations

import hashlib
import math
from collections import deque
from decimal import Decimal
from io import BytesIO
from uuid import NAMESPACE_URL, uuid5

from PIL import Image, ImageDraw, UnidentifiedImageError

MAX_REGIONS = 60
MAX_CANDIDATES = 20


def content_fields(content):
    """Canonical paths understood by both review and strictly local corrections."""
    fields = {
        "content": {"kind": "content", "location": "content"},
        "referenceAnswer": {"kind": "answer", "location": "referenceAnswer"},
        "knowledgePointIds": {"kind": "knowledge", "location": "knowledgePointIds"},
        "rubric": {"kind": "text", "location": "content", "value": content.get("rubric", "")},
    }
    groups = [("stem", "stem", content.get("stem", []))]
    groups.extend(
        (f"options.{o['id']}.content", f"option:{o['id']}", o.get("content", []))
        for o in content.get("options", [])
        if isinstance(o, dict) and isinstance(o.get("id"), str)
    )
    for base, location, blocks in groups:
        for index, block in enumerate(blocks):
            if not isinstance(block, dict) or block.get("type") not in {"text", "image"}:
                continue
            path = f"{base}.{index}"
            if block["type"] == "text":
                path += ".text"
            fields[path] = {
                "kind": block["type"],
                "location": location,
                "blockIndex": index,
                "value": block.get("text") if block["type"] == "text" else block.get("mediaId"),
                "base": base,
            }
    return fields


def canonical_field(field, content):
    if not isinstance(field, str):
        return None
    fields = content_fields(content)
    if field in fields:
        return field
    if field + ".text" in fields:
        return field + ".text"
    return None


def _valid_box(value):
    if (
        not isinstance(value, (list, tuple))
        or len(value) != 4
        or any(
            isinstance(v, bool) or not isinstance(v, (int, float, Decimal)) or not math.isfinite(v)
            for v in value
        )
        or not (0 <= value[0] < value[2] <= 1 and 0 <= value[1] < value[3] <= 1)
    ):
        return None
    return [float(v) for v in value]


def _raw_boxes(raw):
    if not isinstance(raw, dict):
        return {}
    question = raw.get("question")
    if not isinstance(question, dict):
        return {}
    system = raw.get("coordinateSystem", "normalized_1")
    if not isinstance(system, str) or system not in {"normalized_1", "normalized_1000"}:
        return {}
    legacy = {}
    for region in raw.get("regions", []) if isinstance(raw.get("regions", []), list) else []:
        if isinstance(region, dict) and isinstance(region.get("id"), str):
            legacy[region["id"]] = region.get("bbox")
    groups = [("stem", question.get("stem", []))]
    groups.extend(
        (f"option:{o['id']}", o.get("content", []))
        for o in (
            question.get("options", []) if isinstance(question.get("options", []), list) else []
        )
        if isinstance(o, dict) and isinstance(o.get("id"), str)
    )
    result = {}
    for location, blocks in groups:
        images = []
        for block in blocks if isinstance(blocks, list) else []:
            if not isinstance(block, dict) or block.get("type") != "image":
                continue
            value = block.get("bbox")
            if value is None and isinstance(block.get("regionId"), str):
                value = legacy.get(block["regionId"])
            if (
                system == "normalized_1000"
                and isinstance(value, list)
                and all(type(v) is int for v in value)
            ):
                value = [v / 1000 for v in value]
            images.append(_valid_box(value))
        result[location] = images
    return result


def _pixel_candidates(normalized):
    """Find conservative large connected foreground areas on white documents.

    Small text/lines are mostly excluded. Disconnected sketches, dense scans and
    photos can defeat this aid; absent candidates remain a human-review issue.
    """
    with Image.open(BytesIO(normalized)) as source:
        original_width, original_height = source.size
        source.thumbnail((720, 720), Image.Resampling.LANCZOS)
        rgba = source.convert("RGBA")
        image = Image.new("RGB", source.size, "white")
        image.paste(rgba, mask=rgba.getchannel("A"))
        image.thumbnail((720, 720), Image.Resampling.LANCZOS)
        width, height = image.size
        # Memory and traversal are bounded by 720², independent of original pixels.
        mask = bytearray(min(p[:3]) < 225 for p in image.get_flattened_data())
    found = []
    min_height = max(12, round(16 * height / original_height))
    min_width = max(5, round(6 * width / original_width))
    for offset in range(width * height):
        if not mask[offset]:
            continue
        mask[offset] = 0
        todo = deque([offset])
        left = right = offset % width
        top = bottom = offset // width
        count = 0
        while todo:
            point = todo.popleft()
            x, y = point % width, point // width
            count += 1
            left, right, top, bottom = min(left, x), max(right, x), min(top, y), max(bottom, y)
            for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if 0 <= nx < width and 0 <= ny < height:
                    neighbor = ny * width + nx
                    if mask[neighbor]:
                        mask[neighbor] = 0
                        todo.append(neighbor)
        box_width, box_height = right - left + 1, bottom - top + 1
        if count < 50 or box_width < min_width or box_height < min_height:
            continue
        if box_width * box_height > 0.92 * width * height:
            continue
        # Small fixed source-space margin protects thin boundaries; no padding
        # changes an existing crop. The reviewer chooses whether this region fits.
        pad_x, pad_y = (
            max(1, round(3 * width / original_width)),
            max(1, round(3 * height / original_height)),
        )
        box = [
            max(0, left - pad_x) / width,
            max(0, top - pad_y) / height,
            min(width, right + 1 + pad_x) / width,
            min(height, bottom + 1 + pad_y) / height,
        ]
        found.append((count, box))
    # Prefer large diagrams/photos; deterministic source order after selection.
    selected = [box for _, box in sorted(found, key=lambda v: (-v[0], v[1]))[:MAX_CANDIDATES]]
    return sorted(selected, key=lambda box: (box[1], box[0]))


def build_regions(normalized, content, raw_result=None, *, known_regions=None):
    """Bind current blocks to source when proven, and offer fixed pixel candidates.

    ``known_regions=None`` is for the initial raw→content conversion only. Pass
    an actual list (even empty) when reviewing teacher edits; old coordinates are
    reused only for the same immutable media in the same location.
    """
    digest = hashlib.sha256(normalized).hexdigest()
    raw_boxes = _raw_boxes(raw_result) if known_regions is None else {}
    known = {}
    for region in known_regions or []:
        if not isinstance(region, dict) or region.get("kind") != "image":
            continue
        ids = region.get("mediaIds")
        if isinstance(ids, list) and len(ids) == 1:
            known[(region.get("location"), ids[0])] = _valid_box(region.get("bbox"))
    regions, picture_indices = [], {}
    # Content references remain even without coordinates so issues can target
    # exact text/images instead of invented source boxes.
    all_fields = list(content_fields(content).items())
    # Reserve source bindings for pictures even when text contains many blocks.
    ordered_fields = [item for item in all_fields if item[1]["kind"] == "image"] + [
        item for item in all_fields if item[1]["kind"] != "image"
    ]
    for field, value in ordered_fields:
        if value["kind"] not in {"text", "image"} or field == "rubric":
            continue
        identifier = str(
            uuid5(NAMESPACE_URL, f"qingjuan:quality-region:{digest}:{field}:{value['value']}")
        )
        region = {
            "id": identifier,
            "label": f"{value['location']} · {value['blockIndex'] + 1}",
            "field": field,
            "location": value["location"],
            "blockIndex": value["blockIndex"],
            "kind": value["kind"],
        }
        if value["kind"] == "image":
            location = value["location"]
            ordinal = picture_indices.get(location, 0)
            picture_indices[location] = ordinal + 1
            candidates = raw_boxes.get(location, [])
            bbox = candidates[ordinal] if ordinal < len(candidates) else None
            if known_regions is not None:
                bbox = known.get((location, value["value"]))
            if bbox is not None:
                region["bbox"] = bbox
            region["mediaIds"] = (
                [value["value"]] if isinstance(value["value"], str) and value["value"] else []
            )
        regions.append(region)
        if len(regions) >= MAX_REGIONS - MAX_CANDIDATES:
            break
    for index, box in enumerate(_pixel_candidates(normalized)):
        regions.append(
            {
                "id": str(uuid5(NAMESPACE_URL, f"qingjuan:quality-candidate:{digest}:{box}")),
                "label": f"候选图框{index + 1}",
                "location": "source",
                "kind": "candidate",
                "bbox": box,
            }
        )
    return regions[:MAX_REGIONS]


def annotate_regions(normalized, regions):
    """Small, labelled visual aid; original is always supplied separately for fidelity."""
    try:
        with Image.open(BytesIO(normalized)) as source:
            source.thumbnail((1200, 1200), Image.Resampling.LANCZOS)
            image = source.convert("RGB")
    except (UnidentifiedImageError, OSError):
        return None
    draw = ImageDraw.Draw(image)
    width, height = image.size
    for index, region in enumerate(regions[:MAX_REGIONS]):
        box = _valid_box(region.get("bbox")) if isinstance(region, dict) else None
        if box is None:
            continue
        rectangle = (
            round(box[0] * width),
            round(box[1] * height),
            round(box[2] * width) - 1,
            round(box[3] * height) - 1,
        )
        color = "#dc2626" if region.get("kind") == "image" else "#2563eb"
        draw.rectangle(rectangle, outline=color, width=2)
        label = f"R{index + 1}"
        x, y = rectangle[0], max(0, rectangle[1] - 13)
        draw.rectangle((x, y, min(width, x + len(label) * 7 + 4), y + 13), fill="white")
        draw.text((x + 1, y), label, fill=color)
    output = BytesIO()
    image.save(output, format="JPEG", quality=85)
    if output.tell() > 750000:
        output = BytesIO()
        image.save(output, format="JPEG", quality=60)
    return output.getvalue()


def current_image_panel(content, current_images):
    """Show actual immutable media pixels, once per ID with all referring fields.

    A missing or undecodable picture is an input failure, never an empty picture
    that a reviewer might mistakenly approve. No paths or extra map entries leave
    the server. Only the currently referenced (at most four) pictures are used.
    """
    references = {}
    for field, spec in content_fields(content).items():
        if spec["kind"] == "image":
            identifier = spec["value"]
            if not isinstance(identifier, str) or not identifier:
                raise ValueError("Current image identifier missing")
            references.setdefault(identifier, []).append(field)
    if not references:
        return None, []
    if not isinstance(current_images, dict) or len(references) > 4:
        raise ValueError("Current image pixels unavailable")
    width, row_height = 1000, 270
    panel = Image.new("RGB", (width, row_height * len(references)), "#f5f7fa")
    draw = ImageDraw.Draw(panel)
    metadata = []
    for index, (identifier, fields) in enumerate(references.items()):
        data = current_images.get(identifier)
        if not isinstance(data, bytes) or not data:
            raise ValueError("Current image pixels unavailable")
        try:
            with Image.open(BytesIO(data)) as source:
                source.thumbnail((940, 210), Image.Resampling.LANCZOS)
                figure = source.convert("RGBA")
        except (UnidentifiedImageError, OSError, ValueError) as error:
            raise ValueError("Current image pixels unavailable") from error
        # Enlarge tiny extracted diagrams for review without changing stored files.
        if figure.height < 180 and figure.width < 900:
            scale = min(180 / figure.height, 900 / figure.width)
            figure = figure.resize(
                (max(1, round(figure.width * scale)), max(1, round(figure.height * scale))),
                Image.Resampling.LANCZOS,
            )
        top = index * row_height
        draw.text((12, top + 8), f"M{index + 1} mediaId={identifier}", fill="black")
        labels = ", ".join(fields)
        draw.text((12, top + 24), labels[:130] + ("..." if len(labels) > 130 else ""), fill="black")
        panel.paste(figure, (12, top + 48), figure)
        metadata.append({"displayId": f"M{index + 1}", "mediaId": identifier, "fields": fields})
    output = BytesIO()
    panel.save(output, format="JPEG", quality=85)
    if output.tell() > 900000:
        output = BytesIO()
        panel.save(output, format="JPEG", quality=60)
    return output.getvalue(), metadata
