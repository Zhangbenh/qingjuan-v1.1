"""Recognition orchestration. Network work never holds a database transaction or user lock."""

from __future__ import annotations

import copy
import hashlib
import json
import re
import unicodedata
from datetime import timedelta
from decimal import Decimal, DecimalException
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from psycopg.types.json import Jsonb
from pydantic import ValidationError

from ...errors import ApiError
from ..auth.service import timestamp, utcnow
from ..knowledge import repository as knowledge
from ..media import repository as media
from ..media import storage as media_storage
from ..questions.content import to_public, writable
from . import quality_state, storage
from . import repository as repo
from .numbering import clean_numbering
from .provider import QwenProvider
from .quality import (
    crop_boundary_warning,
    neutral_image_alt,
    option_layout_warnings,
    redundant_overview,
)
from .quality_flow import run_quality
from .schemas import VisionResult, json_ready

PROMPT_VERSION = "question-recognition-v13"


def _printed_answer_evidence(evidence, question):
    """Validate a claimed printed-answer marker, without claiming to verify the image itself."""
    if not isinstance(evidence, str):
        return False
    marker = r"(?:参考答案|正确答案|答案|(?i:correct\s+answer|answer))"
    found = re.fullmatch(
        rf"\s*(?:[【\[]\s*{marker}\s*[】\]]\s*[:：]?|{marker}\s*[:：])\s*(.+?)\s*",
        evidence,
        re.DOTALL,
    )
    if found is None:
        return False

    def normalized(value):
        return "".join(unicodedata.normalize("NFKC", value).split())

    answer_text = normalized(found.group(1))
    answer = question.referenceAnswer
    if isinstance(answer, str):
        if question.questionType == "judge":
            aliases = {
                "true": {"true", "正确", "对", "√"},
                "false": {"false", "错误", "错", "×"},
            }
            return answer_text.casefold() in aliases.get(answer, {normalized(answer)})
        return bool(answer.strip()) and answer_text == normalized(answer)
    if not isinstance(answer, list) or not answer or any(not item.strip() for item in answer):
        return False
    parts = re.split(r"[,、;|/]", answer_text.strip("[]()"))
    expected = [normalized(item) for item in answer]
    if question.questionType == "multiple":
        return sorted(parts) == sorted(expected) or (
            all(len(item) == 1 for item in expected) and sorted(answer_text) == sorted(expected)
        )
    return parts == expected


