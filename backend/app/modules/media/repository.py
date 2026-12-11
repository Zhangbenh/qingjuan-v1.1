"""Media metadata and legal-use lookups. No metadata mutation or deletion API."""

from ..auth.service import utcnow
from ..student_tasks.policies import can_read_questions


def insert_media(conn, record):
    return conn.execute(
        """INSERT INTO public.media_files(id,original_name,storage_key,mime_type,size_bytes,uploaded_by)
        VALUES(%s,%s,%s,%s,%s,%s) RETURNING *""",
        tuple(
            record[key]
            for key in (
                "id",
                "original_name",
                "storage_key",
                "mime_type",
                "size_bytes",
                "uploaded_by",
            )
        ),
    ).fetchone()


def find_media(conn, media_id):
    return conn.execute("SELECT * FROM public.media_files WHERE id=%s", (media_id,)).fetchone()


def lock_references(conn, media_ids):
    if not media_ids:
        return {}
    rows = conn.execute(
        "SELECT * FROM public.media_files WHERE id=ANY(%s) ORDER BY id FOR KEY SHARE",
        (list(media_ids),),
    ).fetchall()
    return {row["id"]: row for row in rows}


def referenced_by_questions(conn, media_ids, *, include_drafts):
    if not media_ids:
        return set()
    status = "" if include_drafts else " AND q.status<>'draft'"
    rows = conn.execute(
        """SELECT DISTINCT mid FROM public.questions q
           CROSS JOIN LATERAL unnest(public.qj_media_ids(
             jsonb_build_object('stem',q.stem,'options',q.options))) AS mid
           WHERE mid=ANY(%s)"""
        + status,
        (list(media_ids),),
    ).fetchall()
    return {row["mid"] for row in rows}


def can_read(conn, media, user):
    if user["role"] == "teacher":
        if media["uploaded_by"] == user["id"]:
            return True
        admin = bool(user.get("is_admin"))
        return conn.execute(
            """SELECT EXISTS(SELECT 1 FROM public.questions q
              WHERE (%s OR q.status<>'draft')
                AND %s=ANY(public.qj_media_ids(jsonb_build_object('stem',q.stem,'options',q.options))))
            OR EXISTS(SELECT 1 FROM public.paper_items pi JOIN public.papers p ON p.id=pi.paper_id
              WHERE (%s OR p.created_by=%s)
                AND %s=ANY(public.qj_media_ids(pi.question_snapshot))) AS allowed""",
            (admin, media["id"], admin, user["id"], media["id"]),
        ).fetchone()["allowed"]
    now = utcnow()
    records = conn.execute(
        """SELECT DISTINCT t.id,t.status,t.published_at,t.opens_at,t.closes_at,
          t.time_limit_minutes,ts.status AS answer_status,ts.started_at,
          (ts.status='submitted' AND scored.score < pi.score AND NOT EXISTS (
            SELECT 1 FROM public.paper_items review_item
            LEFT JOIN public.answer_records review_answer ON review_answer.paper_item_id=review_item.id
              AND review_answer.task_student_id=ts.id
            WHERE review_item.paper_id=t.paper_id AND review_answer.score IS NULL
          )) AS can_read_review
          FROM public.task_students ts
          JOIN public.tasks t ON t.id=ts.task_id
          JOIN public.paper_items pi ON pi.paper_id=t.paper_id
          LEFT JOIN public.answer_records scored ON scored.paper_item_id=pi.id
            AND scored.task_student_id=ts.id
          WHERE ts.student_id=%s
            AND %s=ANY(public.qj_media_ids(pi.question_snapshot))""",
        (user["id"], media["id"]),
    ).fetchall()
    return any(
        record["can_read_review"]
        or can_read_questions(
            record,
            {"status": record["answer_status"], "started_at": record["started_at"]},
            now,
        )
        for record in records
    )


def audit_rows(conn):
    return conn.execute(
        """SELECT m.*,EXISTS(SELECT 1 FROM public.questions q
            WHERE m.id=ANY(public.qj_media_ids(jsonb_build_object('stem',q.stem,'options',q.options))))
          OR EXISTS(SELECT 1 FROM public.paper_items pi
            WHERE m.id=ANY(public.qj_media_ids(pi.question_snapshot))) AS referenced
        FROM public.media_files m ORDER BY m.id"""
    ).fetchall()
