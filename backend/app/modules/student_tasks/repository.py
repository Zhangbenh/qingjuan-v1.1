"""One business snapshot per student read; writes lock task before attempt."""

from psycopg.types.json import Jsonb

VISIBLE = """SELECT t.*,s.id AS task_student_id,s.student_id,s.status AS answer_status,
 s.started_at,s.saved_at,s.submitted_at,s.effective_deadline_at,s.submission_source,
 p.title AS paper_title,p.subject AS paper_subject
 FROM public.task_students s JOIN public.tasks t ON t.id=s.task_id
 JOIN public.papers p ON p.id=t.paper_id WHERE """

METRICS = """CROSS JOIN LATERAL (
 SELECT count(*)::int AS question_count,coalesce(sum(i.score),0) AS full_score
 FROM public.paper_items i WHERE i.paper_id=v.paper_id
) metrics"""

STUDENT_QUESTION_FIELDS = """'paper_item_id',i.id,'sort_order',i.sort_order,'score',i.score,
 'question_type',i.question_snapshot->'question_type',
 'stem',i.question_snapshot->'stem','options',i.question_snapshot->'options',
 'blank_count',i.question_snapshot->'blank_count'"""


def list_tasks(conn, student_id, filters):
    conditions, values = ["s.student_id=%s"], [student_id]
    if filters.keyword:
        conditions.append("strpos(lower(t.title),lower(%s))>0")
        values.append(filters.keyword)
    if filters.taskStatus:
        conditions.append("t.status=%s")
        values.append(filters.taskStatus)
    if filters.answerStatus:
        conditions.append("s.status=%s")
        values.append(filters.answerStatus)
    rows = conn.execute(
        "WITH visible AS ("
        + VISIBLE
        + " AND ".join(conditions)
        + ") SELECT totals.total,page.* FROM (SELECT count(*) AS total FROM visible) totals "
        "LEFT JOIN LATERAL (SELECT v.*,metrics.* FROM visible v "
        + METRICS
        + " ORDER BY v.published_at DESC,v.id LIMIT %s OFFSET %s) page ON true "
        "ORDER BY page.published_at DESC,page.id",
        [*values, filters.pageSize, min((filters.page - 1) * filters.pageSize, 2**63 - 1)],
    ).fetchall()
    return rows[0]["total"], [row for row in rows if row["id"] is not None]


def read_task(conn, student_id, task_id):
    # Explicit JSON projection excludes reference answers, rubric, knowledge,
    # scores, comments, drafts and the other students' assignment records.
    return conn.execute(
        "WITH visible AS (" + VISIBLE + "s.student_id=%s AND t.id=%s) SELECT v.*,metrics.*,"
        f"coalesce((SELECT jsonb_agg(jsonb_build_object({STUDENT_QUESTION_FIELDS},"
        "'answer_id',a.id,'answer_content',a.answer_content,'version',a.version) "
        "ORDER BY i.sort_order,i.id) FROM public.paper_items i "
        "LEFT JOIN public.answer_records a ON a.paper_item_id=i.id "
        "AND a.task_student_id=v.task_student_id WHERE i.paper_id=v.paper_id),'[]') AS items "
        "FROM visible v " + METRICS,
        (student_id, task_id),
    ).fetchone()


def read_receipt(conn, student_id, task_id, *, include_result, include_review):
    review_column = (
        f""", coalesce(jsonb_agg(jsonb_build_object(
                {STUDENT_QUESTION_FIELDS}, 'answer_content',a.answer_content,
                'reference_answer',i.question_snapshot->'reference_answer', 'earned_score',a.score,
                'knowledge_snapshot',i.question_snapshot->'knowledge_snapshot',
                'explanation',CASE
                    WHEN i.question_snapshot->>'explanation' ~ '[^[:space:]]'
                    THEN i.question_snapshot->>'explanation'
                    ELSE coalesce(i.question_snapshot->>'rubric','')
                END
            ) ORDER BY i.sort_order,i.id) FILTER (WHERE a.score < i.score),'[]') AS review"""
        if include_review
        else ""
    )
    result_columns = ", result.*" if include_result else ""
    result_join = (
        f"""CROSS JOIN LATERAL (
            SELECT count(*) AS question_count, count(a.score) AS graded_count,
                   sum(i.score) AS full_score, sum(a.score) AS total_score
                   {review_column}
            FROM public.paper_items i
            LEFT JOIN public.answer_records a ON a.paper_item_id=i.id AND a.task_student_id=s.id
            WHERE i.paper_id=t.paper_id AND s.status='submitted'
        ) result"""
        if include_result
        else ""
    )
    return conn.execute(
        f"""SELECT t.id,t.title,s.id AS task_student_id,s.status AS answer_status,
                   s.started_at,s.saved_at,s.submitted_at,s.effective_deadline_at,s.submission_source
                   {result_columns}
            FROM public.task_students s JOIN public.tasks t ON t.id=s.task_id
            {result_join}
            WHERE s.student_id=%s AND t.id=%s""",
        (student_id, task_id),
    ).fetchone()


def lock_context(conn, student_id, task_id):
    task = conn.execute(
        "SELECT t.* FROM public.tasks t WHERE t.id=%s AND EXISTS("
        "SELECT FROM public.task_students s WHERE s.task_id=t.id AND s.student_id=%s) "
        "FOR UPDATE OF t",
        (task_id, student_id),
    ).fetchone()
    if task is None:
        return None, None
    attempt = conn.execute(
        "SELECT * FROM public.task_students WHERE task_id=%s AND student_id=%s FOR UPDATE",
        (task_id, student_id),
    ).fetchone()
    return task, attempt


def items(conn, paper_id):
    return conn.execute(
        "SELECT * FROM public.paper_items WHERE paper_id=%s ORDER BY sort_order,id", (paper_id,)
    ).fetchall()


def answers(conn, attempt_id, *, lock=False):
    return conn.execute(
        "SELECT * FROM public.answer_records WHERE task_student_id=%s ORDER BY id"
        + (" FOR UPDATE" if lock else ""),
        (attempt_id,),
    ).fetchall()


def insert_answer(conn, attempt_id, item_id, answer):
    return conn.execute(
        "INSERT INTO public.answer_records(task_student_id,paper_item_id,answer_content) "
        "VALUES(%s,%s,%s) RETURNING *",
        (attempt_id, item_id, Jsonb(answer)),
    ).fetchone()


def update_answer(conn, answer_id, expected_version, answer):
    return conn.execute(
        "UPDATE public.answer_records SET answer_content=%s,version=version+1 "
        "WHERE id=%s AND version=%s RETURNING *",
        (Jsonb(answer), answer_id, expected_version),
    ).fetchone()
