"""One consistent read for each class or grade response. Nothing is written."""

CLASS_ACCESS = """
SELECT c.id,c.name,c.school_year,c.grade_level,c.class_number,c.status,
  EXISTS(SELECT 1 FROM public.class_members m WHERE m.class_id=c.id AND m.user_id=%s
    AND m.joined_at<=statement_timestamp() AND m.left_at IS NULL) AS is_teaching,
  (SELECT count(*) FROM public.class_members m JOIN public.users u ON u.id=m.user_id
    WHERE m.class_id=c.id AND m.joined_at<=statement_timestamp() AND m.left_at IS NULL
      AND u.role='student') AS student_count
FROM public.classes c WHERE c.id=%s
"""

CLASS_ANALYSIS = """
WITH actor AS (SELECT %s::uuid AS id,%s::boolean AS is_admin,statement_timestamp() AS now),
classroom AS (
  SELECT c.id,c.name,c.school_year,c.grade_level,c.class_number,c.status,
    EXISTS(SELECT 1 FROM public.class_members m WHERE m.class_id=c.id AND m.user_id=a.id
      AND m.joined_at<=a.now AND m.left_at IS NULL) AS is_teaching
  FROM public.classes c CROSS JOIN actor a WHERE c.id=%s
), allowed AS (
  SELECT c.* FROM classroom c CROSS JOIN actor a WHERE a.is_admin OR c.is_teaching
), scoped AS (
  SELECT t.id AS task_id,t.title,t.paper_id,t.published_at,p.title AS paper_title,
    s.id AS task_student_id,s.student_id,s.student_name_snapshot,s.student_number_snapshot,
    s.status,s.submitted_at
  FROM public.tasks t JOIN public.task_students s ON s.task_id=t.id
  JOIN public.papers p ON p.id=t.paper_id
  WHERE EXISTS(SELECT 1 FROM allowed) AND s.class_id=(SELECT id FROM allowed)
    AND p.subject=%s AND t.published_at>=%s::timestamptz AND t.published_at<%s::timestamptz
), paper_metrics AS (
  SELECT i.paper_id,count(*)::int AS question_count,sum(i.score) AS full_score
  FROM public.paper_items i
  JOIN (SELECT DISTINCT paper_id FROM scoped) p ON p.paper_id=i.paper_id
  GROUP BY i.paper_id
), answers AS (
  SELECT a.id,a.task_student_id,s.student_id,s.task_id,s.published_at,s.title,
    a.score,i.score AS full_score,i.id AS paper_item_id,i.sort_order,
    coalesce(i.question_snapshot->>'stem','') AS stem,
    i.question_snapshot->'knowledge_snapshot' AS knowledge
  FROM scoped s JOIN public.answer_records a ON a.task_student_id=s.task_student_id
  JOIN public.paper_items i ON i.id=a.paper_item_id AND i.paper_id=s.paper_id
  WHERE s.status='submitted'
), counts AS (
  SELECT task_student_id,count(*)::int AS answer_count,count(score)::int AS graded_count,
    sum(score) AS score_sum FROM answers GROUP BY task_student_id
), prepared AS (
  SELECT s.*,pm.question_count,pm.full_score,
    CASE WHEN s.status<>'submitted' THEN 'not_submitted'
      WHEN c.answer_count=pm.question_count AND c.graded_count=pm.question_count THEN 'graded'
      ELSE 'pending' END AS grading_status,
    CASE WHEN s.status='submitted' AND c.answer_count=pm.question_count
      AND c.graded_count=pm.question_count THEN c.score_sum ELSE NULL END AS total_score
  FROM scoped s JOIN paper_metrics pm ON pm.paper_id=s.paper_id
  LEFT JOIN counts c ON c.task_student_id=s.task_student_id
), roster AS (
  SELECT u.id AS student_id,u.name,u.identity_number AS number,true AS current
  FROM public.class_members m JOIN public.users u ON u.id=m.user_id CROSS JOIN actor a
  WHERE EXISTS(SELECT 1 FROM allowed) AND m.class_id=(SELECT id FROM allowed)
    AND u.role='student' AND m.joined_at<=a.now AND m.left_at IS NULL
), knowledge_items AS (
  -- Group by item id alone; stem and knowledge come from that item's row afterwards.
  SELECT k.paper_item_id,i.sort_order,coalesce(i.question_snapshot->>'stem','') AS stem,
    i.question_snapshot->'knowledge_snapshot' AS knowledge,k.answer_count,k.miss_count,
    k.score_sum,k.full_score_sum,k.task_ids,k.student_ids
  FROM (
    SELECT paper_item_id,count(*)::int AS answer_count,
      (count(*) FILTER (WHERE score<full_score))::int AS miss_count,
      sum(score) AS score_sum,sum(full_score) AS full_score_sum,
      jsonb_agg(DISTINCT task_id::text) AS task_ids,
      jsonb_agg(DISTINCT student_id::text) AS student_ids
    FROM answers WHERE score IS NOT NULL GROUP BY paper_item_id
  ) k JOIN public.paper_items i ON i.id=k.paper_item_id
), point_rows AS (
  SELECT a.student_id,a.paper_item_id,a.sort_order,a.stem,a.score,a.full_score,a.knowledge
  FROM answers a WHERE %s::text IS NOT NULL AND a.score IS NOT NULL AND EXISTS (
    SELECT 1 FROM jsonb_array_elements_text(
      CASE WHEN jsonb_typeof(a.knowledge->'knowledgePointIds')='array'
      THEN a.knowledge->'knowledgePointIds' ELSE '[]'::jsonb END
    ) point(id) WHERE lower(translate(replace(replace(point.id,'urn:',''),'uuid:',''),'{}-',''))=%s
  )
)
SELECT (SELECT now FROM actor) AS as_of,
  EXISTS(SELECT 1 FROM classroom) AS class_exists,
  EXISTS(SELECT 1 FROM allowed) AS visible,
  (SELECT count(*) FROM public.class_members m JOIN public.users u ON u.id=m.user_id
    CROSS JOIN actor a WHERE EXISTS(SELECT 1 FROM allowed)
      AND m.class_id=(SELECT id FROM allowed) AND u.role='student'
      AND m.joined_at<=a.now AND m.left_at IS NULL) AS student_count,
  coalesce((SELECT jsonb_agg(jsonb_build_object(
    'taskId',task_id,'title',title,'paperId',paper_id,'paperTitle',paper_title,
    'publishedAt',published_at,'taskStudentId',task_student_id,'studentId',student_id,
    'name',student_name_snapshot,'number',student_number_snapshot,'status',status,
    'gradingStatus',grading_status,'fullScore',full_score::text,'totalScore',total_score::text
  ) ORDER BY published_at,task_id,student_id) FROM prepared),'[]'::jsonb) AS submissions,
  coalesce((SELECT jsonb_agg(jsonb_build_object(
    'studentId',student_id,'name',name,'number',number,'current',current
  ) ORDER BY number COLLATE "C",student_id) FROM roster),'[]'::jsonb) AS roster,
  coalesce((SELECT jsonb_agg(jsonb_build_object(
    'paperItemId',paper_item_id,'order',sort_order,'stem',stem,'knowledge',knowledge,
    'answerCount',answer_count,'missCount',miss_count,'scoreSum',score_sum::text,
    'fullScoreSum',full_score_sum::text,'taskIds',task_ids,'studentIds',student_ids
  ) ORDER BY sort_order,paper_item_id) FROM knowledge_items),'[]'::jsonb) AS knowledge_items,
  coalesce((SELECT jsonb_agg(jsonb_build_object(
    'studentId',student_id,'paperItemId',paper_item_id,'order',sort_order,'stem',stem,
    'score',score::text,'fullScore',full_score::text,'knowledge',knowledge
  )) FROM point_rows),'[]'::jsonb) AS point_rows
"""


