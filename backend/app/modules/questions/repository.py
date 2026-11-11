"""Parameterized persistence for current teacher ownership and stable question pages."""

from psycopg.types.json import Jsonb


def list_questions(conn, actor_id, filters):
    conditions, values = ["q.created_by=%s"], [actor_id]
    if filters.status != "all":
        conditions.append("q.status=%s")
        values.append(filters.status)
    if filters.questionType:
        conditions.append("q.question_type=%s")
        values.append(filters.questionType)
    if filters.subject:
        conditions.append("q.subject=%s")
        values.append(filters.subject)
    if filters.knowledgeTag:
        conditions.append("q.knowledge_tags ? %s")
        values.append(filters.knowledgeTag)
    if filters.keyword:
        conditions.append("""(EXISTS(SELECT 1 FROM jsonb_array_elements(q.stem) AS blocks(value)
          WHERE value->>'type'='text' AND strpos(lower(value->>'text'),lower(%s))>0)
          OR EXISTS(SELECT 1 FROM jsonb_array_elements_text(q.knowledge_tags) AS tags(value)
            WHERE strpos(lower(value),lower(%s))>0))""")
        values.extend([filters.keyword, filters.keyword])
    rows = conn.execute(
        "WITH visible AS (SELECT q.* FROM public.questions q WHERE "
        + " AND ".join(conditions)
        + """) SELECT totals.total,page.* FROM (SELECT count(*) AS total FROM visible) totals
        LEFT JOIN LATERAL (
          SELECT * FROM visible ORDER BY updated_at DESC,id LIMIT %s OFFSET %s
        ) page ON true ORDER BY page.updated_at DESC,page.id""",
        [*values, filters.pageSize, min((filters.page - 1) * filters.pageSize, 2**63 - 1)],
    ).fetchall()
    return rows[0]["total"], [row for row in rows if row["id"] is not None]


def find_question(conn, question_id, actor_id, *, lock=False):
    return conn.execute(
        "SELECT * FROM public.questions WHERE id=%s AND created_by=%s"
        + (" FOR UPDATE" if lock else ""),
        (question_id, actor_id),
    ).fetchone()


def content_values(content):
    return (
        content["question_type"],
        content["subject"],
        Jsonb(content["stem"]),
        Jsonb(content["options"]),
        content["blank_count"],
        Jsonb(content["reference_answer"]),
        content["rubric"],
        Jsonb(content["knowledge_tags"]),
    )


def create_question(conn, content, default_score, actor_id):
    return conn.execute(
        """INSERT INTO public.questions(question_type,subject,stem,options,blank_count,
        reference_answer,rubric,knowledge_tags,default_score,created_by)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (*content_values(content), default_score, actor_id),
    ).fetchone()


def update_question(conn, question_id, content, default_score):
    return conn.execute(
        """UPDATE public.questions SET question_type=%s,subject=%s,stem=%s,options=%s,blank_count=%s,
        reference_answer=%s,rubric=%s,knowledge_tags=%s,default_score=%s WHERE id=%s RETURNING *""",
        (*content_values(content), default_score, question_id),
    ).fetchone()


def change_status(conn, question_id, status):
    return conn.execute(
        "UPDATE public.questions SET status=%s WHERE id=%s RETURNING *", (status, question_id)
    ).fetchone()
