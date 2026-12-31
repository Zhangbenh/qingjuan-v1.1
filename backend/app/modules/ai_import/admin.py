"""Cookie-session admin views for AI import batches and keys. Plaintext keys are returned once."""

import html
import re
from uuid import UUID

from pydantic import Field

from ...errors import ApiError
from ..auth.service import timestamp
from ..questions.schemas import StrictModel
from .hooks import public_batch_status
from .keys import create_key, revoke_key


class KeyCreateRequest(StrictModel):
    name: str = Field(min_length=1, max_length=100)


class AdminBatchFilters(StrictModel):
    page: int = Field(default=1, ge=1)
    pageSize: int = Field(default=20, ge=1, le=100)
    status: str | None = Field(
        default=None, pattern=r"^(draft|sealed|needs_reseal|confirmed|withdrawn)$"
    )

    @classmethod
    def integer_query(cls, value):
        if isinstance(value, str) and value.isdigit():
            return int(value)
        return value


class AiImportAdminService:
    def __init__(self, auth):
        self.auth = auth

    def list_batches(self, raw, filters):
        with self.auth.authorized(raw, teacher=True, admin=True) as (conn, _user, _session):
            where = ""
            params = []
            if filters.status == "needs_reseal":
                where = "WHERE batch.status='sealed' AND batch.review_invalidated"
            elif filters.status == "sealed":
                where = "WHERE batch.status='sealed' AND NOT batch.review_invalidated"
            elif filters.status:
                where = "WHERE batch.status=%s"
                params.append(filters.status)
            total = conn.execute(
                "SELECT count(*) AS n FROM public.ai_import_batches batch " + where, params
            ).fetchone()["n"]
            rows = conn.execute(
                """SELECT batch.*, book.name AS book_name, key.name AS key_name,
                          owner.name AS owner_name,
                          (SELECT count(*) FROM public.ai_import_items item
                            WHERE item.batch_id=batch.id AND item.status='draft') AS draft_count
                   FROM public.ai_import_batches batch
                   JOIN public.knowledge_nodes book ON book.id=batch.book_id
                   JOIN public.ai_import_keys key ON key.id=batch.key_id
                   JOIN public.users owner ON owner.id=batch.owner_admin_id
                   """
                + where
                + """ ORDER BY batch.created_at DESC, batch.id
                      LIMIT %s OFFSET %s""",
                [*params, filters.pageSize, (filters.page - 1) * filters.pageSize],
            ).fetchall()
            return {
                "items": [self._batch_row(row) for row in rows],
                "page": filters.page,
                "pageSize": filters.pageSize,
                "total": total,
            }

    def get_batch(self, raw, batch_id):
        with self.auth.authorized(raw, teacher=True, admin=True) as (conn, _user, _session):
            row = conn.execute(
                """SELECT batch.*, book.name AS book_name, key.name AS key_name,
                          owner.name AS owner_name,
                          (SELECT count(*) FROM public.ai_import_items item
                            WHERE item.batch_id=batch.id AND item.status='draft') AS draft_count
                   FROM public.ai_import_batches batch
                   JOIN public.knowledge_nodes book ON book.id=batch.book_id
                   JOIN public.ai_import_keys key ON key.id=batch.key_id
                   JOIN public.users owner ON owner.id=batch.owner_admin_id
                   WHERE batch.id=%s""",
                (batch_id,),
            ).fetchone()
            if row is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            items = conn.execute(
                """SELECT item.import_key, item.status, item.question_id, item.warnings_json,
                          item.duplicate_info, item.source_note, q.stem, q.status AS question_status,
                          dup.stem AS duplicate_stem
                   FROM public.ai_import_items item
                   LEFT JOIN public.questions q ON q.id=item.question_id
                   LEFT JOIN public.questions dup
                     ON dup.id = NULLIF(item.duplicate_info->>'questionId', '')::uuid
                   WHERE item.batch_id=%s
                   ORDER BY item.import_key""",
                (batch_id,),
            ).fetchall()
            result = self._batch_row(row)
            result["items"] = [self._item_row(item) for item in items]
            return result

    def list_keys(self, raw):
        with self.auth.authorized(raw, teacher=True, admin=True) as (conn, _user, _session):
            rows = conn.execute(
                """SELECT key.id, key.name, key.owner_admin_id, key.last_used_at, key.revoked_at,
                          key.created_at, owner.name AS owner_name, owner.login_name
                   FROM public.ai_import_keys key
                   JOIN public.users owner ON owner.id=key.owner_admin_id
                   ORDER BY key.created_at DESC, key.id"""
            ).fetchall()
            return {"items": [self._key_row(row) for row in rows]}

    def create_key(self, raw, csrf, model):
        name = model.name.strip()
        if not name:
            raise ApiError("VALIDATION_ERROR")
        with self.auth.authorized(
            raw, csrf, check_write=True, teacher=True, admin=True
        ) as (conn, user, _session):
            try:
                row, plaintext = create_key(conn, name, user["id"], user["id"])
            except ValueError as error:
                raise ApiError("VALIDATION_ERROR") from error
            owner = conn.execute(
                "SELECT name, login_name FROM public.users WHERE id=%s", (user["id"],)
            ).fetchone()
            return {
                "id": str(row["id"]),
                "name": row["name"],
                "ownerAdminId": str(row["owner_admin_id"]),
                "ownerName": owner["name"],
                "ownerLoginName": owner["login_name"],
                "createdAt": timestamp(row["created_at"]),
                "key": plaintext,
            }

    def revoke_key(self, raw, csrf, key_id):
        with self.auth.authorized(
            raw, csrf, check_write=True, teacher=True, admin=True
        ) as (conn, user, _session):
            try:
                row = revoke_key(conn, key_id, user["id"])
            except ValueError as error:
                message = str(error)
                if "没有找到" in message:
                    raise ApiError("RESOURCE_NOT_FOUND") from error
                raise ApiError("STATE_CONFLICT") from error
            return {"id": str(row["id"]), "name": row["name"], "revoked": True}

    def _batch_row(self, row):
        return {
            "id": str(row["id"]),
            "clientBatchId": row["client_batch_id"],
            "bookId": str(row["book_id"]),
            "bookName": row["book_name"],
            "status": public_batch_status(row),
            "keyId": str(row["key_id"]),
            "keyName": row["key_name"],
            "ownerAdminId": str(row["owner_admin_id"]),
            "ownerName": row["owner_name"],
            "totalCount": row["item_count"],
            "draftCount": int(row["draft_count"]),
            "skippedDuplicateCount": row["duplicate_count"],
            "confirmedCount": row["confirmed_count"],
            "withdrawnCount": row["withdrawn_count"],
            "createdAt": timestamp(row["created_at"]),
            "sealedAt": timestamp(row["sealed_at"]) if row["sealed_at"] else None,
            "confirmedAt": timestamp(row["confirmed_at"]) if row["confirmed_at"] else None,
        }

    def _item_row(self, item):
        stem = stem_summary(item["stem"] or item.get("duplicate_stem"))
        warnings = item["warnings_json"] or []
        duplicate = item["duplicate_info"]
        if isinstance(duplicate, dict):
            duplicate = {
                **duplicate,
                "stemPreview": plain_stem_text(str(duplicate.get("stemPreview") or ""))[:180],
            }
            if not stem:
                stem = duplicate["stemPreview"]
        return {
            "importKey": item["import_key"],
            "status": item["status"],
            "questionId": str(item["question_id"]) if item["question_id"] else None,
            "questionStatus": item["question_status"],
            "stemPreview": stem[:180],
            "sourceNote": item["source_note"],
            "warnings": warnings,
            "duplicateInfo": duplicate,
        }

    def _key_row(self, row):
        return {
            "id": str(row["id"]),
            "name": row["name"],
            "ownerAdminId": str(row["owner_admin_id"]),
            "ownerName": row["owner_name"],
            "ownerLoginName": row["login_name"],
            "lastUsedAt": timestamp(row["last_used_at"]) if row["last_used_at"] else None,
            "revokedAt": timestamp(row["revoked_at"]) if row["revoked_at"] else None,
            "createdAt": timestamp(row["created_at"]),
            "revoked": row["revoked_at"] is not None,
        }


_TAG = re.compile(r"</?[A-Za-z][^>]*>")
_BREAK = re.compile(r"(?i)<br\s*/?>|</(?:p|div|li|h[1-6])\s*>")


def plain_stem_text(value):
    text = _BREAK.sub("\n", value or "")
    text = html.unescape(_TAG.sub("", text))
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{2,}", "\n", text)
    return text.strip()


def stem_summary(stem):
    parts = []
    for block in stem or []:
        if block.get("type") == "image":
            parts.append("[图]")
        elif block.get("type") == "text":
            text = plain_stem_text(block.get("text") or "")
            if text:
                parts.append(text)
    return "\n".join(parts)


def parse_batch_id(value):
    try:
        return UUID(str(value))
    except ValueError:
        raise ApiError("RESOURCE_NOT_FOUND") from None