def class_access(conn, actor_id, class_id):
    return conn.execute(CLASS_ACCESS, (actor_id, class_id)).fetchone()


GRADE_OPTIONS = """
SELECT school_year, grade_level FROM public.classes
WHERE status='active'
GROUP BY school_year, grade_level
ORDER BY school_year, grade_level
"""

GRADE_ANALYSIS = """
WITH actor AS (SELECT %s::uuid AS id, statement_timestamp() AS now),
classrooms AS (
  SELECT c.id, c.name, c.class_number,
    EXISTS(SELECT 1 FROM public.class_members m WHERE m.class_id=c.id AND m.user_id=a.id
      AND m.joined_at<=a.now AND m.left_at IS NULL) AS is_teaching,
    (SELECT count(*)::int FROM public.class_members m JOIN public.users u ON u.id=m.user_id
      WHERE m.class_id=c.id AND u.role='student' AND m.joined_at<=a.now AND m.left_at IS NULL) AS student_count
  FROM public.classes c CROSS JOIN actor a
  WHERE c.status='active' AND c.school_year=%s AND c.grade_level=%s
), scoped AS (
  SELECT c.id AS class_id, t.id AS task_id, t.title, t.paper_id, t.published_at, p.title AS paper_title,
    s.id AS task_student_id, s.student_id, s.status
  FROM classrooms c
  JOIN public.task_students s ON s.class_id=c.id
  JOIN public.tasks t ON t.id=s.task_id
  JOIN public.papers p ON p.id=t.paper_id
  WHERE p.subject=%s AND t.published_at>=%s::timestamptz AND t.published_at<%s::timestamptz
), paper_metrics AS (
  SELECT i.paper_id, count(*)::int AS question_count, sum(i.score) AS full_score
  FROM public.paper_items i
  JOIN (SELECT DISTINCT paper_id FROM scoped) p ON p.paper_id=i.paper_id
  GROUP BY i.paper_id
), answers AS (
  SELECT a.task_student_id, s.class_id, s.student_id, s.task_id, s.paper_id, a.score, i.score AS full_score,
    i.id AS paper_item_id, i.question_snapshot->'knowledge_snapshot' AS knowledge
  FROM scoped s
  JOIN public.answer_records a ON a.task_student_id=s.task_student_id
  JOIN public.paper_items i ON i.id=a.paper_item_id AND i.paper_id=s.paper_id
  WHERE s.status='submitted'
), counts AS (
  SELECT task_student_id, count(*)::int AS answer_count, count(score)::int AS graded_count,
    sum(score) AS score_sum FROM answers GROUP BY task_student_id
), prepared AS (
  SELECT s.*, pm.question_count, pm.full_score,
    CASE WHEN s.status<>'submitted' THEN 'not_submitted'
      WHEN c.answer_count=pm.question_count AND c.graded_count=pm.question_count THEN 'graded'
      ELSE 'pending' END AS grading_status,
    CASE WHEN s.status='submitted' AND c.answer_count=pm.question_count
      AND c.graded_count=pm.question_count THEN c.score_sum ELSE NULL END AS total_score
  FROM scoped s JOIN paper_metrics pm ON pm.paper_id=s.paper_id
  LEFT JOIN counts c ON c.task_student_id=s.task_student_id
), knowledge_items AS (
  SELECT class_id, paper_id, paper_item_id, knowledge, count(*)::int AS answer_count,
    sum(score) AS score_sum, sum(full_score) AS full_score_sum,
    jsonb_agg(DISTINCT task_id::text) AS task_ids,
    jsonb_agg(DISTINCT student_id::text) AS student_ids
  FROM answers WHERE score IS NOT NULL
  GROUP BY class_id, paper_id, paper_item_id, knowledge
)
SELECT (SELECT now FROM actor) AS as_of,
  coalesce((SELECT jsonb_agg(jsonb_build_object(
    'classId', id, 'className', name, 'classNumber', class_number,
    'isTeaching', is_teaching, 'activeStudentCount', student_count
  ) ORDER BY class_number, id) FROM classrooms), '[]'::jsonb) AS classrooms,
  coalesce((SELECT jsonb_agg(jsonb_build_object(
    'classId', class_id, 'taskId', task_id, 'title', title, 'paperId', paper_id,
    'paperTitle', paper_title, 'publishedAt', published_at, 'studentId', student_id,
    'status', status, 'gradingStatus', grading_status,
    'fullScore', full_score::text, 'totalScore', total_score::text
  )) FROM prepared), '[]'::jsonb) AS submissions,
  coalesce((SELECT jsonb_agg(jsonb_build_object(
    'classId', class_id, 'paperId', paper_id, 'paperItemId', paper_item_id, 'knowledge', knowledge,
    'answerCount', answer_count, 'scoreSum', score_sum::text, 'fullScoreSum', full_score_sum::text,
    'taskIds', task_ids, 'studentIds', student_ids
  )) FROM knowledge_items), '[]'::jsonb) AS knowledge_items
"""


def grade_options(conn):
    rows = conn.execute(GRADE_OPTIONS).fetchall()
    years, grades = [], {}
    for row in rows:
        year = row["school_year"]
        grades.setdefault(year, []).append(row["grade_level"])
        if year not in years:
            years.append(year)
    return {"schoolYears": years, "gradesByYear": grades}


def grade_analysis(conn, actor_id, grade_level, filters):
    return conn.execute(
        GRADE_ANALYSIS,
        (actor_id, filters.schoolYear, grade_level, filters.subject, filters.from_, filters.to),
    ).fetchone()


def class_analysis(conn, actor_id, class_id, filters, *, is_admin=False):
    point = None if filters.pointId is None else filters.pointId.hex
    return conn.execute(
        CLASS_ANALYSIS,
        (
            actor_id,
            is_admin,
            class_id,
            filters.subject,
            filters.from_,
            filters.to,
            point,
            point,
        ),
    ).fetchone()
