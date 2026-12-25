"""One SQL statement per packet: every count and cell shares one MVCC snapshot.

Decimals inside JSON packets travel as text so the JSON decoder cannot round them
through a binary float before the service performs its decimal arithmetic.
"""

from ..tasks.repository import page_offset

SCOPE = """
WITH visible AS (
 SELECT t.id,t.paper_id,t.published_by,u.name AS published_by_name
 FROM public.tasks t JOIN public.users u ON u.id=t.published_by
 WHERE t.id=%s AND (%s::boolean OR t.published_by=%s)
), items AS (
 SELECT i.* FROM public.paper_items i JOIN visible v ON v.paper_id=i.paper_id
), scoped AS (
 SELECT s.* FROM public.task_students s JOIN visible v ON v.id=s.task_id
 WHERE (%s::uuid IS NULL OR s.class_id=%s)
)
"""


def score_ctes(scope):
    # Scope is one of our fixed CTE names, never request input.
    return f""", answers AS (
 SELECT a.id,a.task_student_id,a.paper_item_id,a.answer_content,a.score,i.score AS item_score
 FROM public.answer_records a JOIN {scope} s ON s.id=a.task_student_id
 JOIN items i ON i.id=a.paper_item_id WHERE s.status='submitted'
), totals AS (
 SELECT s.id,s.status,count(a.id) AS answer_count,count(a.score) AS graded_count,
 sum(a.score) AS total_score
 FROM {scope} s LEFT JOIN answers a ON a.task_student_id=s.id GROUP BY s.id,s.status
), complete AS MATERIALIZED (
 SELECT * FROM totals WHERE status='submitted' AND
 answer_count=(SELECT count(*) FROM items) AND graded_count=(SELECT count(*) FROM items)
)
"""


# The answer contract contains strings or arrays of strings. Empty/whitespace
# arrays are unanswered; a partial fill and the string "false" are answered.
WHITESPACE = "U&'" + "".join(f"\\{code:04X}" for code in range(0x3001) if chr(code).isspace()) + "'"
UNANSWERED = f"""(CASE WHEN jsonb_typeof(a.answer_content)='array' THEN
 NOT EXISTS(SELECT 1 FROM jsonb_array_elements_text(a.answer_content) e(value)
   WHERE btrim(e.value, {WHITESPACE})<>'')
 ELSE coalesce(btrim(a.answer_content #>> '{{}}', {WHITESPACE}),'')='' END)"""

ANSWER_OPTIONS = """CASE i.question_snapshot->>'question_type'
 WHEN 'single' THEN jsonb_build_array(a.answer_content)
 WHEN 'judge' THEN jsonb_build_array(a.answer_content)
 WHEN 'multiple' THEN a.answer_content ELSE '[]'::jsonb END"""

QUESTION_OPTIONS = """CASE i.question_snapshot->>'question_type'
 WHEN 'judge' THEN '[{"id":"true"},{"id":"false"}]'::jsonb
 WHEN 'single' THEN i.question_snapshot->'options'
 WHEN 'multiple' THEN i.question_snapshot->'options'
 ELSE '[]'::jsonb END"""


def parameters(actor_id, task_id, filters, *, include_others=False):
    return [task_id, include_others, actor_id, filters.classId, filters.classId]


