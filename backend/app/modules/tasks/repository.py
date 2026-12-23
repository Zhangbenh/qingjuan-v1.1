"""Task SQL. Publication owns one transaction; read packets share one MVCC snapshot."""

import hashlib

from ...taught_scope import taught_grade_levels

VISIBLE = """SELECT t.*,p.title AS paper_title,p.subject AS paper_subject,
    p.description AS paper_description,p.status AS paper_status,
    p.grade_level AS paper_grade_level,
    p.created_at AS paper_created_at,p.updated_at AS paper_updated_at,
    publisher.name AS published_by_name
    FROM public.tasks t JOIN public.papers p ON p.id=t.paper_id
    JOIN public.users publisher ON publisher.id=t.published_by WHERE """

METRICS = """
paper_metrics AS (
 SELECT v.id AS task_id,count(i.id)::int AS question_count,
   coalesce(sum(i.score),0) AS full_score
 FROM visible v JOIN public.paper_items i ON i.paper_id=v.paper_id GROUP BY v.id
), recipients AS (
 SELECT s.*,pm.question_count,a.answer_count,a.graded_count,a.answer_score,
   CASE WHEN s.status<>'submitted' THEN 'not_submitted'
     WHEN a.answer_count=pm.question_count AND a.graded_count=pm.question_count THEN 'graded'
     ELSE 'pending' END AS grading_status
 FROM public.task_students s JOIN visible v ON v.id=s.task_id
 JOIN paper_metrics pm ON pm.task_id=s.task_id
 CROSS JOIN LATERAL (
   SELECT count(*)::int AS answer_count,count(ar.score)::int AS graded_count,
     coalesce(sum(ar.score),0) AS answer_score
   FROM public.answer_records ar JOIN public.paper_items ai ON ai.id=ar.paper_item_id
   WHERE ar.task_student_id=s.id AND ai.paper_id=v.paper_id
 ) a
), task_progress AS (
 SELECT r.task_id,jsonb_build_object(
   'expected',count(*),
   'submitted',count(*) FILTER(WHERE r.status='submitted'),
   'pending',count(*) FILTER(WHERE r.grading_status='pending'),
   'graded',count(*) FILTER(WHERE r.grading_status='graded'),
   'questionCount',max(r.question_count),
   'pendingAnswers',coalesce(sum(r.answer_count-r.graded_count) FILTER(WHERE r.status='submitted'),0),
   'gradedAnswers',coalesce(sum(r.graded_count) FILTER(WHERE r.status='submitted'),0)
 ) AS progress FROM recipients r GROUP BY r.task_id
), class_groups AS (
 SELECT r.task_id,r.class_id,r.class_name_snapshot,r.school_year_snapshot,
   r.grade_level_snapshot,count(*)::int AS expected
 FROM recipients r GROUP BY r.task_id,r.class_id,r.class_name_snapshot,
   r.school_year_snapshot,r.grade_level_snapshot
), task_classes AS (
 SELECT c.task_id,jsonb_agg(jsonb_build_object(
   'classId',c.class_id,'name',c.class_name_snapshot,'schoolYear',c.school_year_snapshot,
   'gradeLevel',c.grade_level_snapshot,'expected',c.expected
 ) ORDER BY c.school_year_snapshot,c.grade_level_snapshot,c.class_id) AS classes
 FROM class_groups c GROUP BY c.task_id
)
"""


def page_offset(filters):
    return min((filters.page - 1) * filters.pageSize, 2**63 - 1)


