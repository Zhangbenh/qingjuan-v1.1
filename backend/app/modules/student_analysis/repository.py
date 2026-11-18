"""One business statement per response: authorization scope and results share a snapshot."""

from ..tasks.repository import page_offset

# Actor is already authenticated. Current visibility grants identity selection,
# whereas only actor-owned tasks grant access to historical performance.
CANDIDATES = """
WITH actor AS (SELECT %s::uuid AS id,statement_timestamp() AS now),
visible_classes AS (
 SELECT c.* FROM public.classes c CROSS JOIN actor a
 WHERE c.status='active' AND (c.managed_by=a.id OR EXISTS(
   SELECT 1 FROM public.class_members m WHERE m.class_id=c.id AND m.user_id=a.id
   AND m.subject IS NOT NULL AND m.joined_at<=a.now AND m.left_at IS NULL))
), current_members AS (
 SELECT u.id AS student_id,u.name,u.identity_number,m.joined_at,
 c.id AS class_id,c.name AS class_name,c.school_year,c.grade_level
 FROM visible_classes c JOIN public.class_members m ON m.class_id=c.id
 JOIN public.users u ON u.id=m.user_id CROSS JOIN actor a
 WHERE u.role='student' AND m.subject IS NULL AND m.joined_at<=a.now AND m.left_at IS NULL
), current_students AS (
 SELECT DISTINCT ON(student_id) * FROM current_members
 ORDER BY student_id,joined_at DESC,class_id
), history AS (
 SELECT s.*,t.id AS published_task_id,t.published_at,p.subject
 FROM public.task_students s JOIN public.tasks t ON t.id=s.task_id
 JOIN public.papers p ON p.id=t.paper_id CROSS JOIN actor a WHERE t.published_by=a.id
), latest_history AS (
 SELECT DISTINCT ON(student_id) * FROM history
 ORDER BY student_id,published_at DESC,published_task_id
), candidates AS (
 SELECT coalesce(c.student_id,h.student_id) AS student_id,
 coalesce(c.name,h.student_name_snapshot) AS display_name,
 coalesce(c.identity_number,h.student_number_snapshot) AS display_number,
 jsonb_build_object(
   'studentId',coalesce(c.student_id,h.student_id),
   'name',coalesce(c.name,h.student_name_snapshot),
   'number',coalesce(c.identity_number,h.student_number_snapshot),
   'identitySource',CASE WHEN c.student_id IS NOT NULL THEN 'current' ELSE 'history' END,
   'currentClass',CASE WHEN c.student_id IS NULL THEN NULL ELSE jsonb_build_object(
     'classId',c.class_id,'name',c.class_name,'schoolYear',c.school_year,'gradeLevel',c.grade_level) END,
   'historicalClass',CASE WHEN h.student_id IS NULL THEN NULL ELSE jsonb_build_object(
     'classId',h.class_id,'name',h.class_name_snapshot,'schoolYear',h.school_year_snapshot,
     'gradeLevel',h.grade_level_snapshot) END,
   'lastTaskAt',h.published_at,'lastSubject',h.subject
 ) AS student
 FROM current_students c FULL JOIN latest_history h ON h.student_id=c.student_id
)
"""


def students(conn, actor_id, filters):
    return conn.execute(
        CANDIDATES
        + """, filtered AS (
          SELECT c.* FROM candidates c WHERE
          (%s='' OR strpos(lower(c.display_name),lower(%s))>0 OR strpos(c.display_number,%s)>0)
          AND (%s::uuid IS NULL OR EXISTS(
            SELECT 1 FROM current_members m WHERE m.student_id=c.student_id AND m.class_id=%s)
            OR EXISTS(SELECT 1 FROM history h WHERE h.student_id=c.student_id AND h.class_id=%s))
        ), history_classes AS (
          SELECT DISTINCT ON(class_id) class_id,class_name_snapshot,school_year_snapshot,
          grade_level_snapshot FROM history ORDER BY class_id,published_at DESC,published_task_id
        ), classes AS (
          SELECT coalesce(c.id,h.class_id) AS id,
          coalesce(c.name,h.class_name_snapshot) AS name,
          coalesce(c.school_year,h.school_year_snapshot) AS school_year,
          coalesce(c.grade_level,h.grade_level_snapshot) AS grade_level,
          c.id IS NOT NULL AS current,h.class_id IS NOT NULL AS historical
          FROM visible_classes c FULL JOIN history_classes h ON h.class_id=c.id
        )
        SELECT (SELECT now FROM actor) AS as_of,(SELECT count(*) FROM filtered) AS total,
        coalesce((SELECT jsonb_agg(student ORDER BY display_number COLLATE "C",student_id)
          FROM (SELECT * FROM filtered ORDER BY display_number COLLATE "C",student_id
            LIMIT %s OFFSET %s) page),'[]'::jsonb) AS students,
        coalesce((SELECT jsonb_agg(jsonb_build_object(
          'classId',id,'name',name,'schoolYear',school_year,'gradeLevel',grade_level,
          'current',current,'historical',historical)
          ORDER BY school_year DESC,grade_level,name COLLATE "C",id) FROM classes),'[]'::jsonb) AS classes,
        ARRAY(SELECT DISTINCT subject COLLATE "C" FROM history ORDER BY subject COLLATE "C") AS subjects
        """,
        (
            actor_id,
            filters.keyword,
            filters.keyword,
            filters.keyword,
            filters.classId,
            filters.classId,
            filters.classId,
            filters.pageSize,
            page_offset(filters),
        ),
    ).fetchone()


