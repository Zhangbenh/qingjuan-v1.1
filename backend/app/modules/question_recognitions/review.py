"""Strict review and bounded, local corrections; model output never defines paths or boxes."""

from __future__ import annotations

import copy
from uuid import NAMESPACE_URL, uuid5

from .answer import validate_answer
from .numbering import clean_numbering
from .regions import canonical_field, content_fields

REVIEW_CODES = frozenset(
    {
        "TEXT_MISSING",
        "TEXT_MISMATCH",
        "IMAGE_MISSING",
        "IMAGE_MISPLACED",
        "IMAGE_TRUNCATED",
        "ANSWER_MISMATCH",
        "CAPTION_MISMATCH",
        "EVIDENCE_UNCERTAIN",
        "OTHER",
    }
)
_TEXT_CODES = frozenset({"TEXT_MISSING", "TEXT_MISMATCH", "CAPTION_MISMATCH"})
_IMAGE_CODES = frozenset({"IMAGE_MISSING", "IMAGE_MISPLACED", "IMAGE_TRUNCATED"})


def _with_text(content, spec, text):
    replacement = copy.deepcopy(content)
    if "blockIndex" not in spec:
        replacement["rubric"] = text
    else:
        blocks = _blocks(replacement, spec["location"])
        blocks[spec["blockIndex"]]["text"] = text
    return replacement


def _numbering_equivalent(content, spec, source_text):
    """Only the existing, position-aware label cleanup can excuse a difference."""
    replacement = _with_text(content, spec, source_text)
    return clean_numbering(replacement) == clean_numbering(content)


def _adjacent_caption(content, spec, actual_text):
    blocks = _blocks(content, spec["location"])
    for index in (spec["blockIndex"] - 1, spec["blockIndex"] + 1):
        if (
            0 <= index < len(blocks)
            and blocks[index].get("type") == "text"
            and blocks[index].get("text") == actual_text
        ):
            return {"kind": "text", "location": spec["location"], "blockIndex": index}
    return None


def validate_review(payload, content, regions):
    """None means invalid/untrusted response; an empty list is a valid machine check."""
    if not isinstance(payload, dict) or set(payload) != {"issues"}:
        return None
    issues = payload["issues"]
    if not isinstance(issues, list) or len(issues) > 30:
        return None
    region_ids = {r["id"] for r in regions if isinstance(r, dict) and isinstance(r.get("id"), str)}
    fields = content_fields(content)
    result, seen = [], set()
    for issue in issues:
        if not isinstance(issue, dict) or set(issue) != {
            "code",
            "field",
            "regionIds",
            "message",
            "severity",
            "sourceText",
            "actualText",
        }:
            return None
        code, field, ids, message, severity = (
            issue[k] for k in ("code", "field", "regionIds", "message", "severity")
        )
        field = canonical_field(field, content)
        source_text, actual_text = issue["sourceText"], issue["actualText"]
        if (
            not isinstance(code, str)
            or code not in REVIEW_CODES
            or field is None
            or not isinstance(ids, list)
            or len(ids) > 8
            or any(not isinstance(i, str) or i not in region_ids for i in ids)
            or len(ids) != len(set(ids))
            or not isinstance(message, str)
            or not message.strip()
            or len(message) > 1000
            or not isinstance(severity, str)
            or severity not in {"blocking", "warning"}
            or any(
                value is not None and (not isinstance(value, str) or len(value) > 50000)
                for value in (source_text, actual_text)
            )
        ):
            return None
        key = (code, field)
        if key in seen:
            return None
        seen.add(key)
        spec = fields[field]
        if code in _TEXT_CODES:
            # A purported empty or different current field is not trusted when
            # the server can see that field's exact existing text.
            if spec["kind"] != "text" or actual_text != spec["value"]:
                return None
            if source_text == actual_text:
                continue  # raw supplier diagnostics retain this false difference
            if source_text is None:
                code, severity = "EVIDENCE_UNCERTAIN", "warning"
                message = "未提供可靠的原图逐字依据，请人工核对；不自动改写当前文字。"
            elif _numbering_equivalent(content, spec, source_text):
                code, severity = "EVIDENCE_UNCERTAIN", "warning"
                message = "差异仅为已按规则去除的原卷定位编号，正文规范化等价；不自动恢复编号。"
        elif code in _IMAGE_CODES:
            if spec["kind"] not in {"image", "content"}:
                return None
            if source_text is not None:
                if actual_text is not None:
                    caption = (
                        _adjacent_caption(content, spec, actual_text)
                        if spec["kind"] == "image"
                        else None
                    )
                    if caption is None:
                        return None
                    equivalent = source_text == actual_text or _numbering_equivalent(
                        content, caption, source_text
                    )
                    message = (
                        "图注已作为相邻文字完整保留，原卷定位编号按规则去除；不需要将文字嵌回图片。"
                        if equivalent
                        else "此项依据涉及相邻图注的文字差异，请人工核对图注；不据此自动改裁图片。"
                    )
                    code = "EVIDENCE_UNCERTAIN" if equivalent else "OTHER"
                    severity = "warning" if equivalent else "blocking"
                else:
                    message = "此项依据涉及尚未定位的原图文字，请人工核对；不据此自动改裁图片。"
                    code, severity = "OTHER", "blocking"
            elif actual_text is not None:
                return None
        elif source_text is not None or actual_text is not None:
            return None
        if code == "ANSWER_MISMATCH" and field != "referenceAnswer":
            return None
        if code == "EVIDENCE_UNCERTAIN":
            severity = "warning"
        result.append(
            {
                "id": str(uuid5(NAMESPACE_URL, f"qingjuan:review-issue:{code}:{field}:{message}")),
                "code": code,
                "field": field,
                "regionIds": list(ids),
                "message": message.strip(),
                "severity": severity,
                "requiresEdit": False,
                "state": "open",
                "sourceText": source_text,
                "actualText": actual_text,
            }
        )
    return result


