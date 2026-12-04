-- Distinguish a whole-class publication from an explicit student list.
-- Existing tasks remain whole-class. Recipient rows are not rewritten.

ALTER TABLE public.tasks
  ADD COLUMN recipient_mode text NOT NULL DEFAULT 'class',
  ADD CONSTRAINT tasks_recipient_mode_valid CHECK (recipient_mode IN ('class', 'students'));

COMMENT ON COLUMN public.tasks.recipient_mode IS '发布方式：class 为整班，students 为指定学生；发布后不可修改。旧任务默认为 class，不回填名单';

-- qj_tasks_guard compares the complete record except status/closed_at/updated_at.
-- The new column therefore remains immutable without weakening the existing guard.
