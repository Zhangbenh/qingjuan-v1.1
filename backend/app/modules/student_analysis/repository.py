"""One business statement per response: authorization scope and results share a snapshot."""

from ...taught_scope import taught_grade_levels
from ..analytics.repository import UNANSWERED
from ..tasks.repository import page_offset

# Actor is already authenticated. Current visibility grants identity selection,
# whereas only actor-owned tasks grant access to historical performance.
CANDIDATES = """
WITH actor AS (SELECT %s::uuid AS id,%s::boolean AS is_admin,statement_timestamp() AS now),
visible_classes AS (
 SELECT c.* FROM public.classes c CROSS JOIN actor a
 WHERE c.status='active' AND (a.is_admin OR EXISTS(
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
 SELECT s.*,t.id AS published_task_id,t.paper_id,t.published_at,p.subject
 FROM public.task_students s JOIN public.tasks t ON t.id=s.task_id
 JOIN public.papers p ON p.id=t.paper_id CROSS JOIN actor a WHERE a.is_admin OR t.published_by=a.id
), latest_history AS (
 SELECT DISTINCT ON(student_id) * FROM history
 ORDER BY student_id,published_at DESC,published_task_id
), candidates AS (
 SELECT coalesce(c.student_id,h.student_id) AS student_id,
 coalesce(c.class_id,h.class_id) AS display_class_id,
 coalesce(c.grade_level,h.grade_level_snapshot) AS display_grade_level,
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

CLASS_CHOICES = """
, history_classes AS (
 SELECT DISTINCT ON(class_id) class_id,class_name_snapshot,school_year_snapshot,
 grade_level_snapshot FROM history ORDER BY class_id,published_at DESC,published_task_id
), class_metadata AS (
 SELECT coalesce(c.id,h.class_id) AS id,
 coalesce(c.name,h.class_name_snapshot) AS name,
 coalesce(c.school_year,h.school_year_snapshot) AS school_year,
 coalesce(c.grade_level,h.grade_level_snapshot) AS grade_level,
 c.id IS NOT NULL AS current,h.class_id IS NOT NULL AS historical
 FROM visible_classes c FULL JOIN history_classes h ON h.class_id=c.id
), classes AS (
 SELECT *,jsonb_build_object(
   'classId',id,'name',name,'schoolYear',school_year,'gradeLevel',grade_level,
   'current',current,'historical',historical
 ) AS class_view FROM class_metadata
)
"""

FILTER_OPTIONS = """
coalesce((SELECT jsonb_agg(class_view ORDER BY school_year DESC,grade_level,name COLLATE "C",id)
  FROM classes WHERE (%s::smallint[] IS NULL OR grade_level=ANY(%s))),'[]'::jsonb) AS classes,