def list_tasks(conn, actor_id, filters, *, include_others=False):
    conditions, parameters = ([], []) if include_others else (["t.published_by=%s"], [actor_id])
    if not conditions:
        conditions.append("true")
    if filters.keyword:
        conditions.append("strpos(lower(t.title),lower(%s))>0")
        parameters.append(filters.keyword)
    if filters.status == "active":
        conditions.append("t.status='open'")
        conditions.append("(t.opens_at IS NULL OR t.opens_at<=statement_timestamp())")
        conditions.append("(t.closes_at IS NULL OR t.closes_at>statement_timestamp())")
    elif filters.status:
        conditions.append("t.status=%s")
        parameters.append(filters.status)
    if filters.subject:
        conditions.append("p.subject=%s")
        parameters.append(filters.subject)
    if filters.from_:
        conditions.append("t.published_at>=%s")
        parameters.append(filters.from_)
    if filters.to:
        conditions.append("t.published_at<%s")
        parameters.append(filters.to)
    scope = ["s.task_id=t.id"]
    for value, column in (
        (filters.schoolYear, "s.school_year_snapshot"),
        (filters.gradeLevel, "s.grade_level_snapshot"),
        (filters.classId, "s.class_id"),
    ):
        if value is not None:
            scope.append(column + "=%s")
            parameters.append(value)
    if filters.gradeLevel is None and filters.gradeScope == "teaching":
        grades = taught_grade_levels(conn, actor_id)
        if grades:
            scope.append("s.grade_level_snapshot=ANY(%s)")
            parameters.append(grades)
    if len(scope) > 1:
        conditions.append(
            "EXISTS(SELECT 1 FROM public.task_students s WHERE " + " AND ".join(scope) + ")"
        )
    rows = conn.execute(
        "WITH visible AS ("
        + VISIBLE
        + " AND ".join(conditions)
        + "),"
        + METRICS
        + """ SELECT totals.total,page.* FROM (SELECT count(*) AS total FROM visible) totals
        LEFT JOIN LATERAL (
          SELECT v.*,pm.question_count,pm.full_score,tp.progress,tc.classes
          FROM visible v JOIN paper_metrics pm ON pm.task_id=v.id
          JOIN task_progress tp ON tp.task_id=v.id JOIN task_classes tc ON tc.task_id=v.id
          ORDER BY v.published_at DESC,v.id LIMIT %s OFFSET %s
        ) page ON true ORDER BY page.published_at DESC,page.id""",
        [*parameters, filters.pageSize, page_offset(filters)],
    ).fetchall()
    return rows[0]["total"], [row for row in rows if row["id"] is not None]


def read_task(conn, actor_id, task_id, *, include_others=False):
    clause = "t.id=%s" if include_others else "t.id=%s AND t.published_by=%s"
    params = (task_id,) if include_others else (task_id, actor_id)
    return conn.execute(
        "WITH visible AS ("
        + VISIBLE
        + clause
        + "),"
        + METRICS
        + """ SELECT v.*,pm.question_count,pm.full_score,tp.progress,tc.classes,
        (SELECT jsonb_agg(jsonb_build_object('paperItemId',i.id,'order',i.sort_order,
          'questionType',i.question_snapshot->>'question_type','score',i.score) ORDER BY i.sort_order,i.id)
          FROM public.paper_items i WHERE i.paper_id=v.paper_id) AS questions
        FROM visible v JOIN paper_metrics pm ON pm.task_id=v.id
        JOIN task_progress tp ON tp.task_id=v.id JOIN task_classes tc ON tc.task_id=v.id""",
        params,
    ).fetchone()


def collection(conn, actor_id, task_id, filters, *, include_others=False):
    scope_where = "true" if filters.classId is None else "r.class_id=%s"
    clause = "t.id=%s" if include_others else "t.id=%s AND t.published_by=%s"
    parameters = [task_id] if include_others else [task_id, actor_id]
    if filters.classId is not None:
        parameters.append(filters.classId)
    conditions = []
    if filters.keyword:
        conditions.append(
            "(strpos(lower(r.student_name_snapshot),lower(%s))>0 OR strpos(r.student_number_snapshot,%s)>0)"
        )
        parameters.extend([filters.keyword, filters.keyword])
    if filters.answerStatus:
        conditions.append("r.status=%s")
        parameters.append(filters.answerStatus)
    if filters.gradingStatus:
        conditions.append("r.grading_status=%s")
        parameters.append(filters.gradingStatus)
    filtered_where = " AND ".join(conditions) if conditions else "true"
    rows = conn.execute(
        "WITH visible AS ("
        + VISIBLE
        + clause
        + "),"
        + METRICS
        + ",scoped AS (SELECT r.* FROM recipients r WHERE "
        + scope_where
        + "),"
        + "filtered AS (SELECT r.* FROM scoped r WHERE "
        + filtered_where
        + ")"
        + """ SELECT (SELECT id FROM visible) AS visible_task_id,
        EXISTS(SELECT 1 FROM scoped) AS scope_exists,totals.total,
        (SELECT jsonb_build_object(
          'expected',count(*),'submitted',count(*) FILTER(WHERE r.status='submitted'),
          'pending',count(*) FILTER(WHERE r.grading_status='pending'),
          'graded',count(*) FILTER(WHERE r.grading_status='graded'),
          'questionCount',(SELECT question_count FROM paper_metrics),
          'pendingAnswers',coalesce(sum(r.answer_count-r.graded_count) FILTER(WHERE r.status='submitted'),0),
          'gradedAnswers',coalesce(sum(r.graded_count) FILTER(WHERE r.status='submitted'),0)
         ) FROM scoped r) AS progress,page.*
        FROM (SELECT count(*) AS total FROM filtered) totals
        LEFT JOIN LATERAL (
          SELECT * FROM filtered ORDER BY student_number_snapshot,id LIMIT %s OFFSET %s
        ) page ON true ORDER BY page.student_number_snapshot,page.id""",
        [*parameters, filters.pageSize, page_offset(filters)],
    ).fetchall()
    return rows[0], [row for row in rows if row["id"] is not None]


