"""Source comparison and at most two bounded local corrections, outside DB transactions."""

from __future__ import annotations

import copy
import hashlib
from time import monotonic
from uuid import uuid5

from ..auth.service import timestamp, utcnow
from ..questions.drafts import DraftQuestionCreateRequest, validate_draft_content
from . import quality_state, storage
from .numbering import clean_numbering
from .quality_rules import content_hash
from .regions import build_regions, content_fields
from .review import apply_corrections, validate_review

MAX_CORRECTIONS = 2
REPAIRABLE_CODES = frozenset(
    {
        "TEXT_MISSING",
        "TEXT_MISMATCH",
        "CAPTION_MISMATCH",
        "IMAGE_MISSING",
        "IMAGE_MISPLACED",
        "IMAGE_TRUNCATED",
        "ANSWER_MISMATCH",
    }
)


def run_quality(
    provider,
    settings,
    normalized,
    mime,
    content,
    raw_result,
    *,
    job_id,
    item_key,
    observations=None,
    suggestions=None,
    current_images=None,
    known_regions=None,
    previous=None,
):
    candidate = clean_numbering(content)
    images = dict(current_images or {})
    regions = build_regions(normalized, candidate, raw_result, known_regions=known_regions)
    attempts, diagnostics, crops, findings = [], [], [], []
    reviewed = False
    deadline = monotonic() + settings.recognition_quality_budget_seconds

    def budget():
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError("review budget exhausted")
        return min(remaining, settings.provider_timeout)

    for attempt in range(MAX_CORRECTIONS + 1):
        try:
            raw = provider.review(
                normalized,
                mime,
                candidate,
                regions,
                observations,
                suggestions,
                timeout_seconds=budget(),
                current_images=images,
            )
            diagnostics.append({"attempt": attempt, "stage": "review", "result": raw})
            parsed = validate_review(raw, candidate, regions)
            if parsed is None:
                attempts.append(
                    {
                        "attempt": attempt,
                        "stage": "review",
                        "outcome": "invalid",
                        "message": "原图复核响应不合法，需人工核对。",
                    }
                )
                break
        except Exception:  # noqa: BLE001 -- failed review keeps an honest, recoverable draft
            attempts.append(
                {
                    "attempt": attempt,
                    "stage": "review",
                    "outcome": "unavailable",
                    "message": "原图复核未完成，不会当作检查通过。",
                }
            )
            break
        fields = content_fields(candidate)
        findings = [
            {**i, "location": fields.get(i["field"], {}).get("location", "content")} for i in parsed
        ]
        reviewed = True
        attempts.append(
            {
                "attempt": attempt,
                "stage": "review",
                "outcome": "issues" if findings else "passed",
                "message": f"发现{len(findings)}项需核对的问题。",
            }
        )
        # Warnings alone are left visible; do not spend more calls rewriting a question
        # when the reviewer is merely uncertain, nor modify unrelated fields.
        repairable = [
            i
            for i in findings
            if i["severity"] == "blocking"
            and i["code"] in REPAIRABLE_CODES
            and i["field"] not in {"content", "knowledgePointIds"}
        ]
        if not repairable or attempt >= MAX_CORRECTIONS:
            break
        try:
            raw_patch = provider.correct(
                normalized,
                mime,
                candidate,
                repairable,
                regions,
                timeout_seconds=budget(),
                current_images=images,
            )
            diagnostics.append(
                {
                    "attempt": attempt + 1,
                    "stage": "repair",
                    "result": raw_patch,
                    "beforeHash": content_hash(candidate),
                }
            )
            applied = apply_corrections(candidate, raw_patch, regions, issues=repairable)
            if applied is None:
                attempts.append(
                    {
                        "attempt": attempt + 1,
                        "stage": "repair",
                        "outcome": "invalid",
                        "message": "局部纠正超出允许字段或区域，未采用。",
                    }
                )
                break
            updated, replacements, changes = applied
            if not changes:
                attempts.append(
                    {
                        "attempt": attempt + 1,
                        "stage": "repair",
                        "outcome": "issues",
                        "changes": [],
                        "message": "没有安全的局部修改，保留问题供教师处理。",
                    }
                )
                break
            stage_crops = []
            next_regions = copy.deepcopy(regions)
            for replacement in replacements:
                data = storage.crop_bytes(normalized, replacement["bbox"])
                media_id = uuid5(
                    job_id,
                    f"quality-crop:{item_key}:{replacement['field']}:{hashlib.sha256(data).hexdigest()}",
                )
                blocks = (
                    updated["stem"]
                    if replacement["location"] == "stem"
                    else next(
                        o["content"]
                        for o in updated["options"]
                        if "option:" + o["id"] == replacement["location"]
                    )
                )
                blocks[replacement["blockIndex"]]["mediaId"] = str(media_id)
                stage_crops.append(
                    {"id": media_id, "data": data, "name": f"复核配图-{item_key}-{attempt + 1}.png"}
                )
                for region in next_regions:
                    if region.get("field") == replacement["field"] and region["kind"] == "image":
                        region["bbox"] = replacement["bbox"]
                        region["mediaIds"] = [str(media_id)]
            updated = clean_numbering(updated)
            model = DraftQuestionCreateRequest.model_validate(
                {"content": updated, "defaultScore": None}
            )
            updated = model.content.model_dump(mode="json")
            validate_draft_content(updated)
            if not any(b["type"] == "image" or b.get("text", "").strip() for b in updated["stem"]):
                raise ValueError("a correction cannot erase the entire stem")
            if content_hash(updated) == content_hash(candidate):
                # A model can try to reinsert deliberately removed source numbers.
                # Normalization cancels that patch; do not bill another review of
                # identical content or describe the no-op as a successful repair.
                attempts.append(
                    {
                        "attempt": attempt + 1,
                        "stage": "repair",
                        "outcome": "issues",
                        "changes": [],
                        "message": "纠正建议经规范化后未改变内容，停止自动重试，请人工核对。",
                    }
                )
                break
            rebuilt_regions = build_regions(normalized, updated, known_regions=next_regions)
            for crop in stage_crops:
                images[str(crop["id"])] = crop["data"]
            crops.extend(stage_crops)
            candidate = updated
            regions = rebuilt_regions
            reviewed = False
            attempts.append(
                {
                    "attempt": attempt + 1,
                    "stage": "repair",
                    "outcome": "passed",
                    "changes": changes,
                    "message": "局部建议已校验，等待再次原图复核。",
                }
            )
        except Exception:  # noqa: BLE001 -- never publish an unverified late/invalid patch
            attempts.append(
                {
                    "attempt": attempt + 1,
                    "stage": "repair",
                    "outcome": "unavailable",
                    "message": "局部纠正未完成，保留原有内容和问题。",
                }
            )
            break
    value = quality_state.checked(
        candidate,
        findings,
        regions,
        attempts,
        observations=observations,
        suggestions=suggestions,
        previous=previous,
        reviewed=reviewed,
        reviewed_at=timestamp(utcnow()) if reviewed else None,
    )
    return {"content": candidate, "quality": value, "crops": crops, "diagnostics": diagnostics}
