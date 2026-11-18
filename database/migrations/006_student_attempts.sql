-- Real student attempts: a fixed personal deadline and server-owned submission source.
-- The runner owns this transaction. Existing submission timestamps keep their meaning.
SET LOCAL timezone = 'UTC';

-- Parent-before-child admission also prevents a concurrent close during backfill.
LOCK TABLE public.tasks IN SHARE ROW EXCLUSIVE MODE;
LOCK TABLE public.task_students IN ACCESS EXCLUSIVE MODE;

CREATE TEMP TABLE qj_attempts_before_upgrade ON COMMIT DROP AS
SELECT id, to_jsonb(s) AS original_record FROM public.task_students s;

ALTER TABLE public.task_students
  ADD COLUMN effective_deadline_at timestamptz,
  ADD COLUMN submission_source text;

-- Only these two known row triggers are suspended, while the table is exclusively
-- locked. No ordinary business field or conflict token may change during backfill.
DO $$
BEGIN
  IF (SELECT count(*) FROM pg_trigger
      WHERE tgrelid='public.task_students'::regclass AND NOT tgisinternal
        AND tgenabled='O'
        AND ((tgname='task_students_guard'
          AND tgfoid='public.qj_task_students_guard()'::regprocedure)
          OR (tgname='z_touch' AND tgfoid='public.qj_touch()'::regprocedure))) <> 2 THEN
    RAISE EXCEPTION 'student attempt upgrade requires enabled expected guards';
  END IF;
END $$;
ALTER TABLE public.task_students DISABLE TRIGGER task_students_guard;
ALTER TABLE public.task_students DISABLE TRIGGER z_touch;

UPDATE public.task_students s
SET effective_deadline_at = CASE
  WHEN t.closes_at IS NULL THEN s.started_at + make_interval(mins => t.time_limit_minutes)
  WHEN t.time_limit_minutes IS NULL THEN t.closes_at
  ELSE least(t.closes_at, s.started_at + make_interval(mins => t.time_limit_minutes))
END
FROM public.tasks t
WHERE t.id=s.task_id AND s.status='draft'
  AND (t.closes_at IS NOT NULL OR t.time_limit_minutes IS NOT NULL);

ALTER TABLE public.task_students ENABLE TRIGGER task_students_guard;
ALTER TABLE public.task_students ENABLE TRIGGER z_touch;

-- Inconsistent historic timed starts abort the complete migration, rather than
-- silently changing the start, deadline, answer or update timestamp.
DO $$
BEGIN
  IF EXISTS (
    SELECT FROM public.task_students s JOIN public.tasks t ON t.id=s.task_id
    WHERE s.status='draft' AND s.effective_deadline_at IS NOT NULL
      AND (NOT isfinite(s.started_at) OR NOT isfinite(s.effective_deadline_at)
        OR s.started_at < greatest(t.published_at, t.opens_at)
        OR s.effective_deadline_at <= s.started_at)
  ) THEN
    RAISE EXCEPTION 'historic timed attempt is inconsistent; student attempt upgrade aborted';
  END IF;
  IF EXISTS (
    SELECT FROM qj_attempts_before_upgrade b
    FULL JOIN public.task_students s USING(id)
    WHERE b.id IS NULL OR s.id IS NULL
      OR b.original_record IS DISTINCT FROM
        (to_jsonb(s)-ARRAY['effective_deadline_at','submission_source'])
  ) THEN
    RAISE EXCEPTION 'student attempt upgrade changed historic business fields';
  END IF;
END $$;

ALTER TABLE public.task_students
  ADD CONSTRAINT task_students_deadline_valid CHECK (
    effective_deadline_at IS NULL OR (
      isfinite(effective_deadline_at) AND started_at IS NOT NULL
      AND isfinite(started_at) AND effective_deadline_at > started_at
    )
  ),
  ADD CONSTRAINT task_students_submission_source_valid CHECK (
    submission_source IS NULL OR submission_source IN ('student','timeout')
  ),
  ADD CONSTRAINT task_students_submission_source_state CHECK (
    submission_source IS NULL OR (
      status='submitted' AND submitted_at IS NOT NULL AND isfinite(submitted_at)
      AND (
        (submission_source='student'
          AND (effective_deadline_at IS NULL OR submitted_at < effective_deadline_at))
        OR (submission_source='timeout'
          AND effective_deadline_at IS NOT NULL AND submitted_at >= effective_deadline_at)
      )
    )
  );

CREATE INDEX task_students_due_idx
  ON public.task_students(effective_deadline_at,task_id,id)
  WHERE status='draft' AND effective_deadline_at IS NOT NULL;

