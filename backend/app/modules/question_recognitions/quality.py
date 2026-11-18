"""Local review signals for model output; never guess new crops or scientific content."""

import math
import re
import unicodedata
from io import BytesIO

from PIL import Image


def _plain(value):
    return value.model_dump() if hasattr(value, "model_dump") else value


def option_layout_warnings(question):
    """A valid JSON shape can still contain empty letter-only picture options."""
    question = _plain(question)
    options = question.get("options", [])
    if len(options) < 2:
        return []
    incomplete = []
    has_option_image = False
    for raw in options:
        option = _plain(raw)
        blocks = [_plain(block) for block in option.get("content", [])]
        has_image = any(block.get("type") == "image" for block in blocks)
        has_option_image |= has_image
        text = "".join(
            block.get("text", "") or "" for block in blocks if block.get("type") == "text"
        )
        text = unicodedata.normalize("NFKC", text)
        stripped = re.sub(r"[\s.、:：()\[\]【】]+", "", text)
        if not has_image and stripped in {"", option.get("id")}:
            incomplete.append(option.get("id", "?"))
    if not incomplete:
        return []
    stem_image = any(_plain(block).get("type") == "image" for block in question.get("stem", []))
    if stem_image and len(incomplete) == len(options):
        return [
            (
                "所有选项只有编号或空内容，配图却全部位于题干，可能把独立图片选项合并了。"
                "请对照原图，将各选项图片分别裁切并放入对应选项后再确认。"
            )
        ]
    if has_option_image:
        return [
            "选项" + "、".join(incomplete) + "没有有效正文或配图，可能遗漏了图片，请对照原图补齐。"
        ]
    return []


def neutral_image_alt(location):
    """Generated analysis must not leak into student-visible image captions."""
    return "题干配图" if location == "stem" else f"选项{location.removeprefix('option:')}配图"


def redundant_overview(question, locations=None, *, normalized=None):
    """Return the identity of a *suspected* overview of four independent options.

    This narrow recovery is suitable only for a reviewable draft: the caller
    must retain the original result and tell the teacher to check shared notes.
    It does not establish that there is no meaningful content between figures.
    No image or question object is mutated by this helper.
    """

    def field(value, key, default=None):
        return value.get(key, default) if isinstance(value, dict) else getattr(value, key, default)

    def images(blocks):
        return [block for block in blocks if field(block, "type") == "image"]

    def box(block):
        value = (
            locations[id(block)][0]
            if locations is not None and id(block) in locations
            else field(block, "bbox")
        )
        if (
            not isinstance(value, (tuple, list))
            or len(value) != 4
            or any(
                isinstance(number, bool)
                or not isinstance(number, (float, int))
                or not math.isfinite(number)
                for number in value
            )
            or not (0 <= value[0] < value[2] <= 1 and 0 <= value[1] < value[3] <= 1)
        ):
            return None
        return tuple(value)

    if field(question, "questionType") not in {"single", "multiple"}:
        return set()
    options = field(question, "options", [])
    stem = images(field(question, "stem", []))
    if len(options) != 4 or len(stem) != 1:
        return set()
    children = []
    for option in options:
        figures = images(field(option, "content", []))
        if len(figures) != 1 or (bounds := box(figures[0])) is None:
            return set()
        children.append(bounds)
    if len(set(children)) != 4 or (parent := box(stem[0])) is None:
        return set()
    if any(
        max(a[0], b[0]) < min(a[2], b[2]) and max(a[1], b[1]) < min(a[3], b[3])
        for index, a in enumerate(children)
        for b in children[index + 1 :]
    ):
        return set()
    tx = ty = 0
    if normalized is not None:
        with Image.open(BytesIO(normalized)) as source:
            # Bound comparison tolerance to two original pixels and 0.5%; this
            # only identifies a possible overview, never changes crop bounds.
            tx, ty = min(2 / source.width, 0.005), min(2 / source.height, 0.005)
    if not all(
        parent[0] - tx <= child[0] < child[2] <= parent[2] + tx
        and parent[1] - ty <= child[1] < child[3] <= parent[3] + ty
        for child in children
    ):
        return set()
    return {id(stem[0])}


def _foreground(pixel):
    return min(pixel[:3]) < 235


def _continues(inner, outer):
    run = 0
    for a, b in zip(inner, outer, strict=True):
        if _foreground(a) and _foreground(b):
            run += 1
            if run >= 3:
                return True
        else:
            run = 0
    return False


def crop_boundary_warning(normalized, bbox):
    """Flag white-paper diagrams cut through visible strokes; never enlarge silently.

    This is a review aid, not a claim that a crop is complete. Photographs and
    crops touching the source's physical edge are not diagnosed by this rule.
    """
    with Image.open(BytesIO(normalized)) as original:
        image = original.convert("RGB")
        width, height = image.size
        left, top, right, bottom = (
            round(bbox[0] * width),
            round(bbox[1] * height),
            round(bbox[2] * width),
            round(bbox[3] * height),
        )
        if not (0 <= left < right <= width and 0 <= top < bottom <= height):
            return None
        sample = image.crop((left, top, right, bottom))
        sample.thumbnail((160, 160))
        pixels = list(sample.get_flattened_data())
        if not pixels or sum(min(pixel) >= 245 for pixel in pixels) / len(pixels) < 0.45:
            return None
        edges = []
        if left > 0:
            edges.append(
                (
                    image.crop((left, top, left + 1, bottom)),
                    image.crop((left - 1, top, left, bottom)),
                )
            )
        if right < width:
            edges.append(
                (
                    image.crop((right - 1, top, right, bottom)),
                    image.crop((right, top, right + 1, bottom)),
                )
            )
        if top > 0:
            edges.append(
                (image.crop((left, top, right, top + 1)), image.crop((left, top - 1, right, top)))
            )
        if bottom < height:
            edges.append(
                (
                    image.crop((left, bottom - 1, right, bottom)),
                    image.crop((left, bottom, right, bottom + 1)),
                )
            )
        if any(
            _continues(list(inner.get_flattened_data()), list(outer.get_flattened_data()))
            for inner, outer in edges
        ):
            return "配图的裁切边缘仍有连续图形，可能截断了轮廓或标注，请对照原图调整裁切范围。"
    return None
