"""Quality state is separate from execution status and from the teacher's editable content."""

from __future__ import annotations

import copy
import hashlib
import json
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from ...errors import ApiError
from .quality_rules import content_hash, rule_issues


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def issue(
    code,
    field,
    message,
    *,
    location="content",
    severity="blocking",
    requires_edit=False,
    seed="",
    source="system",
    region_ids=None,
):
    return {
        "id": str(uuid5(NAMESPACE_URL, "qingjuan:review:" + code + ":" + field + ":" + seed)),
        "code": code,
        "field": field,
        "location": location,
        "message": message,
        "severity": severity,
        "requiresEdit": requires_edit,
        "state": "open",
        "source": source,
        "regionIds": region_ids or [],
    }


def _status(value):
    if any(i["state"] == "open" and i["severity"] == "blocking" for i in value["issues"]):
        return (
            "pending"
            if value.get("reviewedContentHash") != value["contentHash"]
            else "needs_review"
        )
    return "needs_review" if any(i["state"] == "open" for i in value["issues"]) else "checked"


def project(content, stored=None, *, observations=None, suggestions=None, seed=""):
    """Pure read projection: stale or legacy checks never silently become current checks."""
    fingerprint = content_hash(content)
    old = copy.deepcopy(stored) if isinstance(stored, dict) and stored.get("version") == 1 else None
    value = (
        copy.deepcopy(old)
        if old
        else {
            "version": 1,
            "revision": str(uuid5(NAMESPACE_URL, "qingjuan:legacy-review:" + seed + fingerprint)),
            "contentHash": fingerprint,
            "reviewedContentHash": None,
            "issues": [],
            "regions": [],
            "attempts": [],
            "reviewedAt": None,
        }
    )
    prior = {i["id"]: i for i in value["issues"]}
    current = []
    for candidate in rule_issues(content, observations, suggestions):
        candidate = {**candidate, "source": "rule", "regionIds": []}
        previous = prior.get(candidate["id"])
        if (
            previous
            and previous["state"] in {"resolved", "acknowledged"}
            and not candidate["requiresEdit"]
        ):
            candidate = {
                **candidate,
                "state": previous["state"],
                "resolution": previous.get("resolution"),
            }
        current.append(candidate)
    # Old model findings remain actionable until explicitly verified. Rule findings
    # disappear only when the rule no longer reproduces them on submitted content.
    for previous in value["issues"]:
        if previous.get("source") != "rule" and previous["code"] != "SOURCE_REVIEW_REQUIRED":
            candidate = copy.deepcopy(previous)
            if old and old["contentHash"] != fingerprint and candidate["state"] != "open":
                candidate["state"] = "open"
                candidate.pop("resolution", None)
            current.append(candidate)
    value["contentHash"] = fingerprint
    groups = [content.get("stem") or []] + [
        option.get("content") or [] for option in content.get("options") or []
    ]
    has_image = any(block.get("type") == "image" for blocks in groups for block in blocks)
    source_resolution = value.get("sourceResolution")
    human_reviewed = (
        isinstance(source_resolution, dict) and source_resolution.get("contentHash") == fingerprint
    )
    if value.get("reviewedContentHash") != fingerprint or (has_image and not human_reviewed):
        current.insert(
            0,
            issue(
                "SOURCE_REVIEW_REQUIRED",
                "content",
                (
                    "含配图题目须由教师对照原图核对裁图边界、完整标注和比例尺，并记录核对说明。"
                    if has_image and not human_reviewed
                    else "请重新对照原图复核，或明确记录已人工核对当前内容。"
                ),
                seed=fingerprint,
            ),
        )
    unique = list({i["id"]: i for i in current}.values())
    if len(unique) > 60:
        visible = [i for i in unique if i["code"] != "REVIEW_ISSUES_TRUNCATED"]
        overflow = issue(
            "REVIEW_ISSUES_TRUNCATED",
            "content",
            "问题超过显示上限，请对照整图完整核对并记录说明。",
            seed=fingerprint + canonical(sorted(i["id"] for i in visible)),
        )
        previous = prior.get(overflow["id"])
        if previous and previous["state"] in {"resolved", "acknowledged"}:
            overflow = copy.deepcopy(previous)
        visible.sort(key=lambda i: 0 if i["state"] == "open" and i["severity"] == "blocking" else 1)
        value["issues"] = visible[:59] + [overflow]
    else:
        value["issues"] = unique
    value["status"] = _status(value)
    if old and any(
        canonical(value.get(k)) != canonical(old.get(k))
        for k in ["contentHash", "reviewedContentHash", "issues", "status"]
    ):
        value["revision"] = str(
            uuid5(
                UUID(old["revision"]),
                hashlib.sha256(canonical(value["issues"]).encode()).hexdigest() + fingerprint,
            )
        )
    return value


