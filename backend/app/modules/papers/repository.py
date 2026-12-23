"""Paper persistence. Callers lock the parent before altering any child records."""

from psycopg.types.json import Jsonb

from ...taught_scope import taught_grade_levels


def list_papers(conn, actor_id, filters, *, include_others=False):
    conditions, values = [], []
    if not include_others:
        conditions.append("p.created_by=%s")
        values.append(actor_id)
    if filters.status != "all":
        conditions.append("p.status=%s")
        values.append(filters.status)
    if filters.subject:
        conditions.append("p.subject=%s")
        values.append(filters.subject)
    if filters.keyword:
        conditions.append("strpos(lower(p.title),lower(%s))>0")
        values.append(filters.keyword)
    if filters.gradeLevel is not None:
        conditions.append("p.grade_level=%s")
        values.append(filters.gradeLevel)
    elif filters.gradeScope == "teaching":
        grades = taught_grade_levels(conn, actor_id)
        if grades:
            conditions.append(
                "(p.grade_level=ANY(%s) OR (p.grade_level IS NULL AND p.created_by=%s))"
            )
            values.extend([grades, actor_id])
    if not conditions:
        conditions.append("true")
    rows = conn.execute(
        "WITH visible AS (SELECT p.* FROM public.papers p WHERE "
        + " AND ".join(conditions)
        + """) SELECT totals.total,page.* FROM (SELECT count(*) AS total FROM visible) totals
        LEFT JOIN LATERAL (
          SELECT p.*, creator.name AS created_by_name,
            EXISTS(SELECT 1 FROM public.tasks t WHERE t.paper_id=p.id) AS has_tasks,
            (SELECT count(*) FROM public.paper_items i WHERE i.paper_id=p.id) AS question_count,
            (SELECT coalesce(sum(i.score),0) FROM public.paper_items i WHERE i.paper_id=p.id) AS full_score
          FROM visible p JOIN public.users creator ON creator.id=p.created_by
          ORDER BY p.updated_at DESC,p.id LIMIT %s OFFSET %s
        ) page ON true ORDER BY page.updated_at DESC,page.id""",
        [*values, filters.pageSize, min((filters.page - 1) * filters.pageSize, 2**63 - 1)],
    ).fetchall()
    return rows[0]["total"], [row for row in rows if row["id"] is not None]


def find_paper(conn, paper_id, actor_id, *, lock=False, include_others=False):
    suffix = " FOR SHARE OF p" if lock == "share" else " FOR UPDATE OF p" if lock else ""
    owner = "" if include_others else " AND created_by=%s"
    params = (paper_id,) if include_others else (paper_id, actor_id)
    return conn.execute(
        "SELECT p.*, creator.name AS created_by_name FROM public.papers p "
        "JOIN public.users creator ON creator.id=p.created_by WHERE p.id=%s"
        + owner
        + suffix,
        params,
    ).fetchone()


def list_items(conn, paper_id, *, lock=False):
    return conn.execute(
        "SELECT * FROM public.paper_items WHERE paper_id=%s ORDER BY sort_order,id"
        + (" FOR UPDATE" if lock else ""),
        (paper_id,),
    ).fetchall()


def create_paper(conn, title, subject, description, actor_id, grade_level=None):
    return conn.execute(
        """INSERT INTO public.papers(title,subject,description,created_by,grade_level)
        VALUES(%s,%s,%s,%s,%s) RETURNING *""",
        (title, subject, description, actor_id, grade_level),
    ).fetchone()


def update_paper(conn, paper_id, title, subject, description, grade_level):
    return conn.execute(
        """UPDATE public.papers SET title=%s,subject=%s,description=%s,grade_level=%s
        WHERE id=%s RETURNING *""",
        (title, subject, description, grade_level, paper_id),
    ).fetchone()


def change_subject(conn, paper_id, subject):
    conn.execute("UPDATE public.papers SET subject=%s WHERE id=%s", (subject, paper_id))


def defer_item_order(conn):
    conn.execute("SET CONSTRAINTS public.paper_items_order_key DEFERRED")


def create_item(
    conn,
    paper_id,
    item_id,
    source_question_id,
    order,
    score,
    content,
    *,
    created_at=None,
    updated_at=None,
):
    return conn.execute(
        """INSERT INTO public.paper_items(id,paper_id,source_question_id,sort_order,score,
        question_snapshot,created_at,updated_at)
        VALUES(%s,%s,%s,%s,%s,%s,coalesce(%s,clock_timestamp()),coalesce(%s,clock_timestamp()))
        RETURNING *""",
        (
            item_id,
            paper_id,
            source_question_id,
            order,
            score,
            Jsonb(content),
            created_at,
            updated_at,
        ),
    ).fetchone()


def update_item(conn, item_id, order, score, content):
    return conn.execute(
        """UPDATE public.paper_items SET sort_order=%s,score=%s,question_snapshot=%s
        WHERE id=%s RETURNING *""",
        (order, score, Jsonb(content), item_id),
    ).fetchone()


def delete_item(conn, item_id):
    conn.execute("DELETE FROM public.paper_items WHERE id=%s", (item_id,))


def lock_source_questions(conn, source_ids):
    if not source_ids:
        return {}
    rows = conn.execute(
        """SELECT * FROM public.questions WHERE id=ANY(%s)
        ORDER BY id FOR SHARE""",
        (list(source_ids),),
    ).fetchall()
    return {row["id"]: row for row in rows}


def source_explanations(conn, items):
    ids = [row["source_question_id"] for row in items if row.get("source_question_id")]
    if not ids:
        return {}
    rows = conn.execute(
        "SELECT id, explanation FROM public.questions WHERE id = ANY(%s)", (ids,)
    ).fetchall()
    return {row["id"]: row["explanation"] for row in rows}


def has_tasks(conn, paper_id):
    return conn.execute(
        "SELECT EXISTS(SELECT 1 FROM public.tasks WHERE paper_id=%s) AS value", (paper_id,)
    ).fetchone()["value"]


def archive_paper(conn, paper_id):
    return conn.execute(
        "UPDATE public.papers SET status='archived' WHERE id=%s RETURNING *", (paper_id,)
    ).fetchone()


def delete_paper(conn, paper_id):
    conn.execute("DELETE FROM public.papers WHERE id=%s", (paper_id,))
