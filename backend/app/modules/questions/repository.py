"""Parameterized persistence for current teacher ownership and stable question pages."""

from psycopg.types.json import Jsonb

from ..papers.recent import hide_recently_used_clause


def question_scope(actor, filters):
    """School-wide bank. Drafts stay visible only to administrators."""
    admin = bool(actor.get("is_admin"))
    conditions, values = [], []
    if filters.status == "draft" and not admin:
        conditions.append("false")
    elif filters.status == "all" and not admin:
        conditions.append("q.status<>'draft'")
    elif filters.status != "all":
        conditions.append("q.status=%s")
        values.append(filters.status)
    if filters.subject:
        conditions.append("q.subject=%s")
        values.append(filters.subject)
    if not conditions:
        conditions.append("true")
    return conditions, values


def assigned_point_ids(conn, actor, filters):
    conditions, values = question_scope(actor, filters)
    rows = conn.execute(
        """SELECT DISTINCT link.point_id
           FROM public.questions q
           JOIN public.question_knowledge_links link ON link.question_id=q.id
           WHERE """
        + " AND ".join(conditions)
        + " ORDER BY link.point_id",
        values,
    ).fetchall()
    return [str(row["point_id"]) for row in rows]


def list_questions(conn, actor, filters):
    conditions, values = question_scope(actor, filters)
    if filters.questionType:
        conditions.append("q.question_type=%s")
        values.append(filters.questionType)
    if filters.knowledgeNodeIds:
        conditions.append("""(SELECT count(DISTINCT selected.id) FROM public.knowledge_nodes selected
          WHERE selected.id=ANY(%s) AND EXISTS (
            SELECT 1 FROM public.question_knowledge_links link
            JOIN public.knowledge_nodes point ON point.id=link.point_id
            JOIN public.knowledge_nodes lesson ON lesson.id=point.parent_id
            JOIN public.knowledge_nodes unit ON unit.id=lesson.parent_id
            JOIN public.knowledge_nodes book ON book.id=unit.parent_id
            WHERE link.question_id=q.id AND selected.id IN(point.id,lesson.id,unit.id,book.id)
          )) >= %s""")
        values.extend(
            [
                filters.knowledgeNodeIds,
                len(set(filters.knowledgeNodeIds)) if filters.knowledgeMatch == "all" else 1,
            ]
        )
    if filters.gradeLevel:
        conditions.append("""EXISTS (
            SELECT 1 FROM public.question_knowledge_links grade_link
            JOIN public.knowledge_nodes grade_point ON grade_point.id=grade_link.point_id
            JOIN public.knowledge_nodes grade_lesson ON grade_lesson.id=grade_point.parent_id
            JOIN public.knowledge_nodes grade_unit ON grade_unit.id=grade_lesson.parent_id
            JOIN public.knowledge_nodes grade_book ON grade_book.id=grade_unit.parent_id
            WHERE grade_link.question_id=q.id AND grade_book.grade_level=%s
          )""")
        values.append(filters.gradeLevel)
    if filters.hideRecentlyUsed:
        conditions.append(hide_recently_used_clause())
        values.extend([actor["id"], filters.subject, filters.exceptPaperId, filters.exceptPaperId])
    if filters.keyword:
        conditions.append("""(EXISTS(SELECT 1 FROM jsonb_array_elements(q.stem) AS blocks(value)
          WHERE value->>'type'='text' AND strpos(lower(value->>'text'),lower(%s))>0)
          OR EXISTS(SELECT 1 FROM public.question_knowledge_links link
            JOIN public.knowledge_nodes p ON p.id=link.point_id
            JOIN public.knowledge_nodes l ON l.id=p.parent_id
            JOIN public.knowledge_nodes u ON u.id=l.parent_id
            JOIN public.knowledge_nodes b ON b.id=u.parent_id
            WHERE link.question_id=q.id AND (strpos(lower(p.name),lower(%s))>0 OR strpos(lower(l.name),lower(%s))>0 OR strpos(lower(u.name),lower(%s))>0 OR strpos(lower(b.name),lower(%s))>0)))""")
        values.extend([filters.keyword] * 5)
    where = " AND ".join(conditions)
    paging = [filters.pageSize, min((filters.page - 1) * filters.pageSize, 2**63 - 1)]
    if filters.order == "created":
        rows = list_questions_by_creation(conn, where, values, paging)
    else:
        rows = conn.execute(
            "WITH visible AS (SELECT q.* FROM public.questions q WHERE "
            + where
            + """) SELECT totals.total,page.* FROM (SELECT count(*) AS total FROM visible) totals
            LEFT JOIN LATERAL (
              SELECT * FROM visible ORDER BY updated_at DESC,id LIMIT %s OFFSET %s
            ) page ON true ORDER BY page.updated_at DESC,page.id""",
            [*values, *paging],
        ).fetchall()
    return rows[0]["total"], [row for row in rows if row["id"] is not None]