ARRAY(SELECT DISTINCT subject COLLATE "C" FROM history ORDER BY subject COLLATE "C") AS subjects
"""


def grade_filter(conn, actor_id, filters):
    if filters.gradeLevel is not None:
        return [filters.gradeLevel]
    if filters.gradeScope == "teaching":
        grades = taught_grade_levels(conn, actor_id)
        return grades or None
    return None


def students(conn, actor_id, filters, *, is_admin=False):
    grades = grade_filter(conn, actor_id, filters)
    return conn.execute(
        CANDIDATES
        + CLASS_CHOICES
        + f""", filtered AS (
          SELECT c.* FROM candidates c WHERE
          (%s='' OR strpos(lower(c.display_name),lower(%s))>0 OR strpos(c.display_number,%s)>0)
          AND (%s::uuid IS NULL OR EXISTS(
            SELECT 1 FROM current_members m WHERE m.student_id=c.student_id AND m.class_id=%s)
            OR EXISTS(SELECT 1 FROM history h WHERE h.student_id=c.student_id AND h.class_id=%s))
          AND (%s::smallint[] IS NULL OR c.display_grade_level=ANY(%s))
        )
        SELECT (SELECT now FROM actor) AS as_of,(SELECT count(*) FROM filtered) AS total,
        coalesce((SELECT jsonb_agg(student ORDER BY display_number COLLATE "C",student_id)
          FROM (SELECT * FROM filtered ORDER BY display_number COLLATE "C",student_id
            LIMIT %s OFFSET %s) page),'[]'::jsonb) AS students,
        {FILTER_OPTIONS}
        """,
        (
            actor_id,
            is_admin,
            filters.keyword,
            filters.keyword,
            filters.keyword,
            filters.classId,
            filters.classId,
            filters.classId,
            grades,
            grades,
            filters.pageSize,
            page_offset(filters),
            grades,
            grades,
        ),
    ).fetchone()


def class_cards(conn, actor_id, filters, *, is_admin=False):
    keyword = filters.keyword or ""
    grades = grade_filter(conn, actor_id, filters)
    return conn.execute(
        CANDIDATES
        + CLASS_CHOICES
        + f""", scope AS (
          SELECT coalesce(%s::text,(
            SELECT subject FROM history ORDER BY published_at DESC,published_task_id LIMIT 1
          )) AS subject,date_trunc('day',now AT TIME ZONE 'Asia/Shanghai') AS today
          FROM actor
        ), recent AS (
          SELECT h.id AS task_student_id,h.student_id,h.published_task_id,h.paper_id,
            h.published_at,h.status
          FROM history h CROSS JOIN scope r
          WHERE h.subject=r.subject
            AND h.published_at >= ((r.today-interval '89 days') AT TIME ZONE 'Asia/Shanghai')
            AND h.published_at < ((r.today+interval '1 day') AT TIME ZONE 'Asia/Shanghai')
        ), activity AS (
          SELECT student_id,count(*) FILTER (WHERE status='submitted') AS submitted_count
          FROM recent GROUP BY student_id
        ), class_activity AS (
          SELECT c.display_class_id,sum(a.submitted_count) AS submitted_count
          FROM candidates c JOIN activity a USING (student_id) GROUP BY c.display_class_id
        ), filtered AS (
          SELECT c.* FROM candidates c WHERE
          (%s='' OR strpos(lower(c.display_name),lower(%s))>0 OR strpos(c.display_number,%s)>0)
          AND (%s::uuid IS NULL OR c.display_class_id=%s)
          AND (%s::smallint[] IS NULL OR c.display_grade_level=ANY(%s))
        ), matching_classes AS (
          SELECT c.*,coalesce(a.submitted_count,0) AS submitted_count
          FROM classes c LEFT JOIN class_activity a ON a.display_class_id=c.id
          WHERE EXISTS(SELECT 1 FROM filtered f WHERE f.display_class_id=c.id)
            AND (%s::smallint[] IS NULL OR c.grade_level=ANY(%s))
        ), class_page AS (
          SELECT * FROM matching_classes
          ORDER BY submitted_count DESC,school_year DESC,grade_level,name COLLATE "C",id
          LIMIT %s OFFSET %s
        ), page_students AS (
          SELECT f.* FROM filtered f JOIN class_page c ON c.id=f.display_class_id
        ), page_recent AS (
          SELECT r.* FROM recent r JOIN page_students s USING (student_id)
        ), paper_metrics AS (
          SELECT i.paper_id,count(*) AS question_count,sum(i.score) AS full_score
          FROM public.paper_items i
          JOIN (SELECT DISTINCT paper_id FROM page_recent WHERE status='submitted') p USING (paper_id)
          GROUP BY i.paper_id
        ), graded_answers AS (
          SELECT r.task_student_id,count(a.score) AS graded_count,sum(a.score) AS score_sum
          FROM page_recent r JOIN public.answer_records a ON a.task_student_id=r.task_student_id
          JOIN public.paper_items i ON i.id=a.paper_item_id AND i.paper_id=r.paper_id
          WHERE r.status='submitted' GROUP BY r.task_student_id
        ), ranked_grades AS (
          SELECT r.student_id,a.score_sum/p.full_score*100 AS score_rate,
            row_number() OVER(PARTITION BY r.student_id
              ORDER BY r.published_at DESC,r.published_task_id) AS rank
          FROM page_recent r JOIN paper_metrics p USING (paper_id)
          JOIN graded_answers a USING (task_student_id)
          WHERE a.graded_count=p.question_count
        ), scores AS (
          SELECT student_id,round(avg(score_rate),2) AS score_rate,count(*) AS graded_count
          FROM ranked_grades WHERE rank <= 3 GROUP BY student_id
        ), cards AS (
          SELECT s.display_class_id,jsonb_agg(jsonb_build_object(
            'student',s.student,'recent',jsonb_build_object(
              'scoreRate',g.score_rate,'gradedCount',coalesce(g.graded_count,0),
              'status',CASE WHEN g.graded_count IS NOT NULL THEN 'graded'
                WHEN a.submitted_count > 0 THEN 'pending'
                WHEN a.student_id IS NOT NULL THEN 'unsubmitted' ELSE 'no_task' END
            )) ORDER BY coalesce(a.submitted_count,0) DESC,
              s.display_number COLLATE "C",s.student_id) AS students
          FROM page_students s LEFT JOIN scores g USING (student_id)
          LEFT JOIN activity a USING (student_id) GROUP BY s.display_class_id
        )
        SELECT (SELECT now FROM actor) AS as_of,(SELECT subject FROM scope) AS subject,
          (SELECT count(*) FROM matching_classes) AS total,
          coalesce((SELECT jsonb_agg(jsonb_build_object('class',c.class_view,'students',s.students)
            ORDER BY c.submitted_count DESC,c.school_year DESC,c.grade_level,c.name COLLATE "C",c.id)
            FROM class_page c JOIN cards s ON s.display_class_id=c.id),'[]'::jsonb) AS groups,
          {FILTER_OPTIONS}
        """,
        (
            actor_id,
            is_admin,
            filters.subject,
            keyword,
            keyword,
            keyword,
            filters.classId,
            filters.classId,
            grades,
            grades,
            grades,
            grades,
            filters.pageSize,
            page_offset(filters),
            grades,
            grades,
        ),
    ).fetchone()


ANALYSIS_SCOPE = """, target AS (SELECT * FROM candidates WHERE student_id=%s), scoped AS (
          SELECT t.id AS task_id,t.title,t.paper_id,t.published_at,p.title AS paper_title,p.subject,
          s.id AS task_student_id,s.student_id,s.student_name_snapshot,s.student_number_snapshot,
          s.class_id,s.class_name_snapshot,s.school_year_snapshot,s.grade_level_snapshot,
          s.status,s.submitted_at
          FROM public.tasks t JOIN public.task_students s ON s.task_id=t.id
          JOIN public.papers p ON p.id=t.paper_id CROSS JOIN actor a
          WHERE (a.is_admin OR t.published_by=a.id) AND s.student_id=(SELECT student_id FROM target)
            AND p.subject=%s
            AND t.published_at>=coalesce(%s::timestamptz,'-infinity')
            AND t.published_at<coalesce(%s::timestamptz,'infinity')
        ), answers AS (
          SELECT a.id,a.task_student_id,a.paper_item_id,a.score,s.task_id,s.published_at,s.submitted_at,
          i.sort_order,i.score AS full_score,i.question_snapshot->'knowledge_snapshot' AS knowledge
          FROM scoped s JOIN public.answer_records a ON a.task_student_id=s.task_student_id
          JOIN public.paper_items i ON i.id=a.paper_item_id AND i.paper_id=s.paper_id
          WHERE s.status='submitted'
        )