def apply_corrections(content, payload, regions, *, issues=None):
    """Return (new_content, image_replacements, changed_fields), or None.

    Text/answer edits are applied to a copy. Images keep their old media IDs until
    the orchestrator materializes each returned fixed-source replacement. Missing
    entire blocks/options cannot be invented by this local repair protocol.
    """
    if not isinstance(payload, dict) or set(payload) != {"edits"}:
        return None
    edits = payload["edits"]
    if not isinstance(edits, list) or len(edits) > 20:
        return None
    fields = content_fields(content)
    by_id = {r["id"]: r for r in regions if isinstance(r, dict) and isinstance(r.get("id"), str)}
    allowed = None
    issue_fields = {}
    if issues is not None:
        allowed = {canonical_field(i.get("field"), content) for i in issues if isinstance(i, dict)}
        issue_fields = {
            canonical_field(i.get("field"), content): i for i in issues if isinstance(i, dict)
        }
        # A whole-question or missing-content issue cannot authorize arbitrary
        # content changes. Only explicit existing field paths may be patched.
        allowed.discard("content")
    updated, replacements, changed, seen = copy.deepcopy(content), [], [], set()
    for edit in edits:
        if not isinstance(edit, dict) or "field" not in edit:
            return None
        field = canonical_field(edit["field"], content)
        if field is None or field in seen or (allowed is not None and field not in allowed):
            return None
        seen.add(field)
        spec = fields[field]
        if spec["kind"] == "text":
            if (
                set(edit) != {"field", "newText"}
                or not isinstance(edit["newText"], str)
                or len(edit["newText"]) > 50000
            ):
                return None
            if issues is not None:
                proof = issue_fields.get(field, {})
                source_text = proof.get("sourceText")
                if (
                    proof.get("code") not in _TEXT_CODES
                    or not isinstance(source_text, str)
                    or proof.get("actualText") != spec["value"]
                    or (
                        edit["newText"] != source_text
                        and _with_text(content, spec, edit["newText"])
                        != clean_numbering(_with_text(content, spec, source_text))
                    )
                ):
                    return None
            if field == "rubric":
                if len(edit["newText"]) > 10000:
                    return None
                if updated.get("rubric", "") != edit["newText"]:
                    updated["rubric"] = edit["newText"]
                    changed.append(field)
            else:
                blocks = _blocks(updated, spec["location"])
                if blocks[spec["blockIndex"]]["text"] != edit["newText"]:
                    blocks[spec["blockIndex"]]["text"] = edit["newText"]
                    changed.append(field)
        elif spec["kind"] == "answer":
            if set(edit) != {"field", "newReferenceAnswer"}:
                return None
            validated = validate_answer(
                content,
                {
                    "referenceAnswer": edit["newReferenceAnswer"],
                    "reason": "AI局部纠正，待教师核对。",
                },
            )
            if validated is None:
                return None
            if updated.get("referenceAnswer") != edit["newReferenceAnswer"]:
                updated["referenceAnswer"] = copy.deepcopy(edit["newReferenceAnswer"])
                changed.append(field)
        elif spec["kind"] == "image":
            if set(edit) != {"field", "regionId"} or not isinstance(edit["regionId"], str):
                return None
            region = by_id.get(edit["regionId"])
            if (
                region is None
                or region.get("kind") not in {"image", "candidate"}
                or not _valid_box(region.get("bbox"))
            ):
                return None
            prior = next(
                (
                    r
                    for r in regions
                    if isinstance(r, dict)
                    and r.get("field") == field
                    and r.get("kind") == "image"
                    and r.get("mediaIds") == [spec["value"]]
                ),
                None,
            )
            if prior is not None and prior.get("bbox") == region["bbox"]:
                continue
            replacements.append(
                {
                    "field": field,
                    "regionId": region["id"],
                    "bbox": list(region["bbox"]),
                    "location": spec["location"],
                    "blockIndex": spec["blockIndex"],
                }
            )
            changed.append(field)
        else:
            return None
    return updated, replacements, changed


def _blocks(content, location):
    if location == "stem":
        return content["stem"]
    identifier = location.removeprefix("option:")
    return next(o["content"] for o in content["options"] if o["id"] == identifier)


def _valid_box(box):
    import math

    return (
        isinstance(box, list)
        and len(box) == 4
        and all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
            for v in box
        )
        and 0 <= box[0] < box[2] <= 1
        and 0 <= box[1] < box[3] <= 1
    )
