"""Parse confirm and kp-add plans. No database access."""

import csv
import hashlib
import json
import re
from dataclasses import dataclass
from io import StringIO
from pathlib import Path
from uuid import UUID

from pydantic import ValidationError

from ..modules.knowledge.schemas import NodeCreate
from .safety import OpsRefusal, parse_time

_PLAN_BYTES = 1_048_576
_CONFIRM_COLUMNS = {"questionId", "knowledgePointIds", "expectedUpdatedAt"}
_POINT_FORBIDDEN = {"id", "nodeId", "expectedUpdatedAt"}
_APPROVAL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")


@dataclass(frozen=True)
class ConfirmEntry:
    question_id: UUID
    point_ids: tuple
    expected_updated_at: str


@dataclass(frozen=True)
class KnowledgePlan:
    approval_id: str
    approved_at: str
    points: tuple


def _read_bytes(path):
    file = Path(path)
    if not file.is_file():
        raise OpsRefusal("PLAN_INVALID", "计划文件不存在。")
    try:
        payload = file.read_bytes()
    except OSError:
        raise OpsRefusal("PLAN_INVALID", "计划文件不存在。") from None
    if len(payload) > _PLAN_BYTES:
        raise OpsRefusal("PLAN_INVALID", "计划文件过大。")
    return payload


def plan_sha256(payload):
    return hashlib.sha256(payload).hexdigest()


def _uuid(value, message):
    try:
        return UUID(str(value))
    except (TypeError, ValueError):
        raise OpsRefusal("PLAN_INVALID", message) from None


def load_confirm_plan(path):
    payload = _read_bytes(path)
    try:
        text = payload.decode("utf-8-sig")
    except UnicodeError:
        raise OpsRefusal("PLAN_INVALID", "计划文件不是 UTF-8 文本。") from None
    reader = csv.DictReader(StringIO(text))
    if reader.fieldnames is None or set(reader.fieldnames) != _CONFIRM_COLUMNS:
        raise OpsRefusal(
            "PLAN_INVALID",
            "确认计划只能包含 questionId、knowledgePointIds、expectedUpdatedAt 三列。",
        )
    entries = []
    seen = set()
    for raw in reader:
        question_id = _uuid(raw.get("questionId"), "计划中的题目编号不是 UUID。")
        if question_id in seen:
            raise OpsRefusal(
                "PLAN_INVALID", "计划中的题目编号重复。", questionIds=[str(question_id)]
            )
        seen.add(question_id)
        token = raw.get("expectedUpdatedAt") or ""
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z", token):
            raise OpsRefusal("PLAN_INVALID", "计划中的更新时间令牌无效。")
        points = []
        for piece in (raw.get("knowledgePointIds") or "").split(";"):
            piece = piece.strip()
            if not piece:
                continue
            points.append(_uuid(piece, "计划中的知识点编号不是 UUID。"))
        if len(points) != len(set(points)):
            raise OpsRefusal(
                "PLAN_INVALID", "计划中的知识点编号重复。", questionIds=[str(question_id)]
            )
        if not points or len(points) > 20:
            raise OpsRefusal(
                "PLAN_INVALID",
                "每道草稿要列出 1—20 个知识点。",
                questionIds=[str(question_id)],
            )
        entries.append(ConfirmEntry(question_id, tuple(points), token))
    if not entries or len(entries) > 100:
        raise OpsRefusal("PLAN_INVALID", "确认计划需要 1—100 道草稿。")
    return tuple(entries), plan_sha256(payload)


def load_point_plan(path):
    payload = _read_bytes(path)
    try:
        document = json.loads(payload.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        raise OpsRefusal("PLAN_INVALID", "知识点计划不是有效 JSON。") from None
    if not isinstance(document, dict):
        raise OpsRefusal("PLAN_INVALID", "知识点计划不是有效 JSON。")
    approval = document.get("approval")
    if not isinstance(approval, dict):
        raise OpsRefusal("APPROVAL_REQUIRED", "计划没有用户批准记录，已拒绝新增知识点。")
    approval_id = approval.get("id")
    approved_at = approval.get("approvedAt")
    statement = approval.get("statement")
    if (
        not isinstance(approval_id, str)
        or not _APPROVAL_ID.fullmatch(approval_id)
        or not isinstance(statement, str)
        or not statement.strip()
        or len(statement) > 500
    ):
        raise OpsRefusal("APPROVAL_REQUIRED", "计划没有用户批准记录，已拒绝新增知识点。")
    parse_time(approved_at, "APPROVAL_REQUIRED", "计划没有用户批准记录，已拒绝新增知识点。")
    raw_points = document.get("points")
    if not isinstance(raw_points, list) or not raw_points or len(raw_points) > 50:
        raise OpsRefusal("PLAN_INVALID", "知识点计划需要 1—50 个新增点。")
    models = []
    for raw in raw_points:
        if not isinstance(raw, dict):
            raise OpsRefusal("PLAN_INVALID", "新增知识点必须是对象。")
        if raw.get("nodeType") != "point":
            raise OpsRefusal("PLAN_INVALID", "此命令只新增具体知识点。")
        forbidden = _POINT_FORBIDDEN.intersection(raw)
        if forbidden:
            raise OpsRefusal("PLAN_INVALID", "新增知识点不能携带已有编号或更新时间，只允许插入。")
        try:
            models.append(NodeCreate.model_validate(raw))
        except ValidationError:
            raise OpsRefusal("PLAN_INVALID", "新增知识点不符合目录规则。") from None
    return KnowledgePlan(approval_id, str(approved_at), tuple(models)), plan_sha256(payload)