def checked(
    content,
    findings,
    regions,
    attempts,
    *,
    observations=None,
    suggestions=None,
    previous=None,
    reviewed=True,
    reviewed_at=None,
):
    fingerprint = content_hash(content)
    value = {
        "version": 1,
        "revision": str(uuid4()),
        "status": "pending",
        "contentHash": fingerprint,
        "reviewedContentHash": fingerprint if reviewed else None,
        "issues": [],
        "regions": copy.deepcopy(regions[:60]),
        "attempts": copy.deepcopy(attempts[:6]),
        "reviewedAt": reviewed_at,
    }
    old_by_id = {i["id"]: i for i in (previous or {}).get("issues", [])}
    for finding in findings[:30]:
        candidate = issue(
            finding["code"],
            finding["field"],
            finding["message"],
            location=finding.get("location", "content"),
            severity=finding.get("severity", "blocking"),
            requires_edit=False,
            seed=fingerprint + canonical(finding),
            source="model",
            region_ids=finding.get("regionIds", []),
        )
        old = old_by_id.get(candidate["id"])
        if old and old.get("state") in {"resolved", "acknowledged"}:
            candidate = {**candidate, "state": old["state"], "resolution": old.get("resolution")}
        value["issues"].append(candidate)
    # A repeated model call is not evidence that an unchanged, already-known
    # discrepancy was fixed. Keep omitted open findings until the teacher resolves
    # them, or changed content receives a new valid source review. Rewording a
    # finding may replace it, but lowering its severity cannot clear a blocker.
    same_content = previous and previous.get("contentHash") == fingerprint
    if same_content and previous.get("sourceResolution", {}).get("contentHash") == fingerprint:
        value["sourceResolution"] = copy.deepcopy(previous["sourceResolution"])
    if previous and (same_content or not reviewed):
        current = value["issues"]
        retained = []
        for old in previous.get("issues", []):
            if old.get("source") != "model" and old["code"] != "REVIEW_ISSUES_TRUNCATED":
                continue
            if old.get("state") in {"resolved", "acknowledged"}:
                if same_content and not any(new["id"] == old["id"] for new in current):
                    retained.append(copy.deepcopy(old))
                continue
            if old.get("state") != "open":
                continue
            covered = any(
                new["code"] == old["code"]
                and new["field"] == old["field"]
                and (old["severity"] != "blocking" or new["severity"] == "blocking")
                for new in current
            )
            if not covered:
                retained.append(copy.deepcopy(old))
        value["issues"] = retained + current
    return project(content, value, observations=observations, suggestions=suggestions)


def record_resolution(old, updated, request, *, actor_id, at):
    """A resolution attests to the submitted content and exact previous quality revision."""
    if str(request.expectedRevision) != old["revision"]:
        raise ApiError(
            "QUALITY_REVIEW_CONFLICT",
            fields=[
                {
                    "field": "qualityReview.expectedRevision",
                    "code": "stale_review",
                    "message": "核对结果已变化，请重新读取后核对，输入已保留。",
                }
            ],
        )
    selected = {str(i) for i in request.issueIds}
    previous = {i["id"]: i for i in old["issues"]}
    if not selected <= set(previous):
        raise ApiError(
            "VALIDATION_ERROR",
            fields=[
                {
                    "field": "qualityReview.issueIds",
                    "code": "unknown_issue",
                    "message": "包含不属于当前质量检查的问题编号。",
                }
            ],
        )
    if (selected or request.confirmSource) and not request.note.strip():
        raise ApiError(
            "VALIDATION_ERROR",
            fields=[
                {
                    "field": "qualityReview.note",
                    "code": "review_note_required",
                    "message": "请说明核对或修正的内容。",
                }
            ],
        )
    value = copy.deepcopy(updated)
    for candidate in value["issues"]:
        if candidate["id"] not in selected:
            continue
        if candidate["requiresEdit"] and candidate["state"] == "open":
            raise ApiError(
                "INVALID_QUESTION",
                fields=[
                    {
                        "field": candidate["field"],
                        "code": candidate["code"],
                        "message": "仍有明确的格式错误，请修改正文后再记录核对。",
                    }
                ],
            )
        candidate["state"] = "acknowledged"
        candidate["resolution"] = {
            "actorId": str(actor_id),
            "at": at,
            "note": request.note.strip(),
            "kind": "teacher_verified",
            "contentHash": value["contentHash"],
        }
    if request.confirmSource:
        value["reviewedContentHash"] = value["contentHash"]
        value["reviewedAt"] = at
        value["issues"] = [i for i in value["issues"] if i["code"] != "SOURCE_REVIEW_REQUIRED"]
        value["sourceResolution"] = {
            "actorId": str(actor_id),
            "at": at,
            "note": request.note.strip(),
            "contentHash": value["contentHash"],
        }
    value["revision"] = str(uuid4())
    value["status"] = _status(value)
    return value


def blocking(quality):
    return [i for i in quality["issues"] if i["state"] == "open" and i["severity"] == "blocking"]


def require_confirmable(quality):
    remaining = blocking(quality)
    if remaining:
        raise ApiError(
            "QUESTION_REVIEW_REQUIRED",
            fields=[
                {"field": i["field"], "code": i["code"], "message": i["message"]}
                for i in remaining[:30]
            ],
        )