def lock_request(conn, request_id):
    key = int.from_bytes(hashlib.sha256(request_id.bytes).digest()[:4], "big", signed=True)
    conn.execute("SELECT pg_advisory_xact_lock(175035,%s)", (key,))


def find_task(conn, task_id, *, lock=False):
    return conn.execute(
        "SELECT * FROM public.tasks WHERE id=%s" + (" FOR UPDATE" if lock else ""),
        (task_id,),
    ).fetchone()


def recipient_class_ids(conn, task_id):
    return {
        row["class_id"]
        for row in conn.execute(
            "SELECT DISTINCT class_id FROM public.task_students WHERE task_id=%s", (task_id,)
        ).fetchall()
    }


def recipient_student_ids(conn, task_id):
    return {
        row["student_id"]
        for row in conn.execute(
            "SELECT student_id FROM public.task_students WHERE task_id=%s", (task_id,)
        ).fetchall()
    }


def lock_paper(conn, paper_id, actor_id):
    return conn.execute(
        "SELECT * FROM public.papers WHERE id=%s AND created_by=%s FOR UPDATE",
        (paper_id, actor_id),
    ).fetchone()


def lock_classes(conn, class_ids):
    return {
        row["id"]: row
        for row in conn.execute(
            "SELECT * FROM public.classes WHERE id=ANY(%s) ORDER BY id FOR UPDATE",
            (list(class_ids),),
        ).fetchall()
    }


def lock_memberships(conn, class_ids):
    return conn.execute(
        """SELECT * FROM public.class_members WHERE class_id=ANY(%s) AND left_at IS NULL
        ORDER BY class_id,user_id,id FOR UPDATE""",
        (list(class_ids),),
    ).fetchall()


def lock_students(conn, student_ids):
    if not student_ids:
        return {}
    return {
        row["id"]: row
        for row in conn.execute(
            "SELECT * FROM public.users WHERE id=ANY(%s) AND role='student' ORDER BY id FOR SHARE",
            (list(student_ids),),
        ).fetchall()
    }


def lock_paper_status(conn, paper_id):
    return conn.execute(
        "UPDATE public.papers SET status='locked' WHERE id=%s RETURNING *", (paper_id,)
    ).fetchone()


def create_task(
    conn,
    request_id,
    paper_id,
    title,
    instructions,
    actor_id,
    now,
    *,
    opens_at=None,
    closes_at=None,
    time_limit_minutes=None,
    recipient_mode="class",
):
    return conn.execute(
        """INSERT INTO public.tasks(id,paper_id,title,instructions,published_by,published_at,
        opens_at,closes_at,time_limit_minutes,recipient_mode)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (
            request_id,
            paper_id,
            title,
            instructions,
            actor_id,
            now,
            opens_at,
            closes_at,
            time_limit_minutes,
            recipient_mode,
        ),
    ).fetchone()


def create_recipient(conn, task_id, student, classroom):
    return conn.execute(
        """INSERT INTO public.task_students(task_id,student_id,student_name_snapshot,
        student_number_snapshot,class_id,class_name_snapshot,school_year_snapshot,grade_level_snapshot)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
        (
            task_id,
            student["id"],
            student["name"],
            student["identity_number"],
            classroom["id"],
            classroom["name"],
            classroom["school_year"],
            classroom["grade_level"],
        ),
    ).fetchone()


def close_task(conn, task_id, now):
    return conn.execute(
        "UPDATE public.tasks SET status='closed',closed_at=%s WHERE id=%s RETURNING *",
        (now, task_id),
    ).fetchone()