def analysis(conn, actor_id, task_id, filters, *, include_others=False):
    return conn.execute(
        SCOPE
        + score_ctes("scoped")
        # Group answers by item id alone: a key holding the snapshot jsonb sorts or hashes
        # every answer row with it and exceeds the statement timeout on large papers.
        + ", answer_stats AS (SELECT a.paper_item_id,"
        + "count(a.id) AS submitted_count,count(a.score) AS graded_count,"
        + "sum(a.score) AS score_sum,"
        + "count(a.id) FILTER(WHERE a.score=a.item_score) AS full_count,"
        + "count(a.id) FILTER(WHERE "
        + UNANSWERED
        + ") AS unanswered FROM answers a GROUP BY a.paper_item_id"
        + "), question_stats AS (SELECT i.id,i.sort_order,i.score,i.question_snapshot,"
        + "coalesce(x.submitted_count,0) AS submitted_count,"
        + "coalesce(x.graded_count,0) AS graded_count,x.score_sum,"
        + "coalesce(x.full_count,0) AS full_count,coalesce(x.unanswered,0) AS unanswered "
        + f"""FROM items i LEFT JOIN answer_stats x ON x.paper_item_id=i.id), option_counts AS (
          SELECT a.paper_item_id,e.option_id,count(DISTINCT a.task_student_id) AS count
          FROM answers a JOIN items i ON i.id=a.paper_item_id
          CROSS JOIN LATERAL jsonb_array_elements_text({ANSWER_OPTIONS}) e(option_id)
          GROUP BY a.paper_item_id,e.option_id
        ), option_packets AS (
          SELECT i.id,jsonb_object_agg(o.value->>'id',coalesce(c.count,0)) AS counts
          FROM items i CROSS JOIN LATERAL jsonb_array_elements({QUESTION_OPTIONS}) o
          LEFT JOIN option_counts c ON c.paper_item_id=i.id AND c.option_id=o.value->>'id'
          GROUP BY i.id
        ) """
        + """SELECT (SELECT id FROM visible) AS visible_task_id,
        (SELECT published_by FROM visible) AS published_by,
        (SELECT published_by_name FROM visible) AS published_by_name,
        EXISTS(SELECT 1 FROM scoped) AS scope_exists,statement_timestamp() AS as_of,
        (SELECT sum(score) FROM items) AS full_score,
        (SELECT count(*) FROM scoped) AS expected,
        (SELECT count(*) FROM scoped WHERE status='submitted') AS submitted,
        (SELECT count(*) FROM complete) AS graded,
        (SELECT avg(total_score) FROM complete) AS average,
        (SELECT min(total_score) FROM complete) AS minimum,
        (SELECT max(total_score) FROM complete) AS maximum,
        coalesce((SELECT jsonb_agg(jsonb_build_object(
          'id',q.id,'order',q.sort_order,'fullScore',q.score::text,
          'snapshot',q.question_snapshot,'gradedCount',q.graded_count,
          'scoreSum',q.score_sum::text,'fullCount',q.full_count,'unanswered',q.unanswered,
          'optionCounts',coalesce(o.counts,'{}'::jsonb)
        ) ORDER BY q.sort_order,q.id) FROM question_stats q LEFT JOIN option_packets o ON o.id=q.id),
        '[]'::jsonb) AS questions,
        ARRAY(SELECT (SELECT count(*) FROM complete c
          WHERE c.total_score*5>=(SELECT sum(score) FROM items)*band
            AND (band=4 OR c.total_score*5<(SELECT sum(score) FROM items)*(band+1)))
          FROM generate_series(0,4) band ORDER BY band) AS distribution""",
        parameters(actor_id, task_id, filters, include_others=include_others),
    ).fetchone()


