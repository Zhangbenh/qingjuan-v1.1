-- Add the bounded source-quality review run to existing recognition tasks.
-- Only the enum CHECK changes: no rows, timestamps, ownership or input are rewritten.
ALTER TABLE public.question_recognition_jobs
  DROP CONSTRAINT question_recognition_jobs_run_kind_check;
ALTER TABLE public.question_recognition_jobs
  ADD CONSTRAINT question_recognition_jobs_run_kind_check
    CHECK (run_kind IN ('initial', 'retry_failed', 'recognize', 'knowledge', 'quality'));
