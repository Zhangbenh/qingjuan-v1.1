"""AI import workflows: key auth, implicit batches, seal and all-or-nothing confirm."""

import json
from datetime import timedelta
from hashlib import sha256
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from ...errors import ApiError
from ...security import token_hash
from ..admin_accounts.audit import write_audit
from ..auth.service import timestamp, utcnow
from ..knowledge import repository as knowledge
from ..question_import_jobs.catalog import book as load_book
from ..question_import_jobs.catalog import candidates, validate_scope
from ..questions.content import media_ids, to_database, to_public, validate_content, writable
from ..questions.schemas import QuestionCreateRequest
from ..questions.service import authorize_references, check_updated, create_draft_record
from .duplicates import DuplicateIndex
from .hooks import public_batch_status
from .keys import hash_key

WRITE_LOCK = (175036, 1)
PERMISSIONS = {
    "books": True,
    "knowledgePoints": True,
    "duplicateChecks": True,
    "uploadMedia": True,
    "readMedia": True,
    "submitDrafts": True,
    "editOwnDrafts": True,
    "sealAndConfirm": True,
    "students": False,
    "scores": False,
    "papers": False,
    "editActiveQuestions": False,
    "manageKnowledge": False,
    "manageAccounts": False,
    "deleteMedia": False,
}


def canonical_hash(payload):
    encoded = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str
    )
    return sha256(encoded.encode()).hexdigest()


def note_or_none(value):
    if value is None:
        return None
    text = str(value).strip()
    return text or None


