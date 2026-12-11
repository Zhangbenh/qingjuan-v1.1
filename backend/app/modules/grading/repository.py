"""Grade SQL: one snapshot per read and task-before-attempt-before-answer writes."""

from psycopg.types.json import Jsonb

SNAPSHOT_FIELDS = """s.id AS task_student_id,s.task_id,s.status AS answer_status,
 s.student_id,s.student_name_snapshot,s.student_number_snapshot,s.class_id,
 s.class_name_snapshot,s.school_year_snapshot,s.grade_level_snapshot,s.submitted_at"""
ANSWER_FIELDS = """a.id AS answer_id,a.answer_content,a.version,a.score,a.comment,a.graded_by,
 a.graded_at,a.grading_source,a.grading_draft,a.updated_at,
 i.id AS paper_item_id,i.sort_order,i.score AS full_score,i.question_snapshot"""


def read_answer(conn, actor_id, task_id, answer_id, *, include_others=False):
    return conn.execute(
        "SELECT " + SNAPSHOT_FIELDS + "," + ANSWER_FIELDS + ",t.published_by,"
        "publisher.name AS published_by_name FROM public.tasks t "
        "JOIN public.users publisher ON publisher.id=t.published_by "
        "JOIN public.task_students s ON s.task_id=t.id "
        "JOIN public.answer_records a ON a.task_student_id=s.id AND a.id=%s "
        "JOIN public.paper_items i ON i.id=a.paper_item_id AND i.paper_id=t.paper_id "
        "WHERE t.id=%s AND (%s::boolean OR t.published_by=%s)",
        (answer_id, task_id, include_others, actor_id),
    ).fetchone()


def read_submission(conn, actor_id, task_id, attempt_id, *, include_others=False):
    return conn.execute(
        "SELECT t.id AS visible_task_id,t.published_by,publisher.name AS published_by_name,"
        + SNAPSHOT_FIELDS
        + ","
        + ANSWER_FIELDS
        + " FROM public.tasks t JOIN public.users publisher ON publisher.id=t.published_by "
        "LEFT JOIN public.task_students s ON s.task_id=t.id AND s.id=%s "
        "JOIN public.paper_items i ON i.paper_id=t.paper_id "
        "LEFT JOIN public.answer_records a ON a.task_student_id=s.id AND a.paper_item_id=i.id "
        "AND s.status='submitted' WHERE t.id=%s AND (%s::boolean OR t.published_by=%s) "
        "ORDER BY i.sort_order,i.id",
        (attempt_id, task_id, include_others, actor_id),
    ).fetchall()


def lock_answer(conn, actor_id, task_id, answer_id):
    task = conn.execute(
        "SELECT * FROM public.tasks WHERE id=%s AND published_by=%s FOR UPDATE", (task_id, actor_id)
    ).fetchone()
    if task is None:
        return None, None, None
    attempt = conn.execute(
        "SELECT s.* FROM public.task_students s WHERE s.task_id=%s "
        "AND EXISTS(SELECT FROM public.answer_records a WHERE a.task_student_id=s.id AND a.id=%s) "
        "FOR UPDATE OF s",
        (task_id, answer_id),
    ).fetchone()
    if attempt is None:
        return task, None, None
    answer = conn.execute(
        "SELECT a.*,i.score AS full_score FROM public.answer_records a "
        "JOIN public.paper_items i ON i.id=a.paper_item_id AND i.paper_id=%s "
        "WHERE a.id=%s AND a.task_student_id=%s FOR UPDATE OF a",
        (task["paper_id"], answer_id, attempt["id"]),
    ).fetchone()
    return task, attempt, answer


def save_draft(conn, answer_id, version, draft):
    return conn.execute(
        "UPDATE public.answer_records SET grading_draft=%s,version=version+1 "
        "WHERE id=%s AND version=%s RETURNING id",
        (Jsonb(draft), answer_id, version),
    ).fetchone()


def discard_draft(conn, answer_id, version):
    return conn.execute(
        "UPDATE public.answer_records SET grading_draft=NULL,version=version+1 "
        "WHERE id=%s AND version=%s RETURNING id",
        (answer_id, version),
    ).fetchone()


def confirm_grade(conn, answer_id, version, score, comment, actor_id, now):
    return conn.execute(
        "UPDATE public.answer_records SET score=%s,comment=%s,graded_by=%s,graded_at=%s,"
        "grading_source='teacher',grading_draft=NULL,version=version+1 "
        "WHERE id=%s AND version=%s RETURNING id",
        (score, comment, actor_id, now, answer_id, version),
    ).fetchone()


