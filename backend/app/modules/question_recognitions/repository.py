"""Teacher-owned jobs; callers own transaction and user→job→question lock ordering."""

import re
import unicodedata
from collections import Counter
from datetime import datetime
from math import log

from psycopg.types.json import Jsonb

from ...errors import ApiError
from ..auth.service import timestamp


def lock_job(conn, job_id, actor_id):
    record = conn.execute(
        "SELECT * FROM public.question_recognition_jobs WHERE id=%s AND teacher_id=%s FOR UPDATE",
        (job_id, actor_id),
    ).fetchone()
    if record is None:
        raise ApiError("RESOURCE_NOT_FOUND")
    return record


def find_job(conn, job_id, actor_id):
    return conn.execute(
        "SELECT * FROM public.question_recognition_jobs WHERE id=%s AND teacher_id=%s",
        (job_id, actor_id),
    ).fetchone()


def request_job(conn, actor_id, request_id):
    return conn.execute(
        "SELECT * FROM public.question_recognition_jobs WHERE teacher_id=%s AND request_id=%s",
        (actor_id, request_id),
    ).fetchone()


def insert_job(conn, record):
    return conn.execute(
        """INSERT INTO public.question_recognition_jobs
        (id,teacher_id,request_id,subject,book_id,input_hash,status,source_files,items,run_id)
        VALUES(%s,%s,%s,%s,%s,%s,'queued',%s,%s,%s) RETURNING *""",
        (
            record["id"],
            record["teacher_id"],
            record["request_id"],
            record["subject"],
            record["book_id"],
            record["input_hash"],
            Jsonb(record["source_files"]),
            Jsonb(record["items"]),
            record["run_id"],
        ),
    ).fetchone()


def update_items(conn, job_id, items, *, status=None, error=None, release=False):
    if status is None:
        status = aggregate_status(items)
    return conn.execute(
        """UPDATE public.question_recognition_jobs SET items=%s,status=%s,error_json=%s,
        lease_expires_at=CASE WHEN %s THEN NULL ELSE lease_expires_at END WHERE id=%s RETURNING *""",
        (Jsonb(items), status, Jsonb(error) if error else None, release, job_id),
    ).fetchone()


def aggregate_status(items):
    statuses = [item["status"] for item in items]
    if "running" in statuses:
        return "running"
    if "pending" in statuses:
        return "queued"
    failed = statuses.count("failed")
    success = statuses.count("succeeded") + statuses.count("discarded")
    return "partially_failed" if failed and success else "failed" if failed else "completed"


def discard_item(conn, job_id, item_key, question_id):
    job = conn.execute(
        "SELECT * FROM public.question_recognition_jobs WHERE id=%s FOR UPDATE", (job_id,)
    ).fetchone()
    if job is None:
        raise ApiError("RESOURCE_NOT_FOUND")
    items = job["items"]
    found = False
    for item in items:
        if item["itemKey"] == item_key:
            if item.get("questionId") not in {None, str(question_id)}:
                raise ApiError("STATE_CONFLICT")
            item["status"], item["questionId"], item["discardedQuestionId"] = (
                "discarded",
                None,
                str(question_id),
            )
            found = True
    if not found:
        raise ApiError("STATE_CONFLICT")
    return update_items(conn, job_id, items)


def check_token(record, token):
    if record["updated_at"] != datetime.fromisoformat(token):
        raise ApiError("UPDATE_CONFLICT", current_updated_at=timestamp(record["updated_at"]))


def item_public(job, item, external_path_prefix=""):
    return {
        key: item.get(key)
        for key in [
            "itemKey",
            "fileId",
            "fileName",
            "status",
            "questionId",
            "originalResult",
            "latestResult",
            "suggestions",
            "warnings",
            "error",
            "answerSource",
            "basedOnUpdatedAt",
        ]
    } | {
        "sourceUrl": f"{external_path_prefix}/api/v1/teacher/question-recognitions/{job['id']}/files/{item['fileId']}",
        "visualObservations": item.get("visualObservations") or [],
        "knowledgeDiagnostics": item.get("knowledgeDiagnostics"),
        "lastRecognitionResult": item.get("lastRecognitionResult"),
        "quality": item.get("quality"),
        "suggestedQuality": item.get("suggestedQuality"),
    }


def question_context(conn, record, external_path_prefix=""):
    job_id = record.get("recognition_job_id")
    if job_id is None:
        return None
    job = find_job(conn, job_id, record["created_by"])
    if job is None:
        return None
    for item in job["items"]:
        if item["itemKey"] == record["source_item_key"]:
            result = {"jobId": str(job_id), **item_public(job, item, external_path_prefix)}
            if record["status"] == "draft":
                from ..knowledge import repository as knowledge
                from ..questions.content import to_public, writable
                from .quality_state import project

                content = writable(to_public(knowledge.attach(conn, [record])[0]))
                result["quality"] = project(
                    content,
                    item.get("quality"),
                    observations=item.get("visualObservations"),
                    suggestions=item.get("suggestions"),
                    seed=f"{job_id}:{item['itemKey']}",
                )
            return result
    return None