class AiImportService:
    def __init__(self, auth, media, limiter):
        self.auth = auth
        self.media = media
        self.limiter = limiter
        self.duplicates = DuplicateIndex(media.media_root)

    def _cookie_present(self, request):
        cookies = request.cookies
        return bool(
            cookies.get(self.auth.settings.cookie_name)
            or cookies.get(self.auth.settings.pi_cookie_name)
        )

    def authenticate(self, request, conn, *, write=False):
        if self._cookie_present(request):
            raise ApiError("COOKIE_NOT_ALLOWED")
        header = request.headers.get("authorization") or ""
        scheme, _, token = header.partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            self.limiter.note_failed_key(request.client.host if request.client else None)
            raise ApiError("KEY_REQUIRED")
        digest = hash_key(token.strip())
        lock = " FOR SHARE" if write else ""
        row = conn.execute(
            "SELECT * FROM public.ai_import_keys WHERE key_hash=%s" + lock, (digest,)
        ).fetchone()
        if row is None or row["revoked_at"] is not None:
            self.limiter.note_failed_key(request.client.host if request.client else None)
            raise ApiError("KEY_INVALID")
        owner = conn.execute(
            """SELECT * FROM public.users WHERE id=%s AND role='teacher'
               AND status='active' AND is_admin""",
            (row["owner_admin_id"],),
        ).fetchone()
        if owner is None:
            raise ApiError("KEY_INVALID")
        now = utcnow()
        if row["last_used_at"] is None or now - row["last_used_at"] >= timedelta(minutes=1):
            conn.execute(
                "UPDATE public.ai_import_keys SET last_used_at=%s WHERE id=%s", (now, row["id"])
            )
        return row, owner

    def _lock_writes(self, conn):
        conn.execute("SET LOCAL lock_timeout = '1s'")
        try:
            conn.execute("SELECT pg_advisory_xact_lock(%s,%s)", WRITE_LOCK)
        except psycopg.errors.LockNotAvailable:
            raise ApiError("DEPENDENCY_UNAVAILABLE") from None

    def me(self, request):
        with self.auth.db.transaction() as conn:
            key, owner = self.authenticate(request, conn)
            return {
                "keyId": str(key["id"]),
                "name": key["name"],
                "ownerAdminId": str(owner["id"]),
                "permissions": PERMISSIONS,
                "limits": self.limiter.snapshot(),
            }

    def books(self, request):
        with self.auth.db.transaction() as conn:
            self.authenticate(request, conn)
            rows = conn.execute(
                """SELECT id,name,subject,grade_level,volume,status
                   FROM public.knowledge_nodes WHERE node_type='book'
                   ORDER BY grade_level,name,id"""
            ).fetchall()
            return {
                "items": [
                    {
                        "id": str(row["id"]),
                        "name": row["name"],
                        "subject": row["subject"],
                        "gradeLevel": row["grade_level"],
                        "volume": row["volume"],
                        "status": row["status"],
                    }
                    for row in rows
                ]
            }

    def knowledge_points(self, request, book_id):
        with self.auth.db.transaction() as conn:
            self.authenticate(request, conn)
            load_book(conn, book_id, require_active=False)
            return {"items": candidates(conn, book_id)}

    def duplicate_check(self, request, model):
        content = model.content.model_dump(mode="json")
        validate_content(content)
        with self.auth.db.transaction() as conn:
            self.authenticate(request, conn)
            return self.duplicates.compare(conn, content)

    def upload(self, request, filename, data):
        with self.auth.db.transaction() as conn:
            key, owner = self.authenticate(request, conn, write=True)
            stored = self.media.store_for_actor(conn, owner["id"], filename, data)
            stored.pop("_storage_key", None)
            result = stored
            write_audit(
                conn,
                owner["id"],
                "ai_import.media_upload",
                "media",
                UUID(result["mediaId"]),
                {"keyId": str(key["id"])},
            )
            return result

    def read_media(self, request, media_id):
        with self.auth.db.transaction() as conn:
            key, owner = self.authenticate(request, conn)
            record = conn.execute(
                "SELECT * FROM public.media_files WHERE id=%s", (media_id,)
            ).fetchone()
            if record is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            allowed = (
                record["uploaded_by"] == owner["id"]
                or conn.execute(
                    """SELECT EXISTS(
                     SELECT 1 FROM public.ai_import_items item
                     JOIN public.ai_import_batches batch ON batch.id=item.batch_id
                     JOIN public.questions q ON q.id=item.question_id
                     WHERE batch.key_id=%s
                       AND %s=ANY(public.qj_media_ids(jsonb_build_object('stem',q.stem,'options',q.options)))
                   ) AS allowed""",
                    (key["id"], media_id),
                ).fetchone()["allowed"]
            )
            if not allowed:
                raise ApiError("RESOURCE_NOT_FOUND")
            return self.media.read_record(record)

    def _batch(self, conn, key, client_batch_id, *, lock=False):
        return conn.execute(
            "SELECT * FROM public.ai_import_batches WHERE key_id=%s AND client_batch_id=%s"
            + (" FOR UPDATE" if lock else ""),
            (key["id"], client_batch_id),
        ).fetchone()

    def _item(self, conn, batch_id, import_key, *, lock=False):
        return conn.execute(
            "SELECT * FROM public.ai_import_items WHERE batch_id=%s AND import_key=%s"
            + (" FOR UPDATE" if lock else ""),
            (batch_id, import_key),
        ).fetchone()

    def _ensure_batch(self, conn, key, owner, model):
        batch = self._batch(conn, key, model.clientBatchId, lock=True)
        source = note_or_none(model.batchSourceNote)
        if batch is None:
            load_book(conn, model.bookId)
            conn.execute("SAVEPOINT ai_import_batch")
            try:
                batch = conn.execute(
                    """INSERT INTO public.ai_import_batches(
                         client_batch_id,owner_admin_id,key_id,book_id,batch_source_note)
                       VALUES(%s,%s,%s,%s,%s) RETURNING *""",
                    (model.clientBatchId, owner["id"], key["id"], model.bookId, source),
                ).fetchone()
                conn.execute("RELEASE SAVEPOINT ai_import_batch")
            except psycopg.errors.UniqueViolation:
                conn.execute("ROLLBACK TO SAVEPOINT ai_import_batch")
                batch = self._batch(conn, key, model.clientBatchId, lock=True)
            write_audit(
                conn,
                owner["id"],
                "ai_import.batch_create",
                "ai_import_batch",
                batch["id"],
                {"keyId": str(key["id"]), "clientBatchId": model.clientBatchId},
            )
        if str(batch["book_id"]) != str(model.bookId):
            raise ApiError("BATCH_BOOK_CONFLICT")
        if note_or_none(batch["batch_source_note"]) != source:
            raise ApiError("BATCH_SOURCE_CONFLICT")
        return batch

    def _complete_content(self, model):
        complete = QuestionCreateRequest.model_validate(
            {"content": model.content.model_dump(mode="json"), "defaultScore": model.defaultScore}
        )
        content = complete.content.model_dump(mode="json")
        validate_content(content)
        if len(media_ids(content)) > 4:
            raise ApiError("INVALID_QUESTION")
        return content, complete.defaultScore

    def _request_payload(self, model, content, score):
        return {
            "clientBatchId": model.clientBatchId,
            "bookId": str(model.bookId),
            "batchSourceNote": note_or_none(model.batchSourceNote),
            "importKey": model.importKey,
            "sourceNote": note_or_none(getattr(model, "sourceNote", None)),
            "defaultScore": str(score),
            "content": content,
        }

    def submit(self, request, model):
        content, score = self._complete_content(model)
        payload = self._request_payload(model, content, score)
        digest = canonical_hash(payload)
        with self.auth.db.transaction() as conn:
            key, owner = self.authenticate(request, conn, write=True)
            self._lock_writes(conn)
            batch = self._ensure_batch(conn, key, owner, model)
            existing = self._item(conn, batch["id"], model.importKey, lock=True)
            if existing is not None:
                if existing["request_hash"] != digest:
                    raise ApiError("IMPORT_KEY_CONFLICT")
                stored = dict(existing["response_json"])
                stored["replayed"] = True
                if existing["question_id"]:
                    question = conn.execute(
                        "SELECT status,updated_at FROM public.questions WHERE id=%s",
                        (existing["question_id"],),
                    ).fetchone()
                    if question:
                        stored["status"] = question["status"]
                        stored["updatedAt"] = timestamp(question["updated_at"])
                return stored, 200
            if batch["status"] != "draft":
                raise ApiError("BATCH_SEALED" if batch["status"] == "sealed" else "BATCH_CLOSED")
            if batch["item_count"] >= 100:
                raise ApiError("BATCH_FULL")
            selected_book = load_book(conn, batch["book_id"])
            if content["subject"] != selected_book["subject"]:
                raise ApiError("INVALID_KNOWLEDGE_SELECTION")
            authorize_references(conn, owner["id"], content, admin=False)
            knowledge.validate_selection(conn, content["knowledgePointIds"], content["subject"])
            validate_scope(conn, batch["book_id"], content["knowledgePointIds"], content["subject"])
            compared = self.duplicates.compare(conn, content)
            if compared["result"] == "duplicate":
                response = {
                    "clientBatchId": model.clientBatchId,
                    "importKey": model.importKey,
                    "result": "duplicate",
                    "questionId": None,
                    "status": None,
                    "replayed": False,
                    "duplicate": compared["duplicate"],
                    "similar": [],
                }
                conn.execute(
                    """INSERT INTO public.ai_import_items(
                         batch_id,import_key,status,request_hash,source_note,
                         duplicate_question_id,duplicate_info,warnings_json,response_json)
                       VALUES(%s,%s,'skipped_duplicate',%s,%s,%s,%s,'[]'::jsonb,%s)""",
                    (
                        batch["id"],
                        model.importKey,
                        digest,
                        note_or_none(model.sourceNote),
                        compared["duplicate"]["questionId"],
                        Jsonb(compared["duplicate"]),
                        Jsonb(response),
                    ),
                )
                write_audit(
                    conn,
                    owner["id"],
                    "ai_import.skip_duplicate",
                    "ai_import_batch",
                    batch["id"],
                    {"keyId": str(key["id"]), "importKey": model.importKey},
                )
                return response, 200
            record = create_draft_record(conn, owner["id"], content, score)
            response = {
                "clientBatchId": model.clientBatchId,
                "importKey": model.importKey,
                "result": "created",
                "questionId": str(record["id"]),
                "status": "draft",
                "replayed": False,
                "similar": compared["similar"],
                "updatedAt": timestamp(record["updated_at"]),
            }
            conn.execute(
                """INSERT INTO public.ai_import_items(
                     batch_id,import_key,question_id,original_question_id,status,
                     request_hash,source_note,warnings_json,response_json)
                   VALUES(%s,%s,%s,%s,'draft',%s,%s,%s,%s)""",
                (
                    batch["id"],
                    model.importKey,
                    record["id"],
                    record["id"],
                    digest,
                    note_or_none(model.sourceNote),
                    Jsonb(compared["similar"]),
                    Jsonb(response),
                ),
            )
            write_audit(
                conn,
                owner["id"],
                "ai_import.question_create",
                "question",
                record["id"],
                {"keyId": str(key["id"]), "importKey": model.importKey, "status": "draft"},
            )
            return response, 201

    def list_batches(self, request, filters):
        with self.auth.db.transaction() as conn:
            key, _owner = self.authenticate(request, conn)
            total = conn.execute(
                "SELECT count(*) AS n FROM public.ai_import_batches WHERE key_id=%s", (key["id"],)
            ).fetchone()["n"]
            rows = conn.execute(
                """SELECT * FROM public.ai_import_batches WHERE key_id=%s
                   ORDER BY created_at DESC,id LIMIT %s OFFSET %s""",
                (key["id"], filters.pageSize, (filters.page - 1) * filters.pageSize),
            ).fetchall()
            return {
                "items": [self._batch_summary(row) for row in rows],
                "page": filters.page,
                "pageSize": filters.pageSize,
                "total": total,
            }

    def _batch_summary(self, row):
        return {
            "clientBatchId": row["client_batch_id"],
            "bookId": str(row["book_id"]),
            "status": public_batch_status(row),
            "itemCount": row["item_count"],
            "duplicateCount": row["duplicate_count"],
            "withdrawnCount": row["withdrawn_count"],
            "confirmedCount": row["confirmed_count"],
            "batchSourceNote": row["batch_source_note"],
            "reviewTokenValid": bool(
                row["status"] == "sealed"
                and row["review_token_hash"]
                and not row["review_invalidated"]
            ),
            "updatedAt": timestamp(row["updated_at"]),
        }

    def _review_digest(self, conn, batch):
        items = conn.execute(
            """SELECT item.*, q.updated_at AS question_updated_at, q.status AS question_status,
                      q.default_score, q.stem, q.options, q.question_type, q.subject, q.blank_count,
                      q.reference_answer, q.rubric, q.explanation
               FROM public.ai_import_items item
               LEFT JOIN public.questions q ON q.id=item.question_id
               WHERE item.batch_id=%s ORDER BY item.import_key""",
            (batch["id"],),
        ).fetchall()
        payload = {
            "clientBatchId": batch["client_batch_id"],
            "bookId": str(batch["book_id"]),
            "status": batch["status"] if batch["status"] != "draft" else "sealed",
            "items": [],
        }
        listing = []
        for item in items:
            entry = {
                "importKey": item["import_key"],
                "status": item["status"],
                "questionId": str(item["question_id"]) if item["question_id"] else None,
                "sourceNote": item["source_note"],
                "warnings": item["warnings_json"],
            }
            if item["question_id"]:
                record = conn.execute(
                    "SELECT * FROM public.questions WHERE id=%s", (item["question_id"],)
                ).fetchone()
                attached = knowledge.attach(conn, [record])[0]
                public = writable(to_public(attached))
                entry.update(
                    questionStatus=record["status"],
                    updatedAt=timestamp(record["updated_at"]),
                    defaultScore=None
                    if record["default_score"] is None
                    else float(record["default_score"]),
                    content=public,
                )
            listing.append(entry)
            payload["items"].append(
                {
                    "importKey": item["import_key"],
                    "status": item["status"],
                    "updatedAt": entry.get("updatedAt"),
                    "questionStatus": entry.get("questionStatus"),
                    "content": entry.get("content"),
                    "defaultScore": entry.get("defaultScore"),
                    "sourceNote": item["source_note"],
                }
            )
        return canonical_hash(payload), listing

    def get_batch(self, request, client_batch_id):
        with self.auth.db.transaction() as conn:
            key, _owner = self.authenticate(request, conn)
            batch = self._batch(conn, key, client_batch_id)
            if batch is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            digest, listing = self._review_digest(conn, batch)
            result = self._batch_summary(batch)
            result["items"] = listing
            result["reviewDigest"] = digest if batch["review_digest"] else None
            return result

    def get_question(self, request, client_batch_id, import_key):
        with self.auth.db.transaction() as conn:
            key, _owner = self.authenticate(request, conn)
            batch = self._batch(conn, key, client_batch_id)
            if batch is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            item = self._item(conn, batch["id"], import_key)
            if item is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            result = dict(item["response_json"])
            result["status"] = item["status"]
            if item["question_id"]:
                record = knowledge.attach(
                    conn,
                    [
                        conn.execute(
                            "SELECT * FROM public.questions WHERE id=%s", (item["question_id"],)
                        ).fetchone()
                    ],
                )[0]
                result["content"] = writable(to_public(record))
                result["defaultScore"] = float(record["default_score"])
                result["questionStatus"] = record["status"]
                result["updatedAt"] = timestamp(record["updated_at"])
            return result

    def _invalidate(self, conn, batch_id):
        conn.execute(
            """UPDATE public.ai_import_batches
               SET review_invalidated=true WHERE id=%s AND status='sealed'""",
            (batch_id,),
        )

    def update_question(self, request, client_batch_id, import_key, model):
        content, score = self._complete_content(model)
        with self.auth.db.transaction() as conn:
            key, owner = self.authenticate(request, conn, write=True)
            self._lock_writes(conn)
            batch = self._batch(conn, key, client_batch_id, lock=True)
            if batch is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            if batch["status"] in {"confirmed", "withdrawn"}:
                raise ApiError("BATCH_CLOSED")
            item = self._item(conn, batch["id"], import_key, lock=True)
            if item is None or item["status"] != "draft" or item["question_id"] is None:
                raise ApiError("STATE_CONFLICT")
            record = conn.execute(
                "SELECT * FROM public.questions WHERE id=%s FOR UPDATE", (item["question_id"],)
            ).fetchone()
            if record is None or record["status"] != "draft":
                raise ApiError("STATE_CONFLICT")
            check_updated(record, model.expectedUpdatedAt)
            previous_ids = media_ids(to_public(record))
            authorize_references(conn, owner["id"], content, previous_ids, admin=False)
            knowledge.validate_selection(conn, content["knowledgePointIds"], content["subject"])
            validate_scope(conn, batch["book_id"], content["knowledgePointIds"], content["subject"])
            compared = self.duplicates.compare(conn, content, exclude_id=record["id"])
            if compared["result"] == "duplicate":
                raise ApiError("DUPLICATE_QUESTION")
            from ..questions import repository as questions

            questions.update_question(conn, record["id"], to_database(content), score)
            knowledge.replace_links(
                conn,
                record["id"],
                content["knowledgePointIds"],
                owner["id"],
                knowledge.point_ids(conn, record["id"]),
            )
            saved = conn.execute(
                "SELECT * FROM public.questions WHERE id=%s", (record["id"],)
            ).fetchone()
            conn.execute(
                "UPDATE public.ai_import_items SET warnings_json=%s WHERE id=%s",
                (Jsonb(compared["similar"]), item["id"]),
            )
            self._invalidate(conn, batch["id"])
            write_audit(
                conn,
                owner["id"],
                "ai_import.question_update",
                "question",
                record["id"],
                {"keyId": str(key["id"]), "importKey": import_key},
            )
            return {
                "clientBatchId": client_batch_id,
                "importKey": import_key,
                "questionId": str(saved["id"]),
                "status": "draft",
                "updatedAt": timestamp(saved["updated_at"]),
                "similar": compared["similar"],
            }

    def withdraw_question(self, request, client_batch_id, import_key):
        with self.auth.db.transaction() as conn:
            key, owner = self.authenticate(request, conn, write=True)
            self._lock_writes(conn)
            batch = self._batch(conn, key, client_batch_id, lock=True)
            if batch is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            item = self._item(conn, batch["id"], import_key, lock=True)
            if item is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            if item["status"] == "withdrawn":
                return {
                    "clientBatchId": client_batch_id,
                    "importKey": import_key,
                    "status": "withdrawn",
                }
            if batch["status"] in {"confirmed", "withdrawn"} or item["status"] != "draft":
                raise ApiError("STATE_CONFLICT")
            if item["question_id"]:
                record = conn.execute(
                    "SELECT * FROM public.questions WHERE id=%s FOR UPDATE", (item["question_id"],)
                ).fetchone()
                if record is None or record["status"] != "draft":
                    raise ApiError("STATE_CONFLICT")
                conn.execute(
                    """UPDATE public.ai_import_items SET status='withdrawn', question_id=NULL,
                         withdrawn_at=clock_timestamp(), withdrawn_by=%s, withdrawn_via='ai_api'
                       WHERE id=%s""",
                    (owner["id"], item["id"]),
                )
                from ..questions import repository as questions

                questions.delete_draft(conn, record["id"])
            self._invalidate(conn, batch["id"])
            write_audit(
                conn,
                owner["id"],
                "ai_import.question_withdraw",
                "ai_import_batch",
                batch["id"],
                {"keyId": str(key["id"]), "importKey": import_key},
            )
            return {
                "clientBatchId": client_batch_id,
                "importKey": import_key,
                "status": "withdrawn",
            }

    def seal(self, request, client_batch_id, model):
        with self.auth.db.transaction() as conn:
            key, owner = self.authenticate(request, conn, write=True)
            self._lock_writes(conn)
            batch = self._batch(conn, key, client_batch_id, lock=True)
            if batch is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            if batch["status"] in {"confirmed", "withdrawn"}:
                raise ApiError("BATCH_CLOSED")
            items = conn.execute(
                "SELECT import_key FROM public.ai_import_items WHERE batch_id=%s", (batch["id"],)
            ).fetchall()
            actual = {row["import_key"] for row in items}
            expected = set(model.expectedImportKeys)
            if actual != expected:
                error = ApiError("BATCH_ITEMS_MISMATCH")
                error.fields = [
                    {
                        "field": "expectedImportKeys",
                        "code": "mismatch",
                        "message": "缺少:"
                        + ",".join(sorted(expected - actual))
                        + " 多出:"
                        + ",".join(sorted(actual - expected)),
                    }
                ]
                raise error
            # Re-check exact duplicates among remaining drafts.
            drafts = conn.execute(
                """SELECT item.import_key, q.* FROM public.ai_import_items item
                   JOIN public.questions q ON q.id=item.question_id
                   WHERE item.batch_id=%s AND item.status='draft'""",
                (batch["id"],),
            ).fetchall()
            for draft in drafts:
                attached = knowledge.attach(conn, [draft])[0]
                compared = self.duplicates.compare(
                    conn, writable(to_public(attached)), exclude_id=draft["id"]
                )
                conn.execute(
                    "UPDATE public.ai_import_items SET warnings_json=%s WHERE batch_id=%s AND import_key=%s",
                    (
                        Jsonb(
                            compared["similar"]
                            if compared["result"] != "duplicate"
                            else [compared["duplicate"]]
                        ),
                        batch["id"],
                        draft["import_key"],
                    ),
                )
            digest, listing = self._review_digest(conn, batch)
            unchanged = (
                batch["status"] == "sealed"
                and batch["review_digest"] == digest
                and not batch["review_invalidated"]
                and not model.refreshReviewToken
            )
            token = None
            if unchanged:
                token_hash_value = batch["review_token_hash"]
            else:
                from secrets import token_urlsafe

                token = token_urlsafe(32)
                token_hash_value = token_hash(token)
            conn.execute(
                """UPDATE public.ai_import_batches SET status='sealed', sealed_at=clock_timestamp(),
                     review_token_hash=%s, review_digest=%s, review_invalidated=false,
                     review_revision=review_revision + %s
                   WHERE id=%s""",
                (token_hash_value, digest, 0 if unchanged else 1, batch["id"]),
            )
            write_audit(
                conn,
                owner["id"],
                "ai_import.seal",
                "ai_import_batch",
                batch["id"],
                {"keyId": str(key["id"]), "clientBatchId": client_batch_id},
            )
            result = {
                "clientBatchId": client_batch_id,
                "status": "sealed",
                "items": listing,
                "reviewTokenValid": True,
            }
            if token:
                result["reviewToken"] = token
            return result

    def confirm(self, request, client_batch_id, model):
        with self.auth.db.transaction() as conn:
            key, owner = self.authenticate(request, conn, write=True)
            self._lock_writes(conn)
            batch = self._batch(conn, key, client_batch_id, lock=True)
            if batch is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            supplied = token_hash(model.reviewToken)
            if batch["status"] == "confirmed" and batch["review_token_hash"] == supplied:
                return {
                    "clientBatchId": client_batch_id,
                    "status": "confirmed",
                    "confirmedCount": batch["confirmed_count"],
                    "replayed": True,
                }
            if batch["status"] != "sealed":
                raise ApiError("STATE_CONFLICT")
            digest, _listing = self._review_digest(conn, batch)
            if (
                batch["review_invalidated"]
                or batch["review_token_hash"] != supplied
                or batch["review_digest"] != digest
            ):
                raise ApiError("REVIEW_CHANGED")
            drafts = conn.execute(
                """SELECT item.*, q.status AS question_status FROM public.ai_import_items item
                   JOIN public.questions q ON q.id=item.question_id
                   WHERE item.batch_id=%s AND item.status='draft'
                   ORDER BY item.question_id FOR UPDATE OF item, q""",
                (batch["id"],),
            ).fetchall()
            remaining = [row for row in drafts if row["question_status"] == "draft"]
            if not remaining:
                raise ApiError("NOTHING_TO_CONFIRM")
            from ..questions import repository as questions

            confirmed = 0
            for item in remaining:
                record = knowledge.attach(
                    conn,
                    [
                        conn.execute(
                            "SELECT * FROM public.questions WHERE id=%s FOR UPDATE",
                            (item["question_id"],),
                        ).fetchone()
                    ],
                )[0]
                content = writable(to_public(record))
                try:
                    complete = QuestionCreateRequest.model_validate(
                        {"content": content, "defaultScore": record["default_score"]}
                    )
                except ValidationError:
                    raise ApiError("INVALID_QUESTION") from None
                validate_content(complete.content.model_dump(mode="json"))
                authorize_references(conn, owner["id"], content, media_ids(content), admin=False)
                knowledge.validate_selection(conn, content["knowledgePointIds"], content["subject"])
                validate_scope(
                    conn, batch["book_id"], content["knowledgePointIds"], content["subject"]
                )
                compared = self.duplicates.compare(conn, content, exclude_id=record["id"])
                if compared["result"] == "duplicate":
                    raise ApiError("DUPLICATE_QUESTION")
                questions.change_status(conn, record["id"], "active")
                conn.execute(
                    """UPDATE public.ai_import_items SET status='confirmed',
                         confirmed_at=clock_timestamp(), confirmed_by=%s, confirmed_via='ai_api'
                       WHERE id=%s""",
                    (owner["id"], item["id"]),
                )
                write_audit(
                    conn,
                    owner["id"],
                    "question.activate",
                    "question",
                    record["id"],
                    {"keyId": str(key["id"]), "importKey": item["import_key"], "via": "ai_api"},
                )
                confirmed += 1
            conn.execute(
                """UPDATE public.ai_import_batches SET status='confirmed', confirmed_at=clock_timestamp(),
                     confirmed_by=%s, confirmed_key_id=%s, confirmed_count=%s
                   WHERE id=%s""",
                (owner["id"], key["id"], confirmed, batch["id"]),
            )
            write_audit(
                conn,
                owner["id"],
                "ai_import.confirm",
                "ai_import_batch",
                batch["id"],
                {"keyId": str(key["id"]), "confirmedCount": confirmed},
            )
            return {
                "clientBatchId": client_batch_id,
                "status": "confirmed",
                "confirmedCount": confirmed,
                "replayed": False,
            }

    def withdraw_batch(self, request, client_batch_id):
        with self.auth.db.transaction() as conn:
            key, owner = self.authenticate(request, conn, write=True)
            self._lock_writes(conn)
            batch = self._batch(conn, key, client_batch_id, lock=True)
            if batch is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            if batch["status"] == "withdrawn":
                return {"clientBatchId": client_batch_id, "status": "withdrawn", "replayed": True}
            if batch["status"] == "confirmed":
                raise ApiError("BATCH_CLOSED")
            drafts = conn.execute(
                """SELECT * FROM public.ai_import_items
                   WHERE batch_id=%s AND status='draft' ORDER BY question_id""",
                (batch["id"],),
            ).fetchall()
            from ..questions import repository as questions

            for item in drafts:
                if item["question_id"]:
                    record = conn.execute(
                        "SELECT * FROM public.questions WHERE id=%s FOR UPDATE",
                        (item["question_id"],),
                    ).fetchone()
                    if record and record["status"] == "draft":
                        conn.execute(
                            """UPDATE public.ai_import_items SET status='withdrawn', question_id=NULL,
                                 withdrawn_at=clock_timestamp(), withdrawn_by=%s, withdrawn_via='ai_api'
                               WHERE id=%s""",
                            (owner["id"], item["id"]),
                        )
                        questions.delete_draft(conn, record["id"])
            conn.execute(
                """UPDATE public.ai_import_batches SET status='withdrawn', withdrawn_at=clock_timestamp(),
                     withdrawn_by=%s, withdrawn_key_id=%s, review_invalidated=true
                   WHERE id=%s""",
                (owner["id"], key["id"], batch["id"]),
            )
            write_audit(
                conn,
                owner["id"],
                "ai_import.withdraw",
                "ai_import_batch",
                batch["id"],
                {"keyId": str(key["id"])},
            )
            return {"clientBatchId": client_batch_id, "status": "withdrawn", "replayed": False}