def _hash(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _error(failure):
    if isinstance(failure, ApiError):
        message = failure.message
        if failure.code == "RECOGNITION_INVALID_RESULT" and failure.fields:
            message = failure.fields[0].get("message", message)[:500]
        return {"code": failure.code, "message": message}
    return {
        "code": "DEPENDENCY_UNAVAILABLE",
        "message": "识别服务或文件暂不可用，请核对后主动重试。",
    }


def _text(content):
    return "\n".join(
        block["text"]
        for group in [content["stem"], *(o["content"] for o in content["options"])]
        for block in group
        if block["type"] == "text"
    )


def _image_groups(content):
    return {"stem": content["stem"]} | {
        "option:" + option["id"]: option["content"] for option in content["options"]
    }


def _evidence_anchors(text, observations):
    """Offer finite, server-owned excerpts instead of asking the model to invent quotes."""
    anchors = []
    for line in text.splitlines():
        if not line.strip():
            continue
        for start in range(0, len(line), 1000):
            if len(anchors) >= 40:
                break
            anchors.append(
                {
                    "id": f"text-{len(anchors) + 1}",
                    "source": "printed_text",
                    "text": line[start : start + 1000],
                }
            )
        if len(anchors) >= 40:
            break
    for observation in observations[:20]:
        anchors.append(
            {
                "id": "visual:" + observation["id"],
                "source": "visual_observation",
                "text": observation["text"][:1000],
                "observationId": observation["id"],
            }
        )
    return anchors


def _visual_observations(payload, content):
    """Bind model observations to actual picture locations, never to printed quotations."""
    groups = _image_groups(content)
    observations, seen = [], set()
    for value in (payload or {}).get("visualObservations", [])[:20]:
        if not isinstance(value, dict):
            continue
        identifier, location, text = value.get("id"), value.get("location"), value.get("text")
        if (
            not isinstance(identifier, str)
            or not identifier
            or identifier in seen
            or not isinstance(text, str)
            or not text.strip()
            or len(text) > 2000
        ):
            continue
        media_ids = [b["mediaId"] for b in groups.get(location, []) if b["type"] == "image"]
        if not media_ids:
            continue
        # Previously stored observations are reusable only while those exact pictures
        # remain in the same location in the teacher's current content.
        if value.get("mediaIds") is not None and value["mediaIds"] != media_ids:
            continue
        seen.add(identifier)
        observations.append(
            {"id": identifier, "location": location, "text": text, "mediaIds": media_ids}
        )
    return observations


def _summary(conn, job):
    statuses = [item["status"] for item in job["items"]]
    counts = {row["status"]: row["count"] for row in repo.question_states(conn, job["id"])}
    return {
        "id": str(job["id"]),
        "requestId": str(job["request_id"]),
        "subject": job["subject"],
        "bookId": str(job["book_id"]),
        "status": job["status"],
        "totalImages": len(statuses),
        "succeededImages": sum(bool(i.get("recognitionSucceeded")) for i in job["items"]),
        "failedImages": statuses.count("failed"),
        "discardedImages": statuses.count("discarded"),
        "draftCount": counts.get("draft", 0),
        "activeCount": counts.get("active", 0),
        "createdAt": timestamp(job["created_at"]),
        "updatedAt": timestamp(job["updated_at"]),
    }


class RecognitionService:
    def __init__(self, auth, settings):
        self.auth, self.settings = auth, settings
        self.root = Path(settings.recognition_root)
        self.provider = QwenProvider(settings)

    @property
    def configured(self):
        return bool(
            not self.settings.recognition_archived
            and self.settings.recognition_enabled
            and self.provider.configured
        )

    def require_available(self):
        if self.settings.recognition_archived:
            raise ApiError("RECOGNITION_ARCHIVED")

    def service_status(self):
        return {"configured": self.configured, "model": self.settings.ai_model}

    def detail(self, conn, job):
        return {
            **_summary(conn, job),
            "runId": str(job["run_id"]),
            "runKind": job["run_kind"],
            "items": [
                repo.item_public(job, item, self.settings.external_path_prefix)
                for item in job["items"]
            ],
            "service": self.service_status(),
        }

    def list(self, raw, filters):
        self.require_available()
        with self.auth.authorized(raw, teacher=True, admin=True, touch=False) as (conn, user, _):
            conditions, values = ["teacher_id=%s"], [user["id"]]
            if filters.status is not None:
                conditions.append("status=%s")
                values.append(filters.status)
            if filters.requestId is not None:
                conditions.append("request_id=%s")
                values.append(filters.requestId)
            where = " AND ".join(conditions)
            rows = conn.execute(
                "WITH visible AS (SELECT * FROM public.question_recognition_jobs WHERE "
                + where
                + """) SELECT totals.total,page.* FROM (SELECT count(*) AS total FROM visible) totals
                LEFT JOIN LATERAL (SELECT * FROM visible ORDER BY created_at DESC,id LIMIT %s OFFSET %s) page ON true
                ORDER BY page.created_at DESC,page.id""",
                [*values, filters.pageSize, min((filters.page - 1) * filters.pageSize, 2**63 - 1)],
            ).fetchall()
            return {
                "items": [_summary(conn, row) for row in rows if row["id"] is not None],
                "page": filters.page,
                "pageSize": filters.pageSize,
                "total": rows[0]["total"],
                "service": self.service_status(),
            }

    def read(self, raw, job_id):
        self.require_available()
        with self.auth.authorized(raw, teacher=True, admin=True, touch=False) as (conn, user, _):
            job = repo.find_job(conn, job_id, user["id"])
            if job is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            return self.detail(conn, job)

    def create(self, raw, csrf, model, uploads):
        self.require_available()
        if not self.configured:
            raise ApiError("RECOGNITION_NOT_CONFIGURED")
        if not 1 <= len(uploads) <= 10:
            raise ApiError("VALIDATION_ERROR")
        total = sum(len(data) for _, data in uploads)
        if total > 50 * 1024 * 1024:
            raise ApiError("PAYLOAD_TOO_LARGE")
        prepared = []
        for name, data in uploads:
            if len(data) > self.settings.recognition_max_file_bytes:
                raise ApiError("PAYLOAD_TOO_LARGE")
            metadata, normalized = storage.prepare_source(data, name)
            prepared.append((metadata, data, normalized))
        input_hash = _hash(
            {
                "subject": model.subject,
                "bookId": str(model.bookId),
                "images": [m["sha256"] for m, _, _ in prepared],
            }
        )
        finished = False
        try:
            with self.auth.authorized(raw, csrf, check_write=True, teacher=True, admin=True) as (conn, user, _):
                existing = repo.request_job(conn, user["id"], model.requestId)
                if existing is not None:
                    if existing["input_hash"] != input_hash:
                        raise ApiError("RECOGNITION_CONFLICT")
                    return self.detail(conn, existing), True
                book = conn.execute(
                    "SELECT * FROM public.knowledge_nodes WHERE id=%s FOR SHARE", (model.bookId,)
                ).fetchone()
                if (
                    not book
                    or book["node_type"] != "book"
                    or book["subject"] != model.subject
                    or book["status"] != "active"
                ):
                    raise ApiError("INVALID_KNOWLEDGE_SELECTION")
                pending = conn.execute(
                    "SELECT count(*) AS n FROM public.question_recognition_jobs WHERE teacher_id=%s AND status IN('queued','running')",
                    (user["id"],),
                ).fetchone()["n"]
                if pending >= 5:
                    raise ApiError("RATE_LIMITED", retry_after=5)
                job_id = uuid5(
                    NAMESPACE_URL, f"qingjuan:recognition:{user['id']}:{model.requestId}"
                )
                files, items = [], []
                for index, (metadata, data, normalized) in enumerate(prepared):
                    item_key = f"image-{index + 1:03}"
                    file_id = uuid5(job_id, item_key + ":" + metadata["sha256"])
                    key = f"{job_id}/{input_hash}/{file_id}.{metadata['extension']}"
                    normalized_key = (
                        f"{job_id}/{input_hash}/{file_id}.normalized.{metadata['normalizedExt']}"
                    )
                    storage.write_private(self.root, key, data)
                    storage.write_private(self.root, normalized_key, normalized)
                    files.append(
                        {
                            **metadata,
                            "fileId": str(file_id),
                            "itemKey": item_key,
                            "storageKey": key,
                            "normalizedStorageKey": normalized_key,
                        }
                    )
                    items.append(
                        {
                            "itemKey": item_key,
                            "fileId": str(file_id),
                            "fileName": metadata["fileName"],
                            "status": "pending",
                            "questionId": None,
                            "originalResult": None,
                            "latestResult": None,
                            "suggestions": [],
                            "warnings": [],
                            "error": None,
                            "answerSource": None,
                            "basedOnUpdatedAt": None,
                            "recognitionSucceeded": False,
                        }
                    )
                job = repo.insert_job(
                    conn,
                    {
                        "id": job_id,
                        "teacher_id": user["id"],
                        "request_id": model.requestId,
                        "subject": model.subject,
                        "book_id": model.bookId,
                        "input_hash": input_hash,
                        "source_files": files,
                        "items": items,
                        "run_id": uuid4(),
                    },
                )
                result = self.detail(conn, job)
                finished = True
            return result, False
        except (OSError, ValueError):
            # Stable immutable files are retained on all unknown results for an original request retry.
            raise ApiError("DEPENDENCY_UNAVAILABLE") from None
        except Exception as failure:
            if finished and not isinstance(failure, ApiError):
                raise ApiError("DEPENDENCY_UNAVAILABLE") from None
            raise

    def file(self, raw, job_id, file_id):
        self.require_available()
        with self.auth.authorized(raw, teacher=True, admin=True, touch=False) as (conn, user, _):
            job = repo.find_job(conn, job_id, user["id"])
            if job is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            source = next((f for f in job["source_files"] if f["fileId"] == str(file_id)), None)
            if source is None:
                raise ApiError("RESOURCE_NOT_FOUND")
        try:
            data = storage.read_private(self.root, source["storageKey"], source["sizeBytes"])
            if hashlib.sha256(data).hexdigest() != source["sha256"]:
                raise ApiError("DEPENDENCY_UNAVAILABLE")
            return data, source["mimeType"], source["fileName"]
        except (OSError, ValueError):
            raise ApiError("DEPENDENCY_UNAVAILABLE") from None

    def run(self, raw, csrf, job_id, model):
        self.require_available()
        if not self.configured:
            raise ApiError("RECOGNITION_NOT_CONFIGURED")
        with self.auth.authorized(raw, csrf, check_write=True, teacher=True, admin=True) as (conn, user, _):
            job = repo.lock_job(conn, job_id, user["id"])
            fingerprint = _hash(
                {"mode": model.mode, "itemKeys": sorted(model.itemKeys) if model.itemKeys else None}
            )
            requests = job["items"][0].get("runRequests", [])
            replay = next((r for r in requests if r["requestId"] == str(model.requestId)), None)
            if replay:
                if replay["fingerprint"] != fingerprint:
                    raise ApiError("RECOGNITION_CONFLICT")
                return self.detail(conn, job)
            repo.check_token(job, model.expectedUpdatedAt)
            if (
                job["status"] == "running"
                and job["lease_expires_at"]
                and job["lease_expires_at"] > utcnow()
            ):
                raise ApiError("STATE_CONFLICT")
            keys = model.itemKeys
            if keys is not None and len(keys) != len(set(keys)):
                raise ApiError("VALIDATION_ERROR")
            if keys is None:
                keys = (
                    [i["itemKey"] for i in job["items"] if i["status"] == "failed"]
                    if model.mode == "retry_failed"
                    else [i["itemKey"] for i in job["items"] if i["status"] != "discarded"]
                )
            by_key = {i["itemKey"]: i for i in job["items"]}
            if (
                not keys
                or not set(keys) <= set(by_key)
                or any(by_key[k]["status"] == "discarded" for k in keys)
            ):
                raise ApiError("STATE_CONFLICT")
            if model.mode == "retry_failed" and any(by_key[k]["status"] != "failed" for k in keys):
                raise ApiError("STATE_CONFLICT")
            if model.mode in {"knowledge", "quality"} and any(
                not by_key[k].get("questionId") for k in keys
            ):
                raise ApiError("STATE_CONFLICT")
            if len(requests) >= 100:
                raise ApiError("STATE_CONFLICT")
            run_id = uuid4()
            requests.append(
                {
                    "requestId": str(model.requestId),
                    "fingerprint": fingerprint,
                    "runId": str(run_id),
                }
            )
            job["items"][0]["runRequests"] = requests
            for key in keys:
                by_key[key]["status"] = "pending"
                by_key[key]["error"] = None
            job = conn.execute(
                """UPDATE public.question_recognition_jobs SET status='queued',items=%s,run_id=%s,run_kind=%s,
                run_item_keys=%s,lease_expires_at=NULL,error_json=NULL WHERE id=%s RETURNING *""",
                (Jsonb(job["items"]), run_id, model.mode, Jsonb(keys), job_id),
            ).fetchone()
            return self.detail(conn, job)

    @staticmethod
    def _actor(conn, teacher_id, *, require_active=True):
        user = conn.execute(
            "SELECT id,role,status FROM public.users WHERE id=%s FOR UPDATE", (teacher_id,)
        ).fetchone()
        if not user or user["role"] != "teacher":
            raise ApiError("FORBIDDEN")
        if require_active and user["status"] != "active":
            raise ApiError("ACCOUNT_DISABLED")
        return user

    def _claim(self):
        if not self.configured:
            return None
        with self.auth.db.transaction() as conn:
            candidate = conn.execute("""SELECT j.id,j.teacher_id FROM public.question_recognition_jobs j
                JOIN public.users u ON u.id=j.teacher_id WHERE u.role='teacher' AND u.status='active'
                AND (j.status='queued' OR (j.status='running' AND j.lease_expires_at<clock_timestamp()))
                ORDER BY j.created_at,j.id LIMIT 1""").fetchone()
        if candidate is None:
            return None
        with self.auth.db.transaction() as conn:
            self._actor(conn, candidate["teacher_id"])
            job = repo.lock_job(conn, candidate["id"], candidate["teacher_id"])
            if job["status"] == "running":
                if job["lease_expires_at"] is None or job["lease_expires_at"] >= utcnow():
                    return None
                for item in job["items"]:
                    if item["status"] == "running":
                        item["status"] = "failed"
                        item["error"] = {
                            "code": "INTERRUPTED",
                            "message": "上次识别中断，原图保留，请主动重试。",
                        }
                repo.update_items(conn, job["id"], job["items"], release=True)
                return None
            if job["status"] != "queued":
                return None
            item = next((i for i in job["items"] if i["status"] == "pending"), None)
            if item is None:
                repo.update_items(conn, job["id"], job["items"], release=True)
                return None
            item["status"] = "running"
            job = conn.execute(
                """UPDATE public.question_recognition_jobs SET status='running',items=%s,
                lease_expires_at=%s,attempt_count=attempt_count+1 WHERE id=%s RETURNING *""",
                (
                    Jsonb(job["items"]),
                    utcnow()
                    + timedelta(
                        seconds=max(
                            self.settings.provider_timeout * 3
                            + self.settings.recognition_quality_budget_seconds
                            + 120,
                            480,
                        )
                    ),
                    job["id"],
                ),
            ).fetchone()
            return copy.deepcopy(job), copy.deepcopy(item)

    def _normalize(self, payload, subject, normalized, job, item):
        try:
            result = VisionResult.model_validate(payload)
        except ValidationError:
            raise ApiError("RECOGNITION_INVALID_RESULT") from None
        if not result.singleQuestion or result.question is None:
            raise ApiError(
                "RECOGNITION_INVALID_RESULT",
                fields=[
                    {
                        "field": "image",
                        "code": "unsupported_layout",
                        "message": result.unsupportedReason
                        or "仅支持一图一道独立题，请裁切后重试。",
                    }
                ],
            )
        regions = {r.id: r for r in result.regions}
        if len(regions) != len(result.regions):
            raise ApiError("RECOGNITION_INVALID_RESULT")
        q = result.question
        if len({o.id for o in q.options}) != len(q.options):
            raise ApiError("RECOGNITION_INVALID_RESULT")

        # Location belongs to each image block. Legacy IDs remain readable, but
        # neither unused legacy coordinates nor block order can guess placement.
        def box_key(values):
            return tuple(0.0 if value == 0 else value for value in values)

        registered = {r.id: (box_key(r.bbox), r.alt) for r in result.regions}
        locations, inline_boxes = {}, set()
        image_blocks = [
            block
            for group in [q.stem, *(option.content for option in q.options)]
            for block in group
            if block.type == "image"
        ]
        for block in image_blocks:
            if block.bbox is None:
                if block.regionId not in registered:
                    raise ApiError("RECOGNITION_INVALID_RESULT")
                identifier = block.regionId
                box, alt = registered[identifier]
            else:
                box = box_key(block.bbox)
                inline_boxes.add(box)
                identifier = block.regionId or "inline-" + _hash(box)[:32]
                if identifier in registered and registered[identifier][0] != box:
                    raise ApiError("RECOGNITION_INVALID_RESULT")
                registered.setdefault(identifier, (box, block.alt))
                alt = registered[identifier][1]
            locations[id(block)] = (box, block.alt or alt)
        # Recover an explicitly incomplete draft when the model emits four option
        # pictures plus their containing overview. The original overview remains in
        # the task's raw result/source, with a visible review warning. Never apply
        # this to five independent pictures or infer missing option positions.
        overview = redundant_overview(q, locations, normalized=normalized)
        overview_warnings = []
        if overview:
            q.stem = [block for block in q.stem if id(block) not in overview]
            active_boxes = {box for key, (box, _) in locations.items() if key not in overview}
            registered = {
                key: value for key, value in registered.items() if value[0] in active_boxes
            }
            inline_boxes &= active_boxes
            overview_warnings.append(
                "模型同时生成了各选项图及覆盖它们的总览，草稿暂保留各选项图；"
                "请对照原图补齐可能的公共说明后再确认。"
            )
        different_boxes = {box for box, _ in registered.values()}
        if len(different_boxes) > 4:
            raise ApiError("RECOGNITION_INVALID_RESULT")
        crop_identities = {
            box: (
                "inline-" + _hash(box)[:32]
                if box in inline_boxes
                else min(key for key, (value, _) in registered.items() if value == box)
            )
            for box in different_boxes
        }
        used, crops, crops_by_box = set(), [], {}

        crop_warnings = []

        def blocks(values, location):
            converted = []
            for block in values:
                if block.type == "text":
                    converted.append({"type": "text", "text": block.text})
                    continue
                box, _alt = locations[id(block)]
                if box not in used:
                    data = storage.crop_bytes(normalized, box)
                    warning = crop_boundary_warning(normalized, box)
                    if warning:
                        crop_warnings.append(f"{neutral_image_alt(location)}：{warning}")
                    media_id = uuid5(
                        job["id"],
                        f"crop:{item['itemKey']}:{crop_identities[box]}:{hashlib.sha256(data).hexdigest()}",
                    )
                    crops.append(
                        {
                            "id": media_id,
                            "data": data,
                            "name": f"识别配图-{item['itemKey']}-{len(crops) + 1}.png",
                        }
                    )
                    crops_by_box[box] = crops[-1]
                    used.add(box)
                crop = crops_by_box[box]
                # Model-generated explanations are not trusted printed captions. Keep
                # them in the raw teacher-only result, not in the student-facing image.
                converted.append(
                    {
                        "type": "image",
                        "mediaId": str(crop["id"]),
                        "alt": neutral_image_alt(location),
                    }
                )
            return converted

        warnings = [*overview_warnings, *option_layout_warnings(q)]
        answer_source = result.answerSource
        if q.referenceAnswer is None:
            answer_source = "unknown"
        elif answer_source == "extracted" and not _printed_answer_evidence(
            result.answerEvidence, q
        ):
            answer_source = "ai_suggested"
            warnings.append(
                "未核实原图中的明确答案标记及对应原文，参考答案已标为AI建议，请教师对照原图校对。"
            )
        content = {
            "questionType": q.questionType,
            "subject": subject,
            "stem": blocks(q.stem, "stem"),
            "options": [
                {"id": o.id, "content": blocks(o.content, "option:" + o.id)} for o in q.options
            ],
            "blankCount": 0 if q.questionType not in {None, "blank"} else q.blankCount,
            "referenceAnswer": None if answer_source == "unknown" else q.referenceAnswer,
            "rubric": q.rubric,
            "knowledgePointIds": [],
        }
        content = clean_numbering(content)
        if not any(block["type"] == "image" or block["text"].strip() for block in content["stem"]):
            raise ApiError("RECOGNITION_INVALID_RESULT")
        missing_regions = {
            key for key, region in regions.items() if box_key(region.bbox) not in used
        }
        if missing_regions:
            missing = "、".join(sorted(missing_regions))
            warnings.append(
                f"识别到配图区域（{missing}），但未标明位于题干或哪个选项，未自动加入题面。"
                "请对照原图补齐配图后再确认，系统不会猜测图片位置。"
            )
        score = q.defaultScore
        if score is not None:
            try:
                valid = (
                    score.is_finite()
                    and 0 < score <= Decimal("999999.99")
                    and score == score.quantize(Decimal(".01"))
                )
            except DecimalException:
                valid = False
            if not valid:
                score = None
                warnings.append("识别分值无效，已留空，需教师填写。")
        # Keep actionable local checks visible even if the model fills its warning allowance.
        return (
            content,
            score,
            crops,
            answer_source,
            [*warnings, *crop_warnings, *result.warnings][:30],
        )

    def _suggestions(self, text, candidates, observations=None):
        observations = observations or []
        anchors = _evidence_anchors(text, observations)
        anchors_by_id = {a["id"]: a for a in anchors}
        diagnostics = {
            "candidateCount": len(candidates),
            "candidates": [{k: c[k] for k in ("pointId", "name", "lesson")} for c in candidates],
            "rawResult": None,
            "rejected": [],
            "status": "no_candidates" if not candidates else "completed",
            "anchors": anchors,
        }
        if not candidates:
            return [], ["未检索到本册可用知识点，请教师手工选择。"], diagnostics
        try:
            payload = self.provider.match(
                text, candidates, visual_observations=observations, evidence_anchors=anchors
            )
        except Exception:  # noqa: BLE001 -- recommendation failure must retain the recognized draft
            diagnostics["status"] = "unavailable"
            return [], ["知识点推荐暂不可用，草稿已保留，可手工选择或主动重新推荐。"], diagnostics
        try:
            raw = json_ready(payload)
            if len(json.dumps(raw, ensure_ascii=False, allow_nan=False).encode()) <= 256 * 1024:
                diagnostics["rawResult"] = raw
        except (TypeError, ValueError, RecursionError):
            pass
        if not isinstance(payload, dict) or not isinstance(payload.get("suggestions"), list):
            diagnostics["status"] = "invalid_response"
            return [], ["知识点建议格式无效，请手工核对。"], diagnostics
        allowed = {c["pointId"]: c for c in candidates}
        observation_by_id = {o["id"]: o for o in observations}
        result, seen = [], set()
        warnings = (
            ["模型建议超过20项，已限制候选数量，请教师核对。"]
            if len(payload["suggestions"]) > 20
            else []
        )
        rejection_messages = {
            "invalid_item": "建议不是合法对象",
            "unknown_point": "编号不在本次启用知识点候选中",
            "duplicate_point": "知识点重复",
            "invalid_reason": "推荐理由为空或过长",
            "invalid_evidence": "依据为空或过长",
            "unknown_evidence_source": "依据来源无效",
            "printed_evidence_not_found": "原文依据不是题目文字中的原句",
            "unknown_observation": "视觉依据没有对应图片观察",
            "visual_evidence_not_found": "视觉依据不是对应图片观察中的原句",
            "unknown_evidence_anchor": "依据编号不在本次提供的原文或图片观察片段中",
        }
        for index, candidate in enumerate(payload["suggestions"][:20]):
            code = None
            if not isinstance(candidate, dict):
                code = "invalid_item"
            else:
                # Only the server's own anchor decides quotation and source. Legacy
                # suggestions without an anchor still pass the exact-evidence checks.
                if "evidenceId" in candidate:
                    anchor_id = candidate["evidenceId"]
                    anchor = anchors_by_id.get(anchor_id) if isinstance(anchor_id, str) else None
                    if anchor is None:
                        code = "unknown_evidence_anchor"
                    else:
                        candidate = {
                            **candidate,
                            "evidence": anchor["text"],
                            "evidenceSource": anchor["source"],
                            "observationId": anchor.get("observationId"),
                        }
                point, evidence, reason = (
                    candidate.get(k) for k in ("pointId", "evidence", "reason")
                )
                source = candidate.get("evidenceSource", "printed_text")
                observation_id = candidate.get("observationId")
                if code:
                    pass
                elif not isinstance(point, str) or point not in allowed:
                    code = "unknown_point"
                elif point in seen:
                    code = "duplicate_point"
                elif not isinstance(reason, str) or not reason.strip() or len(reason) > 500:
                    code = "invalid_reason"
                elif not isinstance(evidence, str) or not evidence.strip() or len(evidence) > 1000:
                    code = "invalid_evidence"
                elif not isinstance(source, str) or source not in {
                    "printed_text",
                    "visual_observation",
                }:
                    code = "unknown_evidence_source"
                elif source == "printed_text" and evidence not in text:
                    code = "printed_evidence_not_found"
                elif source == "visual_observation":
                    observation = (
                        observation_by_id.get(observation_id)
                        if isinstance(observation_id, str)
                        else None
                    )
                    if observation is None:
                        code = "unknown_observation"
                    elif evidence not in observation["text"]:
                        code = "visual_evidence_not_found"
            if code:
                message = rejection_messages[code]
                diagnostics["rejected"].append({"index": index, "code": code, "message": message})
                warnings.append(f"知识点建议第{index + 1}项未采用：{message}。")
                continue
            seen.add(point)
            suggestion = {
                "pointId": point,
                "name": allowed[point]["name"],
                "reason": reason,
                "evidence": evidence,
                "evidenceSource": source,
            }
            if source == "visual_observation":
                suggestion["observationId"] = observation_id
            if "evidenceId" in candidate:
                suggestion["evidenceId"] = candidate["evidenceId"]
            result.append(suggestion)
        return result, warnings[:30], diagnostics

    def _store_crops(self, conn, crops, teacher_id):
        for crop in crops:
            try:
                key = media_storage.store_original(
                    self.settings.media_root, crop["id"], "png", crop["data"]
                )
            except FileExistsError:
                key = f"{crop['id'].hex[:2]}/{crop['id']}.png"
                if (
                    media_storage.read_original(self.settings.media_root, key, len(crop["data"]))
                    != crop["data"]
                ):
                    raise ApiError("DEPENDENCY_UNAVAILABLE") from None
            existing = media.find_media(conn, crop["id"])
            if existing:
                if (
                    existing["uploaded_by"] != teacher_id
                    or existing["storage_key"] != key
                    or existing["size_bytes"] != len(crop["data"])
                ):
                    raise ApiError("DEPENDENCY_UNAVAILABLE")
            else:
                media.insert_media(
                    conn,
                    {
                        "id": crop["id"],
                        "original_name": crop["name"],
                        "storage_key": key,
                        "mime_type": "image/png",
                        "size_bytes": len(crop["data"]),
                        "uploaded_by": teacher_id,
                    },
                )

    def _answer(self, content, normalized, mime):
        """Try one explicit inference for a missing answer; never fabricate a known value."""
        from .answer import validate_answer

        if content["questionType"] is None:
            return (
                None,
                "题型尚未确定，无法补充参考答案，请先校对题型。",
                {"status": "unknown_type"},
            )
        try:
            payload = self.provider.solve(normalized, mime, content)
            result = validate_answer(content, payload)
        except Exception:  # noqa: BLE001 -- a failed extra inference must preserve the draft
            return (
                None,
                "AI补充解答暂不可用，参考答案已留空，请核对后手工补充。",
                {"status": "unavailable"},
            )
        if result is None:
            return (
                None,
                "AI补充答案不符合本题选项或题型规则，未采用，请手工核对。",
                {"status": "invalid_result"},
            )
        answer = result["referenceAnswer"]
        if answer is None:
            return None, "AI暂未确定参考答案：" + result["reason"], {"status": "unknown", **result}
        return (
            answer,
            "参考答案由AI补充解答，待教师核对：" + result["reason"],
            {"status": "suggested", **result},
        )

    def run_once(self):
        claimed = self._claim()
        if claimed is None:
            return 0
        job, item = claimed
        raw_result = None
        answer_attempt = None
        try:
            source = next(s for s in job["source_files"] if s["itemKey"] == item["itemKey"])
            based_on = None
            if job["run_kind"] in {"knowledge", "quality"}:
                with self.auth.db.transaction() as conn:
                    self._actor(conn, job["teacher_id"])
                    current = repo.find_job(conn, job["id"], job["teacher_id"])
                    if current is None or current["run_id"] != job["run_id"]:
                        return 1
                    record = conn.execute(
                        "SELECT * FROM public.questions WHERE id=%s AND created_by=%s",
                        (UUID(item["questionId"]), job["teacher_id"]),
                    ).fetchone()
                    if record is None:
                        raise ApiError("RESOURCE_NOT_FOUND")
                    content = writable(to_public(knowledge.attach(conn, [record])[0]))
                    score = record["default_score"]
                    based_on = timestamp(record["updated_at"])
                crops = []
                raw_result = item.get("lastRecognitionResult") or item.get("originalResult")
                answer_source = item.get("answerSource") or "unknown"
                warnings = []
                observations = _visual_observations(item, content)
            else:
                # Bind a new suggestion to the question version at inference start, not the
                # later version that a teacher may save while the network call is running.
                with self.auth.db.transaction() as conn:
                    self._actor(conn, job["teacher_id"])
                    previous_before_call = conn.execute(
                        "SELECT updated_at FROM public.questions WHERE recognition_job_id=%s AND source_item_key=%s",
                        (job["id"], item["itemKey"]),
                    ).fetchone()
                    if previous_before_call is not None:
                        based_on = timestamp(previous_before_call["updated_at"])
                normalized = storage.read_private(
                    self.root, source["normalizedStorageKey"], source["normalizedSize"]
                )
                raw_result = self.provider.recognize(normalized, source["normalizedMime"])
                content, score, crops, answer_source, warnings = self._normalize(
                    raw_result, job["subject"], normalized, job, item
                )
                if content["referenceAnswer"] is None:
                    answer, warning, answer_attempt = self._answer(
                        content, normalized, source["normalizedMime"]
                    )
                    content["referenceAnswer"] = answer
                    answer_source = "ai_suggested" if answer is not None else "unknown"
                    warnings.insert(0, warning)
                observations = _visual_observations(raw_result, content)
            if job["run_kind"] in {"knowledge", "quality"}:
                # Existing teacher-owned content is only a suggestion input, never overwritten.
                current_images = {}
                if job["run_kind"] == "quality":
                    from ..questions.content import media_ids

                    try:
                        with self.auth.db.transaction() as conn:
                            self._actor(conn, job["teacher_id"])
                            metadata = [
                                media.find_media(conn, identifier)
                                for identifier in media_ids(content)
                            ]
                        for record in metadata:
                            if record:
                                current_images[str(record["id"])] = media_storage.read_original(
                                    self.settings.media_root,
                                    record["storage_key"],
                                    record["size_bytes"],
                                )
                    except (OSError, ValueError, ApiError):
                        current_images = {}  # provider requires every actual picture, otherwise review stays pending
            else:
                current_images = {str(c["id"]): c["data"] for c in crops}
            if job["run_kind"] == "quality":
                suggestions = item.get("suggestions") or []
                knowledge_diagnostics = item.get("knowledgeDiagnostics")
            else:
                with self.auth.db.transaction() as conn:
                    self._actor(conn, job["teacher_id"])
                    candidates = repo.candidate_points(
                        conn,
                        job["book_id"],
                        job["subject"],
                        _text(content) + "\n" + "\n".join(o["text"] for o in observations),
                    )
                suggestions, extra_warnings, knowledge_diagnostics = self._suggestions(
                    _text(content), candidates, observations
                )
                warnings.extend(extra_warnings)
                content["knowledgePointIds"] = [s["pointId"] for s in suggestions]
            quality_result = None
            if job["run_kind"] != "knowledge":
                before_answer = content["referenceAnswer"]
                quality_result = run_quality(
                    self.provider,
                    self.settings,
                    normalized
                    if job["run_kind"] != "quality"
                    else storage.read_private(
                        self.root, source["normalizedStorageKey"], source["normalizedSize"]
                    ),
                    source["normalizedMime"],
                    content,
                    raw_result,
                    job_id=job["id"],
                    item_key=item["itemKey"],
                    observations=observations,
                    suggestions=suggestions,
                    current_images=current_images,
                    known_regions=(item.get("quality") or {}).get("regions", [])
                    if based_on is not None
                    else None,
                    previous=item.get("quality"),
                )
                content = quality_result["content"]
                crops.extend(quality_result["crops"])
                if content["referenceAnswer"] != before_answer:
                    answer_source = (
                        "ai_suggested" if content["referenceAnswer"] is not None else "unknown"
                    )
                # Evidence bound to a replaced picture or changed text must not prefill a point.
                observations = _visual_observations({"visualObservations": observations}, content)
                observation_ids = {o["id"] for o in observations}
                suggestions = [
                    s
                    for s in suggestions
                    if (
                        s.get("evidenceSource", "printed_text") == "printed_text"
                        and s["evidence"] in _text(content)
                    )
                    or (
                        s.get("evidenceSource") == "visual_observation"
                        and s.get("observationId") in observation_ids
                    )
                ]
                if job["run_kind"] != "quality":
                    content["knowledgePointIds"] = [s["pointId"] for s in suggestions]
                quality_result["quality"] = quality_state.project(
                    content,
                    quality_result["quality"],
                    observations=observations,
                    suggestions=suggestions,
                )
            with self.auth.db.transaction() as conn:
                self._actor(conn, job["teacher_id"])
                current = repo.lock_job(conn, job["id"], job["teacher_id"])
                entry = next(i for i in current["items"] if i["itemKey"] == item["itemKey"])
                if current["run_id"] != job["run_id"] or entry["status"] != "running":
                    return 1
                previous = repo.find_question_for_item(conn, job["id"], item["itemKey"])
                if previous is None and entry.get("discardedQuestionId"):
                    entry["status"] = "discarded"
                    repo.update_items(conn, job["id"], current["items"], release=True)
                    return 1
                if content["knowledgePointIds"]:
                    try:
                        knowledge.validate_selection(
                            conn, content["knowledgePointIds"], job["subject"]
                        )
                    except ApiError:
                        content["knowledgePointIds"] = []
                        warnings.append("推荐后目录发生变化，知识点已留空，请教师重新选择。")
                self._store_crops(conn, crops, job["teacher_id"])
                existed = previous is not None
                if previous is None:
                    from ..questions.service import create_draft_record

                    previous = create_draft_record(
                        conn,
                        job["teacher_id"],
                        content,
                        score,
                        recognition_job_id=job["id"],
                        source_item_key=item["itemKey"],
                    )
                    from ..admin_accounts.audit import write_audit

                    write_audit(
                        conn,
                        job["teacher_id"],
                        "question.recognize",
                        "question",
                        previous["id"],
                        {"jobId": str(job["id"])},
                    )
                if based_on is None:
                    based_on = timestamp(previous["updated_at"])
                latest = {
                    "content": json_ready(content),
                    "defaultScore": float(score) if score is not None else None,
                }
                actual_content = writable(to_public(knowledge.attach(conn, [previous])[0]))
                actual_observations, actual_suggestions = observations, suggestions
                actual_knowledge_diagnostics = knowledge_diagnostics
                if job["run_kind"] == "quality":
                    # A repaired crop belongs only to the proposal. Rebind the
                    # current entry's evidence to the teacher's actual saved
                    # content, not to proposal media that were never adopted.
                    actual_observations = _visual_observations(entry, actual_content)
                    actual_observation_ids = {o["id"] for o in actual_observations}
                    actual_suggestions = [
                        s
                        for s in entry.get("suggestions") or []
                        if (
                            s.get("evidenceSource", "printed_text") == "printed_text"
                            and s["evidence"] in _text(actual_content)
                        )
                        or (
                            s.get("evidenceSource") == "visual_observation"
                            and s.get("observationId") in actual_observation_ids
                        )
                    ]
                    actual_knowledge_diagnostics = entry.get("knowledgeDiagnostics")
                entry.update(
                    status="succeeded",
                    questionId=str(previous["id"]),
                    latestResult=latest,
                    suggestions=actual_suggestions,
                    warnings=warnings[:30],
                    error=None,
                    answerSource=answer_source,
                    basedOnUpdatedAt=based_on,
                    recognitionSucceeded=True,
                    model=self.settings.ai_model,
                    promptVersion=PROMPT_VERSION,
                    visualObservations=actual_observations,
                    knowledgeDiagnostics=actual_knowledge_diagnostics,
                )
                if quality_result is not None:
                    proposed_quality = quality_result["quality"]
                    entry["qualityDiagnostics"] = json_ready(quality_result["diagnostics"])
                    entry["suggestedQuality"] = proposed_quality
                    # A quality proposal for a different content hash never clears actual findings.
                    if (
                        not existed
                        or quality_state.content_hash(actual_content)
                        == proposed_quality["contentHash"]
                    ):
                        entry["quality"] = quality_state.project(
                            actual_content,
                            proposed_quality,
                            observations=actual_observations,
                            suggestions=actual_suggestions,
                        )
                    else:
                        entry["quality"] = quality_state.project(
                            actual_content,
                            entry.get("quality"),
                            observations=actual_observations,
                            suggestions=actual_suggestions,
                            seed=f"{job['id']}:{item['itemKey']}",
                        )
                else:
                    entry["quality"] = quality_state.project(
                        actual_content,
                        entry.get("quality"),
                        observations=actual_observations,
                        suggestions=actual_suggestions,
                        seed=f"{job['id']}:{item['itemKey']}",
                    )
                if job["run_kind"] not in {"knowledge", "quality"}:
                    entry["lastRecognitionResult"] = json_ready(raw_result)
                    entry["answerAttempt"] = json_ready(answer_attempt)
                if entry.get("originalResult") is None:
                    entry["originalResult"] = json_ready(raw_result)
                repo.update_items(conn, job["id"], current["items"], release=True)
            return 1
        except Exception as failure:  # noqa: BLE001 -- every item failure is recorded with redacted fields
            self._fail(job, item, failure, raw_result=raw_result)
            return 1

    def _fail(self, job, item, failure, *, raw_result=None):
        # An unknown COMMIT response is checked against the actual source row before any failure label.
        try:
            with self.auth.db.transaction() as conn:
                self._actor(conn, job["teacher_id"], require_active=False)
                current = repo.lock_job(conn, job["id"], job["teacher_id"])
                entry = next(i for i in current["items"] if i["itemKey"] == item["itemKey"])
                if current["run_id"] != job["run_id"] or entry["status"] != "running":
                    return
                if isinstance(raw_result, dict):
                    try:
                        diagnostics = json_ready(raw_result)
                        diagnostic_size = len(
                            json.dumps(diagnostics, ensure_ascii=False, allow_nan=False).encode()
                        )
                    except (TypeError, ValueError, RecursionError):
                        diagnostics, diagnostic_size = None, 1024 * 1024 + 1
                    if diagnostic_size <= 1024 * 1024:
                        if entry.get("originalResult") is None:
                            entry["originalResult"] = diagnostics
                        else:
                            entry["lastFailedResult"] = diagnostics
                question = repo.find_question_for_item(conn, job["id"], item["itemKey"])
                if question is not None and not entry.get("questionId"):
                    entry.update(
                        status="succeeded",
                        questionId=str(question["id"]),
                        recognitionSucceeded=True,
                        error=None,
                    )
                else:
                    entry.update(status="failed", error=_error(failure))
                repo.update_items(conn, job["id"], current["items"], release=True)
        except Exception:  # noqa: BLE001 -- unknown commit keeps its lease for later safe recovery
            # Leave the lease in place; restart recovery will report interrupted work, never re-bill it silently.
            return
