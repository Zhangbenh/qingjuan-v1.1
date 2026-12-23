-- Additive only. Existing papers keep their rows; grade_level starts NULL and is
-- backfilled from published task snapshots or title tokens. No table is dropped
-- or truncated, and locked/archived papers stay otherwise unchanged.

ALTER TABLE public.papers
  ADD COLUMN IF NOT EXISTS grade_level SMALLINT NULL;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'papers_grade_level_check'
      AND conrelid = 'public.papers'::regclass
  ) THEN
    ALTER TABLE public.papers
      ADD CONSTRAINT papers_grade_level_check
      CHECK (grade_level IS NULL OR grade_level BETWEEN 1 AND 12);
  END IF;
END $$;

CREATE INDEX IF NOT EXISTS papers_grade_level_idx ON public.papers (grade_level);

COMMENT ON COLUMN public.papers.grade_level IS
  '可选适用年级，1—12。空表示尚未标注；草稿可后补。';

-- Keep business timestamps stable while filling the new column.
-- Published papers are otherwise immutable, so the row guard is paused only
-- for this additive backfill and restored before the migration commits.
ALTER TABLE public.papers DISABLE TRIGGER papers_guard;
ALTER TABLE public.papers DISABLE TRIGGER z_touch;

WITH paper_task_grades AS (
  SELECT t.paper_id, s.grade_level_snapshot AS grade_level
  FROM public.tasks t
  JOIN public.task_students s ON s.task_id = t.id
),
shared_grade AS (
  SELECT paper_id, MIN(grade_level) AS grade_level
  FROM paper_task_grades
  GROUP BY paper_id
  HAVING COUNT(DISTINCT grade_level) = 1
),
latest_task AS (
  SELECT DISTINCT ON (paper_id) paper_id, id AS task_id
  FROM public.tasks
  ORDER BY paper_id, published_at DESC, id DESC
),
latest_single_grade AS (
  SELECT lt.paper_id, MIN(s.grade_level_snapshot) AS grade_level
  FROM latest_task lt
  JOIN public.task_students s ON s.task_id = lt.task_id
  GROUP BY lt.paper_id
  HAVING COUNT(DISTINCT s.grade_level_snapshot) = 1
),
resolved AS (
  SELECT COALESCE(shared_grade.paper_id, latest_single_grade.paper_id) AS paper_id,
    COALESCE(shared_grade.grade_level, latest_single_grade.grade_level) AS grade_level
  FROM shared_grade
  FULL JOIN latest_single_grade ON latest_single_grade.paper_id = shared_grade.paper_id
)
UPDATE public.papers p
SET grade_level = resolved.grade_level
FROM resolved
WHERE p.id = resolved.paper_id
  AND p.grade_level IS NULL
  AND resolved.grade_level BETWEEN 1 AND 12;

-- Longer tokens first so 十二年级 is not read as 二年级, and 12年级 as 2年级.
UPDATE public.papers p
SET grade_level = matched.grade_level
FROM (
  SELECT DISTINCT ON (p2.id) p2.id, tokens.grade_level
  FROM public.papers p2
  JOIN (
    VALUES
      ('十二年级', 12), ('12年级', 12),
      ('十一年级', 11), ('11年级', 11),
      ('十年级', 10), ('10年级', 10),
      ('九年级', 9), ('9年级', 9),
      ('八年级', 8), ('8年级', 8),
      ('七年级', 7), ('7年级', 7),
      ('六年级', 6), ('6年级', 6),
      ('五年级', 5), ('5年级', 5),
      ('四年级', 4), ('4年级', 4),
      ('三年级', 3), ('3年级', 3),
      ('二年级', 2), ('2年级', 2),
      ('一年级', 1), ('1年级', 1),
      ('高三', 12), ('高二', 11), ('高一', 10),
      ('初三', 9), ('初二', 8), ('初一', 7)
  ) AS tokens(token, grade_level)
    ON strpos(p2.title, tokens.token) > 0
  WHERE p2.grade_level IS NULL
  ORDER BY p2.id, length(tokens.token) DESC, tokens.grade_level DESC
) matched
WHERE p.id = matched.id
  AND p.grade_level IS NULL;

ALTER TABLE public.papers ENABLE TRIGGER z_touch;
ALTER TABLE public.papers ENABLE TRIGGER papers_guard;