# These labels describe the question format, not a curriculum concept. Keep domain
# words (观察、作用、变化...) searchable; only suppress generic framing and grammar.
_SEARCH_IGNORED = frozenset(
    {
        "普通",
        "下图",
        "上图",
        "如图",
        "图中",
        "下列",
        "下述",
        "题目",
        "示意",
        "意图",
        "示意图",
        "选项",
        "哪个",
        "哪些",
        "正确",
        "错误",
        "选择",
        "适合",
        "主要",
        "有关",
        "判断",
        "的是",
        "四种",
        "一种",
    }
)
_SEARCH_PARTS = re.compile(r"[\u3400-\u9fff]+|[a-z0-9]+")
_SEARCH_GRAMMAR = re.compile(r"[的地得了和与及]")


def _search_terms(value, vocabulary=None):
    normalized = unicodedata.normalize("NFKC", value).casefold()
    terms = set()
    for match in _SEARCH_PARTS.finditer(normalized):
        part = match.group()
        if part.isascii():
            if len(part) >= 2 and (vocabulary is None or part in vocabulary):
                terms.add(part)
            continue
        for segment in _SEARCH_GRAMMAR.split(part):
            for size in range(2, min(6, len(segment)) + 1):
                for start in range(len(segment) - size + 1):
                    term = segment[start : start + size]
                    if term not in _SEARCH_IGNORED and (vocabulary is None or term in vocabulary):
                        terms.add(term)
    return terms


def candidate_points(conn, book_id, subject, text):
    rows = conn.execute(
        """SELECT p.id,p.name,p.description,p.boundary,l.name AS lesson,u.name AS unit,b.name AS book
        FROM public.knowledge_nodes p JOIN public.knowledge_nodes l ON p.parent_id=l.id
        JOIN public.knowledge_nodes u ON l.parent_id=u.id JOIN public.knowledge_nodes b ON u.parent_id=b.id
        WHERE b.id=%s AND b.subject=%s AND p.node_type='point' AND p.status='active' AND l.status='active'
          AND u.status='active' AND b.status='active' ORDER BY p.sort_order,p.id""",
        (book_id, subject),
    ).fetchall()

    # Chinese descriptions have no spaces. Match meaningful shared phrases instead of
    # splitting on whitespace or accepting fragments such as “片的” as topic evidence.
    fields = [
        {
            key: _search_terms(row.get(key) or "")
            for key in ("name", "description", "lesson", "unit")
        }
        for row in rows
    ]
    frequency = Counter(term for group in fields for term in set().union(*group.values()))
    rarity = {term: 1 + log((len(rows) + 1) / (count + 1)) for term, count in frequency.items()}
    # Retain only curriculum terms while scanning a possibly long question, so
    # query-side memory cannot grow with every unrelated character combination.
    query_terms = _search_terms(text, vocabulary=frequency)
    normalized_text = unicodedata.normalize("NFKC", text).casefold()

    def score(row, group):
        name = unicodedata.normalize("NFKC", row["name"]).casefold()
        rating = 80 if name and name in normalized_text else 0
        for field, weight in (("name", 4), ("description", 2), ("lesson", 1), ("unit", 0.25)):
            shared = group[field] & query_terms
            # A matching five-character phrase counts once, not as all its overlapping
            # two-/three-/four-character fragments. Repeated input also counts once.
            fragments = {
                term[start : start + size]
                for term in shared
                for size in range(2, min(6, len(term) - 1) + 1)
                for start in range(len(term) - size + 1)
            }
            longest = sorted(shared - fragments)
            rating += weight * sum(len(term) ** 2 * rarity[term] for term in longest)
        return rating

    scored = sorted(
        ((score(row, group), row) for row, group in zip(rows, fields, strict=True)),
        key=lambda pair: (-pair[0], str(pair[1]["id"])),
    )
    return [
        {
            "pointId": str(row["id"]),
            "name": row["name"],
            "description": row["description"],
            "boundary": row["boundary"],
            "lesson": row["lesson"],
            "unit": row["unit"],
            "book": row["book"],
        }
        for rating, row in scored[:20]
        if rating > 0 or len(rows) <= 20
    ]


def question_states(conn, job_id):
    return conn.execute(
        "SELECT status,count(*) AS count FROM public.questions WHERE recognition_job_id=%s GROUP BY status",
        (job_id,),
    ).fetchall()


def find_question_for_item(conn, job_id, item_key):
    return conn.execute(
        "SELECT * FROM public.questions WHERE recognition_job_id=%s AND source_item_key=%s FOR UPDATE",
        (job_id, item_key),
    ).fetchone()