"""

RECENT_LOSS_ANSWERS = """, recent_scored_submissions AS (
          SELECT task_student_id FROM answers WHERE %s AND score IS NOT NULL
          GROUP BY task_student_id,submitted_at,task_id
          ORDER BY submitted_at DESC,task_id LIMIT 3
        ), recent_loss_answers AS (
          SELECT a.* FROM recent_scored_submissions s JOIN answers a USING (task_student_id)
          WHERE a.score<a.full_score
        )
"""


def analysis_args(actor_id, student_id, filters, *, is_admin=False):
    return (actor_id, is_admin, student_id, filters.subject, filters.from_, filters.to)


def performance(conn, actor_id, student_id, filters, *, is_admin=False):
    return conn.execute(
        CANDIDATES
        + ANALYSIS_SCOPE
        + RECENT_LOSS_ANSWERS
        + """, paper_metrics AS (
          SELECT i.paper_id,count(*)::int AS question_count,sum(i.score) AS full_score
          FROM public.paper_items i JOIN (SELECT DISTINCT paper_id FROM scoped) p ON p.paper_id=i.paper_id
          GROUP BY i.paper_id
        ), frozen_metadata AS (
          SELECT DISTINCT ON(i.id) i.id AS paper_item_id,i.sort_order,
          i.question_snapshot->'knowledge_snapshot' AS knowledge,s.published_at,s.task_id
          FROM scoped s JOIN public.paper_items i ON i.paper_id=s.paper_id
          ORDER BY i.id,s.published_at DESC,s.task_id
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
        ), recent_grades AS (
          SELECT task_id,title,published_at,total_score,full_score
          FROM prepared WHERE %s AND grading_status='graded'
          ORDER BY published_at DESC,task_id LIMIT 6
        ), recent_losses AS (
          SELECT a.knowledge,count(*)::int AS loss_count,sum(a.full_score-a.score) AS lost_score
          FROM recent_loss_answers a
          GROUP BY a.knowledge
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
          (SELECT round(avg(total_score/full_score*100),2)
            FROM (SELECT total_score,full_score FROM recent_grades
              ORDER BY published_at DESC,task_id LIMIT 3) latest) AS recent_average_rate,
          coalesce((SELECT jsonb_agg(jsonb_build_object(
            'taskId',task_id,'title',title,'publishedAt',published_at,
            'totalScore',total_score::text,'fullScore',full_score::text) ORDER BY published_at DESC,task_id)
            FROM recent_grades),'[]'::jsonb) AS recent_grades,
          coalesce((SELECT jsonb_agg(jsonb_build_object(
            'knowledge',knowledge,'lossCount',loss_count,'lostScore',lost_score::text))
            FROM recent_losses),'[]'::jsonb) AS recent_losses,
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
            *analysis_args(actor_id, student_id, filters, is_admin=is_admin),
            filters.includeRecentLossPoints,
            filters.includeRecent,
            filters.pageSize,
            page_offset(filters),
        ),
    ).fetchone()