CREATE OR REPLACE FUNCTION public.qj_task_students_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE parent public.tasks%ROWTYPE; expected_deadline timestamptz;
BEGIN
  IF TG_OP='DELETE' THEN
    RAISE EXCEPTION 'published recipient records cannot be deleted' USING ERRCODE='23514';
  END IF;
  SELECT * INTO parent FROM public.tasks WHERE id=NEW.task_id FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'task does not exist' USING ERRCODE='23503';
  END IF;
  IF TG_OP='INSERT' THEN
    IF parent.status<>'open' OR NEW.status<>'not_started'
       OR NEW.effective_deadline_at IS NOT NULL OR NEW.submission_source IS NOT NULL THEN
      RAISE EXCEPTION 'new recipients require an open task and an unstarted attempt'
        USING ERRCODE='23514';
    END IF;
    IF NOT EXISTS (SELECT FROM public.users WHERE id=NEW.student_id AND role='student') THEN
      RAISE EXCEPTION 'recipient must be a student' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
  END IF;
  IF (to_jsonb(NEW)-ARRAY['status','started_at','saved_at','submitted_at',
        'effective_deadline_at','submission_source','updated_at'])
      IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['status','started_at','saved_at','submitted_at',
        'effective_deadline_at','submission_source','updated_at']) THEN
    RAISE EXCEPTION 'recipient identity and publication snapshots are immutable'
      USING ERRCODE='23514';
  END IF;
  IF OLD.status='submitted' THEN
    RAISE EXCEPTION 'submitted recipient record is read only' USING ERRCODE='23514';
  END IF;
  IF parent.status<>'open' THEN
    RAISE EXCEPTION 'closed task does not accept student writes' USING ERRCODE='23514';
  END IF;
  IF OLD.status='draft' AND NEW.status='not_started' THEN
    RAISE EXCEPTION 'attempt cannot return to not_started' USING ERRCODE='23514';
  END IF;
  IF OLD.started_at IS NOT NULL AND NEW.started_at IS DISTINCT FROM OLD.started_at THEN
    RAISE EXCEPTION 'attempt start time is immutable' USING ERRCODE='23514';
  END IF;
  IF OLD.status='not_started' AND NEW.status='draft' THEN
    IF NEW.started_at IS NULL OR NOT isfinite(NEW.started_at)
       OR NEW.started_at < greatest(parent.published_at,parent.opens_at) THEN
      RAISE EXCEPTION 'attempt start must be finite and within the published opening'
        USING ERRCODE='23514';
    END IF;
    expected_deadline := CASE
      WHEN parent.closes_at IS NULL AND parent.time_limit_minutes IS NULL THEN NULL
      WHEN parent.closes_at IS NULL THEN
        NEW.started_at + make_interval(mins => parent.time_limit_minutes)
      WHEN parent.time_limit_minutes IS NULL THEN parent.closes_at
      ELSE least(parent.closes_at,NEW.started_at + make_interval(mins => parent.time_limit_minutes))
    END;
    IF NEW.effective_deadline_at IS DISTINCT FROM expected_deadline
       OR (expected_deadline IS NOT NULL AND expected_deadline <= NEW.started_at) THEN
      RAISE EXCEPTION 'attempt deadline must equal the fixed effective deadline at start'
        USING ERRCODE='23514';
    END IF;
  ELSIF NEW.effective_deadline_at IS DISTINCT FROM OLD.effective_deadline_at THEN
    RAISE EXCEPTION 'attempt deadline is immutable after the first start'
      USING ERRCODE='23514';
  END IF;
  IF NEW.status='submitted' THEN
    IF OLD.status<>'draft' OR NEW.submission_source IS NULL
       OR NEW.submitted_at IS NULL OR NOT isfinite(NEW.submitted_at) THEN
      RAISE EXCEPTION 'new submission requires a started attempt and server submission metadata'
        USING ERRCODE='23514';
    END IF;
    IF (SELECT count(*) FROM public.answer_records WHERE task_student_id=NEW.id)
       <> (SELECT count(*) FROM public.paper_items WHERE paper_id=parent.paper_id) THEN
      RAISE EXCEPTION 'submission must include an answer record for every paper item, including blanks'
        USING ERRCODE='23514';
    END IF;
  ELSIF NEW.submission_source IS NOT NULL THEN
    RAISE EXCEPTION 'submission source is only recorded with a completed submission'
      USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;

COMMENT ON COLUMN public.task_students.effective_deadline_at IS
  '首次开始由服务计算并核验：统一截止与started_at加个人时长较早者；未开始或不限时NULL；固定后不可修改';
COMMENT ON COLUMN public.task_students.submission_source IS
  '服务器填写student主动提交或timeout自然到期；历史已提交无法确认来源时保留NULL；不接受客户端指定';
COMMENT ON COLUMN public.task_students.submitted_at IS
  '实际执行提交的服务器时间；到期补偿不倒写为截止时间；未提交为空';