def list_questions_by_creation(conn, where, values, paging):
    # A historical receipt may have been registered after the questions were created.
    # Group by the question author's receipt, not by whoever is reading the bank.
    return conn.execute(
        """
        WITH historical_items AS (
          SELECT q.id AS question_id, receipt.id AS group_id,
                 MIN(q.created_at) OVER (PARTITION BY receipt.id) AS group_created_at,
                 entry.position, receipt.created_at AS receipt_created_at
          FROM public.question_imports receipt
          CROSS JOIN LATERAL jsonb_array_elements(receipt.result_json->'items')
            WITH ORDINALITY AS entry(item, position)
          JOIN public.questions q
            ON q.id::text=entry.item->>'questionId' AND q.created_by=receipt.teacher_id
        ), historical AS (
          SELECT DISTINCT ON (question_id) question_id,group_id,group_created_at,position
          FROM historical_items
          ORDER BY question_id,receipt_created_at,group_id,position
        ), visible AS (
          SELECT q.*,
                 COALESCE(job.created_at,historical.group_created_at,q.created_at) AS group_time,
                 COALESCE(job.id,historical.group_id,q.id) AS group_key,
                 CASE WHEN job.id IS NOT NULL THEN item.created_at END AS item_time,
                 CASE WHEN job.id IS NULL THEN historical.position END AS item_position,
                 CASE WHEN job.id IS NOT NULL THEN item.id END AS item_key
          FROM public.questions q
          LEFT JOIN public.question_import_items item ON item.question_id=q.id
          LEFT JOIN public.question_import_jobs job ON job.id=item.job_id AND job.teacher_id=q.created_by
          LEFT JOIN historical ON historical.question_id=q.id
          WHERE """
        + where
        + """
        ) SELECT totals.total,page.* FROM (SELECT count(*) AS total FROM visible) totals
        LEFT JOIN LATERAL (
          SELECT * FROM visible
          ORDER BY group_time DESC,group_key,item_time,item_position,item_key,id
          LIMIT %s OFFSET %s
        ) page ON true
        ORDER BY page.group_time DESC,page.group_key,page.item_time,page.item_position,page.item_key,page.id
        """,
        [*values, *paging],
    ).fetchall()


def find_question(conn, question_id, *, lock=False):
    return conn.execute(
        "SELECT * FROM public.questions WHERE id=%s" + (" FOR UPDATE" if lock else ""),
        (question_id,),
    ).fetchone()


def content_values(content):
    return (
        content["question_type"],
        content["subject"],
        Jsonb(content["stem"]),
        Jsonb(content["options"]),
        content["blank_count"],
        None if content["reference_answer"] is None else Jsonb(content["reference_answer"]),
        content["rubric"],
        content.get("explanation", ""),
        Jsonb(content.get("knowledge_tags", [])),
    )


def create_question(conn, content, default_score, actor_id):
    return conn.execute(
        """INSERT INTO public.questions(question_type,subject,stem,options,blank_count,
        reference_answer,rubric,explanation,knowledge_tags,default_score,created_by)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (*content_values(content), default_score, actor_id),
    ).fetchone()


def create_draft(
    conn, content, default_score, actor_id, recognition_job_id=None, source_item_key=None
):
    return conn.execute(
        """INSERT INTO public.questions(question_type,subject,stem,options,blank_count,
        reference_answer,rubric,explanation,knowledge_tags,default_score,created_by,status,
        recognition_job_id,source_item_key) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'draft',%s,%s)
        RETURNING *""",
        (*content_values(content), default_score, actor_id, recognition_job_id, source_item_key),
    ).fetchone()


def delete_draft(conn, question_id):
    return conn.execute(
        "DELETE FROM public.questions WHERE id=%s AND status='draft' RETURNING id", (question_id,)
    ).fetchone()


def update_question(conn, question_id, content, default_score):
    return conn.execute(
        """UPDATE public.questions SET question_type=%s,subject=%s,stem=%s,options=%s,blank_count=%s,
        reference_answer=%s,rubric=%s,explanation=%s,knowledge_tags=knowledge_tags,default_score=%s
        WHERE id=%s RETURNING *""",
        (*content_values(content)[:-1], default_score, question_id),
    ).fetchone()


def touch_question(conn, question_id):
    return conn.execute(
        "UPDATE public.questions SET updated_at=updated_at WHERE id=%s RETURNING *", (question_id,)
    ).fetchone()


def change_status(conn, question_id, status):
    return conn.execute(
        "UPDATE public.questions SET status=%s WHERE id=%s RETURNING *", (status, question_id)
    ).fetchone()