def knowledge_answers(conn, actor_id, student_id, point_id, filters, *, is_admin=False):
    recent = filters.mode == "recent-losses"
    scope = CANDIDATES + ANALYSIS_SCOPE
    params = analysis_args(actor_id, student_id, filters, is_admin=is_admin)
    if recent:
        scope += RECENT_LOSS_ANSWERS
        params += (True,)
    source = "recent_loss_answers" if recent else "answers"

    # Use the point ID as a prefilter. The service validates the complete frozen
    # hierarchy once per paper item before counting or paging the results.
    return conn.execute(
        scope
        + f""", point_candidates AS (
          SELECT q.*,s.title,NOT {UNANSWERED} AS has_answer
          FROM {source} q JOIN scoped s USING (task_student_id)
          JOIN public.answer_records a ON a.id=q.id
          WHERE EXISTS (
            SELECT 1 FROM jsonb_array_elements_text(
              CASE WHEN jsonb_typeof(q.knowledge->'knowledgePointIds')='array'
              THEN q.knowledge->'knowledgePointIds' ELSE '[]'::jsonb END
            ) point(id) WHERE lower(translate(replace(replace(point.id,'urn:',''),'uuid:',''),
              '{{}}-',''))=%s
          )
        ), matching AS (
          SELECT * FROM point_candidates WHERE %s OR has_answer
        )
        SELECT EXISTS(SELECT 1 FROM target) AS visible_student,
          coalesce((SELECT jsonb_object_agg(paper_item_id,knowledge)
            FROM (SELECT DISTINCT ON(paper_item_id) paper_item_id,knowledge
              FROM matching ORDER BY paper_item_id) snapshots),'{{}}'::jsonb) AS snapshots,
          coalesce((SELECT jsonb_agg(jsonb_build_object(
            'answerId',id,'taskId',task_id,'taskStudentId',task_student_id,
            'paperItemId',paper_item_id,'taskTitle',title,'submittedAt',submitted_at,
            'order',sort_order,'score',score::text,'fullScore',full_score::text,'hasAnswer',has_answer)
            ORDER BY submitted_at DESC,task_id,sort_order,id) FROM matching),'[]'::jsonb) AS items
        """,
        (*params, point_id.hex, recent),
    ).fetchone()