def results(conn, actor_id, task_id, filters, *, include_others=False):
    order = 's.student_number_snapshot COLLATE "C",s.id'
    if filters.sort == "number":
        ctes = (
            f", page AS (SELECT s.* FROM scoped s ORDER BY {order} LIMIT %s OFFSET %s)"
            + score_ctes("page")
        )
        page_answers = "answers"
    else:
        direction = "ASC" if filters.sort == "score_asc" else "DESC"
        order = f"c.total_score {direction} NULLS LAST,{order}"
        ctes = (
            score_ctes("scoped")
            + f""", page AS (
              SELECT s.* FROM scoped s LEFT JOIN complete c ON c.id=s.id
              ORDER BY {order} LIMIT %s OFFSET %s
            ), page_answers AS MATERIALIZED (
              SELECT a.* FROM answers a JOIN page s ON s.id=a.task_student_id
            )"""
        )
        page_answers = "page_answers"

    return conn.execute(
        SCOPE
        + ctes
        + """ SELECT (SELECT id FROM visible) AS visible_task_id,
        (SELECT published_by FROM visible) AS published_by,
        (SELECT published_by_name FROM visible) AS published_by_name,
        EXISTS(SELECT 1 FROM scoped) AS scope_exists,statement_timestamp() AS as_of,
        (SELECT count(*) FROM scoped) AS total,
        coalesce((SELECT jsonb_agg(jsonb_build_object(
          'paperItemId',i.id,'order',i.sort_order,'questionType',i.question_snapshot->>'question_type',
          'fullScore',i.score::text) ORDER BY i.sort_order,i.id) FROM items i),'[]'::jsonb) AS questions,
        coalesce((SELECT jsonb_agg(jsonb_build_object(
          'taskStudentId',s.id,'student',jsonb_build_object(
            'studentId',s.student_id,'name',s.student_name_snapshot,'number',s.student_number_snapshot,
            'classId',s.class_id,'className',s.class_name_snapshot,
            'schoolYear',s.school_year_snapshot,'gradeLevel',s.grade_level_snapshot),
          'answerStatus',s.status,'gradingStatus',CASE WHEN s.status<>'submitted' THEN 'not_submitted'
            WHEN c.id IS NOT NULL THEN 'graded' ELSE 'pending' END,
          'totalScore',c.total_score::text,
          'cells',(SELECT jsonb_agg(jsonb_build_object(
            'paperItemId',i.id,'answerId',a.id,'answerState',CASE
              WHEN s.status<>'submitted' THEN 'not_submitted' WHEN """
        + UNANSWERED
        + f""" THEN 'unanswered' ELSE 'answered' END,
            'gradingState',CASE WHEN s.status<>'submitted' THEN 'not_applicable'
              WHEN a.score IS NULL THEN 'pending' ELSE 'graded' END,
            'score',a.score::text) ORDER BY i.sort_order,i.id)
            FROM items i LEFT JOIN {page_answers} a ON a.paper_item_id=i.id AND a.task_student_id=s.id)
        ) ORDER BY {order}) FROM page s LEFT JOIN complete c ON c.id=s.id),
        '[]'::jsonb) AS students""",
        [
            *parameters(actor_id, task_id, filters, include_others=include_others),
            filters.pageSize,
            page_offset(filters),
        ],
    ).fetchone()


def respondents(conn, actor_id, task_id, paper_item_id, filters, *, include_others=False):
    return conn.execute(
        SCOPE
        + f""", selected_item AS (
          SELECT id,question_snapshot FROM items WHERE id=%s
        ), criteria AS (
          SELECT %s::text AS response_group,%s::text AS option_id
        ), matched AS (
          SELECT s.id,s.student_id,s.student_name_snapshot,s.student_number_snapshot,
            s.class_id,s.class_name_snapshot
          FROM scoped s
          JOIN public.answer_records a ON a.task_student_id=s.id
          JOIN selected_item i ON i.id=a.paper_item_id
          CROSS JOIN criteria c
          WHERE s.status='submitted' AND CASE WHEN c.response_group='option'
            THEN ({ANSWER_OPTIONS}) @> jsonb_build_array(c.option_id)
            ELSE {UNANSWERED}=(c.response_group='unanswered') END
        ), page AS (
          SELECT * FROM matched
          ORDER BY class_name_snapshot COLLATE "C",student_number_snapshot COLLATE "C",id
          LIMIT %s OFFSET %s
        )
        SELECT (SELECT id FROM visible) AS visible_task_id,
        (SELECT published_by FROM visible) AS published_by,
        (SELECT published_by_name FROM visible) AS published_by_name,
          EXISTS(SELECT 1 FROM scoped) AS scope_exists,
          EXISTS(SELECT 1 FROM selected_item) AS item_exists,
          (SELECT c.option_id IS NULL OR EXISTS(
            SELECT 1 FROM selected_item i
            CROSS JOIN LATERAL jsonb_array_elements({QUESTION_OPTIONS}) o
            WHERE o.value->>'id'=c.option_id
          ) FROM criteria c) AS option_exists,
          statement_timestamp() AS as_of,
          (SELECT count(*) FROM matched) AS total,
          coalesce((SELECT jsonb_agg(jsonb_build_object(
            'taskStudentId',id,'studentId',student_id,'name',student_name_snapshot,'number',student_number_snapshot,
            'classId',class_id,'className',class_name_snapshot)
            ORDER BY class_name_snapshot COLLATE "C",student_number_snapshot COLLATE "C",id
          ) FROM page),'[]'::jsonb) AS students""",
        [
            *parameters(actor_id, task_id, filters, include_others=include_others),
            paper_item_id,
            filters.group,
            filters.optionId,
            filters.pageSize,
            page_offset(filters),
        ],
    ).fetchone()
