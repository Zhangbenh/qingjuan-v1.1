"""Deterministic, traceable review signals for recognized question content.

A signal is not a scientific verdict. Proven formatting artifacts must be edited;
image/visual uncertainty requires explicit source review rather than silent removal.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from uuid import NAMESPACE_URL, uuid5

from .numbering import (
    adjacent_to_image,
    option_label_pattern,
    strip_caption_number,
    strip_source_number,
)

CONTENT_FIELDS = (
    "questionType",
    "subject",
    "stem",
    "options",
    "blankCount",
    "referenceAnswer",
    "rubric",
)
_UNCERTAIN = re.compile(r"疑似|不确定|无法确定|看不清|难以辨认|无法辨认|似乎|模糊|可能(?!性)")
_ORPHAN_PREFIX = re.compile(r"^\s*[)）\]】}〉》]")


def _canonical(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
        default=str,
    )


def content_hash(content):
    """Score and curriculum projections do not invalidate a source-content review."""
    return hashlib.sha256(
        _canonical({key: content.get(key) for key in CONTENT_FIELDS}).encode()
    ).hexdigest()


def _issue(code, field, location, message, value, *, requires_edit=True, severity="blocking"):
    fingerprint = hashlib.sha256(_canonical(value).encode()).hexdigest()
    return {
        "id": str(uuid5(NAMESPACE_URL, f"qingjuan:quality:{code}:{field}:{fingerprint}")),
        "code": code,
        "field": field,
        "location": location,
        "message": message,
        "severity": severity,
        "requiresEdit": requires_edit,
        "state": "open",
    }


def _text_blocks(blocks):
    return (
        (index, block)
        for index, block in enumerate(blocks)
        if isinstance(block, dict)
        and block.get("type") == "text"
        and isinstance(block.get("text"), str)
    )


def _certainty_overstated(reason):
    if not isinstance(reason, str):
        return False
    # A request for teacher confirmation is not a claim that the image is clear.
    reason = re.sub(
        r"(?:待|需|需要|有待|尚未|未能|不能|无法)[^，。；]{0,10}(?:确认|确定)", "", reason
    )
    return bool(
        re.search(
            r"(?:视觉|照片|原图|图中|图像|图片)[^，。；]{0,12}(?:确认|确定|明确|清楚|证明)|(?:确认|确定)[^，。；]{0,8}(?:操作|图中|图像|图片)",
            reason,
        )
    )


def rule_issues(content, observations=None, suggestions=None):
    """Return bounded field-local issues, without changing content or trusting AI confidence."""
    observations = observations if isinstance(observations, list) else []
    suggestions = suggestions if isinstance(suggestions, list) else []
    issues = []
    stem = content.get("stem") or []
    options = content.get("options") or []
    groups = [("stem", "stem", stem)] + [
        (f"options.{option['id']}.content", "option:" + option["id"], option.get("content") or [])
        for option in options
        if isinstance(option, dict) and isinstance(option.get("id"), str)
    ]
    first_stem = next(
        ((index, block) for index, block in _text_blocks(stem) if block["text"].strip()), None
    )
    if first_stem is not None:
        index, block = first_stem
        text, field = block["text"], f"stem.{index}.text"
        if strip_source_number(text) != text:
            issues.append(
                _issue(
                    "SOURCE_NUMBER_REMAINS",
                    field,
                    "stem",
                    "题干仍含原卷题号或作答括号残片，请清理后再确认。",
                    text,
                )
            )
        elif _ORPHAN_PREFIX.match(text):
            issues.append(
                _issue(
                    "ORPHAN_PREFIX",
                    field,
                    "stem",
                    "题干开头有孤立的闭括号，可能存在转录残片，请对照原图修正。",
                    text,
                )
            )
    for path, location, blocks in groups:
        for index, block in _text_blocks(blocks):
            text = block["text"]
            if adjacent_to_image(blocks, index) and strip_caption_number(text) != text:
                issues.append(
                    _issue(
                        "CAPTION_NUMBER_REMAINS",
                        f"{path}.{index}.text",
                        location,
                        "图注仍含原卷图片编号，请保留实际说明并清理定位编号。",
                        text,
                    )
                )
        if location != "stem":
            identifier = location.removeprefix("option:")
            first = next(
                ((index, block) for index, block in _text_blocks(blocks) if block["text"].strip()),
                None,
            )
            if first is not None:
                index, block = first
                text = block["text"]
                has_image = any(isinstance(b, dict) and b.get("type") == "image" for b in blocks)
                if option_label_pattern(identifier).sub("", text, count=1) != text or (
                    has_image and text.strip() == identifier
                ):
                    issues.append(
                        _issue(
                            "OPTION_LABEL_DUPLICATE",
                            f"{path}.{index}.text",
                            location,
                            f"选项{identifier}正文重复包含选项编号，请保留选项内容。",
                            text,
                        )
                    )
    any_picture = any(
        isinstance(b, dict) and b.get("type") == "image" for _, _, blocks in groups for b in blocks
    )
    kind = content.get("questionType")
    if isinstance(kind, str) and kind in {"single", "multiple"} and any_picture:
        for option in options:
            if not isinstance(option, dict) or not isinstance(option.get("id"), str):
                continue
            blocks, identifier = option.get("content") or [], option["id"]
            has_image = any(isinstance(b, dict) and b.get("type") == "image" for b in blocks)
            text = "".join(b["text"] for _, b in _text_blocks(blocks))
            text = re.sub(r"[\s.、:：()\[\]【】]+", "", unicodedata.normalize("NFKC", text))
            if not has_image and text in {"", identifier}:
                issues.append(
                    _issue(
                        "OPTION_CONTENT_UNRESOLVED",
                        f"options.{identifier}.content",
                        "option:" + identifier,
                        f"选项{identifier}只有编号或空内容，可能遗漏图片，请对照原图补齐或明确核对。",
                        blocks,
                        requires_edit=False,
                    )
                )
    uncertain = []
    for index, observation in enumerate(observations[:20]):
        if (
            not isinstance(observation, dict)
            or not isinstance(observation.get("text"), str)
            or not _UNCERTAIN.search(observation["text"])
        ):
            continue
        location = observation.get("location")
        if not isinstance(location, str) or not re.fullmatch(
            r"stem|option:[A-Za-z0-9_-]{1,16}", location
        ):
            location = "content"
        uncertain.append(observation)
        issues.append(
            _issue(
                "VISUAL_EVIDENCE_UNCERTAIN",
                f"recognition.visualObservations.{index}.text",
                location,
                "图片观察包含疑似或不确定判断，请对照原图核对，不能把模型推测视为已确认事实。",
                observation,
                requires_edit=False,
            )
        )
    if uncertain:
        for index, suggestion in enumerate(suggestions[:20]):
            if isinstance(suggestion, dict) and _certainty_overstated(suggestion.get("reason")):
                issues.append(
                    _issue(
                        "KNOWLEDGE_CERTAINTY_OVERSTATED",
                        "knowledgePointIds",
                        "knowledgePointIds",
                        "知识点推荐将不确定的图片观察表述为确定事实，请核对图片动作及推荐依据。",
                        {"observations": uncertain, "suggestion": suggestion},
                        requires_edit=False,
                    )
                )
    return issues[:60]