def queue(conn, actor_id, task_id, filters, boundary, *, include_others=False):
    review = {"all": "true", "pending": "e.pending_count>0", "graded": "e.pending_count=0"}[
        filters.reviewStatus
    ]
    if filters.mode == "student":
        entries = (
            "SELECT s.*,s.id AS entry_id,s.student_number_snapshot AS sort_number FROM scoped s"
        )
        projection = """jsonb_build_object('entryId',p.entry_id,'sortNumber',p.sort_number,
          'taskStudentId',p.id,'studentId',p.student_id,'name',p.student_name_snapshot,
          'number',p.student_number_snapshot,'classId',p.class_id,'className',p.class_name_snapshot,
          'schoolYear',p.school_year_snapshot,'gradeLevel',p.grade_level_snapshot,
          'questionCount',p.question_count,'gradedQuestionCount',p.graded_count,
          'pendingQuestionCount',p.pending_count,
          'totalScore',CASE WHEN p.pending_count=0 THEN p.total_score ELSE NULL END,
          'submittedAt',p.submitted_at)"""
    else:
        entries = (
            """SELECT s.*,a.id AS entry_id,s.student_number_snapshot AS sort_number,
          a.id AS answer_id,a.paper_item_id,a.score,a.version,a.grading_draft,
          CASE WHEN a.score IS NULL THEN 1 ELSE 0 END AS entry_pending
          FROM scoped s JOIN public.answer_records a ON a.task_student_id=s.id AND a.paper_item_id="""
            + "%s"
        )
        review = {"all": "true", "pending": "e.entry_pending=1", "graded": "e.entry_pending=0"}[
            filters.reviewStatus
        ]
        projection = """jsonb_build_object('entryId',p.entry_id,'sortNumber',p.sort_number,
          'answerId',p.answer_id,'taskStudentId',p.id,'paperItemId',p.paper_item_id,
          'studentId',p.student_id,'name',p.student_name_snapshot,'number',p.student_number_snapshot,
          'classId',p.class_id,'className',p.class_name_snapshot,'schoolYear',p.school_year_snapshot,
          'gradeLevel',p.grade_level_snapshot,'score',p.score,'hasConfirmedGrade',p.score IS NOT NULL,
          'hasDraft',p.grading_draft IS NOT NULL,'version',p.version,'submittedAt',p.submitted_at)"""
    # All metadata, anchor verification, counters and page rows share this one snapshot.
    query = (
        """WITH visible AS (
      SELECT * FROM public.tasks WHERE id=%s AND (%s::boolean OR published_by=%s)
    ), question_metrics AS (
      SELECT count(*)::int AS question_count FROM public.paper_items i JOIN visible t ON t.paper_id=i.paper_id
    ), scoped AS (
      SELECT s.*,q.question_count,a.graded_count,a.total_score,
        q.question_count-a.graded_count AS pending_count
      FROM public.task_students s JOIN visible t ON t.id=s.task_id CROSS JOIN question_metrics q
      CROSS JOIN LATERAL (SELECT count(ar.score)::int AS graded_count,coalesce(sum(ar.score),0) AS total_score
        FROM public.answer_records ar JOIN public.paper_items i ON i.id=ar.paper_item_id
        WHERE ar.task_student_id=s.id AND i.paper_id=t.paper_id) a
      WHERE s.status='submitted' AND (%s::uuid IS NULL OR s.class_id=%s::uuid)
    ), entries AS ("""
        + entries
        + "),eligible AS (SELECT * FROM entries e WHERE "
        + review
        + """),
    anchor AS (SELECT sort_number,entry_id FROM entries WHERE entry_id=%s::uuid),
    position AS (SELECT coalesce(%s::text,(SELECT sort_number FROM anchor)) AS number,
      coalesce(%s::uuid,(SELECT entry_id FROM anchor)) AS id),
    forward AS (SELECT e.* FROM eligible e CROSS JOIN position pos WHERE pos.id IS NULL
      OR (e.sort_number COLLATE "C",e.entry_id)>(pos.number COLLATE "C",pos.id)),
    selected AS (SELECT * FROM forward UNION ALL SELECT * FROM eligible
      WHERE %s::boolean AND NOT EXISTS(SELECT FROM forward)),
    page AS (SELECT * FROM selected ORDER BY sort_number COLLATE "C",entry_id LIMIT %s)
    SELECT EXISTS(SELECT FROM visible) AS visible_task,
      (%s::uuid IS NULL OR EXISTS(SELECT FROM public.task_students s JOIN visible t ON t.id=s.task_id WHERE s.class_id=%s::uuid)) AS scope_exists,
      (%s::uuid IS NULL OR EXISTS(SELECT FROM public.paper_items i JOIN visible t ON t.paper_id=i.paper_id WHERE i.id=%s::uuid)) AS item_exists,
      (%s::uuid IS NULL OR EXISTS(SELECT FROM anchor)) AS anchor_exists,
      (%s::uuid IS NULL OR EXISTS(SELECT FROM entries e WHERE e.entry_id=%s::uuid AND e.sort_number=%s::text)) AS cursor_valid,
      (SELECT count(*) FROM eligible) AS total_items,
      (SELECT count(*) FROM scoped) AS submitted_students,
      (SELECT count(*) FROM scoped WHERE pending_count>0) AS pending_students,
      (SELECT count(*) FROM scoped WHERE pending_count=0) AS graded_students,
      """
        + (
            "(SELECT coalesce(sum(pending_count),0) FROM scoped) AS pending_answers,(SELECT coalesce(sum(graded_count),0) FROM scoped) AS graded_answers,"
            if filters.mode == "student"
            else "(SELECT count(*) FROM entries WHERE score IS NULL) AS pending_answers,      (SELECT count(*) FROM entries WHERE score IS NOT NULL) AS graded_answers,"
        )
        + """
      (SELECT published_by FROM visible) AS published_by,
      (SELECT u.name FROM public.users u JOIN visible v ON v.published_by=u.id) AS published_by_name,
      coalesce((SELECT jsonb_agg("""
        + projection
        + """ ORDER BY p.sort_number COLLATE "C",p.entry_id) FROM page p),'[]') AS items"""
    )
    number, entry_id = (None, None) if boundary is None else boundary
    params = [task_id, include_others, actor_id, filters.classId, filters.classId]
    if filters.mode == "question":
        params.append(filters.paperItemId)
    params.extend(
        [
            filters.after,
            number,
            entry_id,
            filters.after is not None and filters.reviewStatus == "pending",
            filters.pageSize + 1,
            filters.classId,
            filters.classId,
            filters.paperItemId,
            filters.paperItemId,
            filters.after,
            entry_id,
            entry_id,
            number,
        ]
    )
    return conn.execute(query, params).fetchone()