def performance(conn, actor_id, student_id, filters):
    return conn.execute(
        CANDIDATES
        + """, target AS (SELECT * FROM candidates WHERE student_id=%s), scoped AS (
          SELECT t.id AS task_id,t.title,t.paper_id,t.published_at,p.title AS paper_title,p.subject,
          s.id AS task_student_id,s.student_id,s.student_name_snapshot,s.student_number_snapshot,
          s.class_id,s.class_name_snapshot,s.school_year_snapshot,s.grade_level_snapshot,
          s.status,s.submitted_at
          FROM public.tasks t JOIN public.task_students s ON s.task_id=t.id
          JOIN public.papers p ON p.id=t.paper_id CROSS JOIN actor a
          WHERE t.published_by=a.id AND s.student_id=(SELECT student_id FROM target)
            AND p.subject=%s AND t.published_at>=%s AND t.published_at<%s
        ), paper_metrics AS (
          SELECT i.paper_id,count(*)::int AS question_count,sum(i.score) AS full_score
          FROM public.paper_items i JOIN (SELECT DISTINCT paper_id FROM scoped) p ON p.paper_id=i.paper_id
          GROUP BY i.paper_id
        ), frozen_metadata AS (
          SELECT DISTINCT ON(i.id) i.id AS paper_item_id,i.sort_order,
          i.question_snapshot->'knowledge_snapshot' AS knowledge,s.published_at,s.task_id
          FROM scoped s JOIN public.paper_items i ON i.paper_id=s.paper_id
          ORDER BY i.id,s.published_at DESC,s.task_id
        ), answers AS (
          SELECT a.id,a.task_student_id,a.paper_item_id,a.score,s.task_id,s.published_at,
          i.sort_order,i.score AS full_score,i.question_snapshot->'knowledge_snapshot' AS knowledge
          FROM scoped s JOIN public.answer_records a ON a.task_student_id=s.task_student_id
          JOIN public.paper_items i ON i.id=a.paper_item_id AND i.paper_id=s.paper_id
          WHERE s.status='submitted'
        ), counts AS (
          SELECT task_student_id,count(*)::int AS answer_count,count(score)::int AS graded_count,
          sum(score) AS score_sum FROM answers GROUP BY task_student_id
        ), prepared AS (
          SELECT s.*,pm.question_count,pm.full_score,coalesce(c.graded_count,0) AS graded_count,
          CASE WHEN s.status<>'submitted' THEN 'not_submitted'
            WHEN c.answer_count=pm.question_count AND c.graded_count=pm.question_count
              THEN 'graded' ELSE 'pending' END AS grading_status,
          CASE WHEN s.status='submitted' AND c.answer_count=pm.question_count
            AND c.graded_count=pm.question_count THEN c.score_sum ELSE NULL END AS total_score
          FROM scoped s JOIN paper_metrics pm ON pm.paper_id=s.paper_id
          LEFT JOIN counts c ON c.task_student_id=s.task_student_id
        ), knowledge_items AS (
          SELECT paper_item_id,sort_order,knowledge,count(*)::int AS answer_count,
          sum(score) AS score_sum,sum(full_score) AS full_score_sum,
          array_agg(task_id ORDER BY published_at DESC,task_id) AS task_ids,
          (array_agg(published_at ORDER BY published_at DESC,task_id))[1] AS latest_published_at,
          (array_agg(task_id ORDER BY published_at DESC,task_id))[1] AS latest_task_id
          FROM answers WHERE score IS NOT NULL GROUP BY paper_item_id,sort_order,knowledge
        )
        SELECT (SELECT student FROM target) AS student,(SELECT now FROM actor) AS as_of,
          (SELECT count(*) FROM prepared) AS assigned,
          (SELECT count(*) FROM prepared WHERE status='submitted') AS submitted,
          (SELECT count(*) FROM prepared WHERE grading_status='graded') AS graded,
          (SELECT avg(total_score/full_score*100) FROM prepared WHERE grading_status='graded') AS average_rate,
          (SELECT count(*) FROM answers WHERE score IS NOT NULL) AS graded_answers,
          coalesce((SELECT jsonb_agg(knowledge ORDER BY published_at DESC,task_id,sort_order,paper_item_id)
            FROM frozen_metadata),'[]'::jsonb) AS frozen_metadata,
          coalesce((SELECT jsonb_agg(jsonb_build_object(
            'taskId',task_id,'taskStudentId',task_student_id,'title',title,
            'paperId',paper_id,'paperTitle',paper_title,'subject',subject,'publishedAt',published_at,
            'student',jsonb_build_object('studentId',student_id,'name',student_name_snapshot,
              'number',student_number_snapshot,'classId',class_id,'className',class_name_snapshot,
              'schoolYear',school_year_snapshot,'gradeLevel',grade_level_snapshot),
            'answerStatus',status,'gradingStatus',grading_status,'submittedAt',submitted_at,
            'questionCount',question_count,'gradedCount',graded_count,
            'fullScore',full_score::text,'totalScore',total_score::text)
            ORDER BY published_at DESC,task_id)
            FROM (SELECT * FROM prepared ORDER BY published_at DESC,task_id LIMIT %s OFFSET %s) page),
            '[]'::jsonb) AS tasks,
          coalesce((SELECT jsonb_agg(jsonb_build_object(
            'paperItemId',paper_item_id,'order',sort_order,'knowledge',knowledge,
            'answerCount',answer_count,'scoreSum',score_sum::text,'fullScoreSum',full_score_sum::text,
            'taskIds',task_ids) ORDER BY latest_published_at DESC,latest_task_id,sort_order,paper_item_id)
            FROM knowledge_items),'[]'::jsonb) AS knowledge_items
        """,
        (
            actor_id,
            student_id,
            filters.subject,
            filters.from_,
            filters.to,
            filters.pageSize,
            page_offset(filters),
        ),
    ).fetchone()
