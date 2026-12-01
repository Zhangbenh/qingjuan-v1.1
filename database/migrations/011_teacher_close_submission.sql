-- Record early teacher collection without rewriting existing attempts.
ALTER TABLE public.task_students
  DROP CONSTRAINT task_students_submission_source_valid,
  DROP CONSTRAINT task_students_submission_source_state,
  ADD CONSTRAINT task_students_submission_source_valid CHECK (
    submission_source IS NULL OR submission_source IN ('student','timeout','teacher_close')
  ),
  ADD CONSTRAINT task_students_submission_source_state CHECK (
    submission_source IS NULL OR (
      status='submitted' AND submitted_at IS NOT NULL AND isfinite(submitted_at)
      AND (
        (submission_source IN ('student','teacher_close')
          AND (effective_deadline_at IS NULL OR submitted_at < effective_deadline_at))
        OR (submission_source='timeout'
          AND effective_deadline_at IS NOT NULL AND submitted_at >= effective_deadline_at)
      )
    )
  );

COMMENT ON COLUMN public.task_students.submission_source IS
  '服务器填写student主动提交、timeout自然到期或teacher_close教师提前收卷；历史来源未知时保留NULL';
