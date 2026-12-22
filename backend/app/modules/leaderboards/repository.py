"""One consistent read for each leaderboard response. Nothing is written."""

VISIBLE_CLASSES = """
SELECT c.id, c.name, c.school_year, c.grade_level, c.class_number, c.status,
  EXISTS(
    SELECT 1 FROM public.class_members m
    WHERE m.class_id=c.id AND m.user_id=%s
      AND m.joined_at<=statement_timestamp() AND m.left_at IS NULL
  ) AS is_teaching
FROM public.classes c
WHERE %s OR EXISTS(
  SELECT 1 FROM public.class_members m
  WHERE m.class_id=c.id AND m.user_id=%s
    AND m.joined_at<=statement_timestamp() AND m.left_at IS NULL
)
ORDER BY c.school_year DESC, c.grade_level, c.class_number, c.id
"""

GRADE_OPTIONS = """
SELECT DISTINCT grade_level
FROM public.classes
WHERE status='active'
ORDER BY grade_level
"""

CLASS_ACCESS = """
SELECT c.id, c.name, c.school_year, c.grade_level, c.class_number, c.status,
  EXISTS(
    SELECT 1 FROM public.class_members m
    WHERE m.class_id=c.id AND m.user_id=%s
      AND m.joined_at<=statement_timestamp() AND m.left_at IS NULL
  ) AS is_teaching
FROM public.classes c WHERE c.id=%s
"""

LEADERBOARD_PACKET = """
WITH actor AS (SELECT statement_timestamp() AS now),
scope_classes AS (
  SELECT c.id, c.name, c.school_year, c.grade_level, c.class_number
  FROM public.classes c
  WHERE c.id = ANY(%s::uuid[])
), roster AS (
  SELECT u.id AS student_id, u.name, u.identity_number AS student_no,
    c.id AS class_id, c.name AS class_name
  FROM public.class_members m
  JOIN public.users u ON u.id=m.user_id
  JOIN scope_classes c ON c.id=m.class_id
  CROSS JOIN actor a
  WHERE u.role='student' AND u.status='active'
    AND m.joined_at<=a.now AND m.left_at IS NULL
), scoped AS (
  SELECT t.id AS task_id, t.title, t.paper_id, t.published_at, p.subject,
    s.id AS task_student_id, s.student_id, s.class_id, s.status
  FROM public.tasks t
  JOIN public.task_students s ON s.task_id=t.id
  JOIN public.papers p ON p.id=t.paper_id
  JOIN roster r ON r.student_id=s.student_id AND r.class_id=s.class_id
  WHERE t.recipient_mode='class'
    AND (%s::text IS NULL OR p.subject=%s)
    AND (%s::timestamptz IS NULL OR t.published_at>=%s::timestamptz)
    AND (%s::timestamptz IS NULL OR t.published_at<%s::timestamptz)
), paper_metrics AS (
  SELECT i.paper_id, count(*)::int AS question_count, sum(i.score) AS full_score
  FROM public.paper_items i
  JOIN (SELECT DISTINCT paper_id FROM scoped) p ON p.paper_id=i.paper_id
  GROUP BY i.paper_id
), answers AS (
  SELECT a.task_student_id, count(*)::int AS answer_count, count(a.score)::int AS graded_count,
    sum(a.score) AS score_sum
  FROM scoped s
  JOIN public.answer_records a ON a.task_student_id=s.task_student_id
  JOIN public.paper_items i ON i.id=a.paper_item_id AND i.paper_id=s.paper_id
  WHERE s.status='submitted'
  GROUP BY a.task_student_id
), prepared AS (
  SELECT s.task_id, s.title, s.published_at, s.student_id, s.class_id, s.status,
    pm.full_score,
    CASE WHEN s.status<>'submitted' THEN 'not_submitted'
      WHEN a.answer_count=pm.question_count AND a.graded_count=pm.question_count THEN 'graded'
      ELSE 'pending' END AS grading_status,
    CASE WHEN s.status='submitted' AND a.answer_count=pm.question_count
      AND a.graded_count=pm.question_count THEN a.score_sum ELSE NULL END AS total_score
  FROM scoped s
  JOIN paper_metrics pm ON pm.paper_id=s.paper_id
  LEFT JOIN answers a ON a.task_student_id=s.task_student_id
)
SELECT (SELECT now FROM actor) AS as_of,
  coalesce((SELECT jsonb_agg(jsonb_build_object(
    'studentId', student_id, 'studentName', name, 'studentNo', student_no,
    'classId', class_id, 'className', class_name
  ) ORDER BY student_no COLLATE "C", student_id) FROM roster), '[]'::jsonb) AS roster,
  coalesce((SELECT jsonb_agg(jsonb_build_object(
    'taskId', task_id, 'title', title, 'publishedAt', published_at,
    'studentId', student_id, 'classId', class_id, 'status', status,
    'gradingStatus', grading_status, 'fullScore', full_score::text,
    'totalScore', total_score::text
  ) ORDER BY published_at, task_id, student_id) FROM prepared
    WHERE grading_status='graded'), '[]'::jsonb) AS submissions
"""


def visible_classes(conn, actor_id, is_admin):
    return conn.execute(VISIBLE_CLASSES, (actor_id, is_admin, actor_id)).fetchall()


def grade_options(conn):
    return [row["grade_level"] for row in conn.execute(GRADE_OPTIONS).fetchall()]


def class_access(conn, actor_id, class_id):
    return conn.execute(CLASS_ACCESS, (actor_id, class_id)).fetchone()


def active_classes_for_grade(conn, grade_level):
    return conn.execute(
        """
        SELECT id, name, school_year, grade_level, class_number
        FROM public.classes
        WHERE status='active' AND grade_level=%s
        ORDER BY school_year DESC, class_number, id
        """,
        (grade_level,),
    ).fetchall()


def leaderboard_packet(conn, class_ids, subject, start, end):
    return conn.execute(
        LEADERBOARD_PACKET,
        (
            list(class_ids),
            subject,
            subject,
            start,
            start,
            end,
            end,
        ),
    ).fetchone()
