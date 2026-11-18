-- Task timing foundation only. Existing distributions retain NULL (manual) timing.
-- Timing does not close tasks, submit answers or rewrite publication snapshots.

ALTER TABLE public.tasks
  ADD COLUMN opens_at timestamptz,
  ADD COLUMN closes_at timestamptz,
  ADD COLUMN time_limit_minutes integer,
  ADD CONSTRAINT tasks_opens_at_finite CHECK (opens_at IS NULL OR isfinite(opens_at)),
  ADD CONSTRAINT tasks_closes_at_finite CHECK (closes_at IS NULL OR isfinite(closes_at)),
  ADD CONSTRAINT tasks_timing_order CHECK (
    closes_at IS NULL OR (
      closes_at > published_at AND (opens_at IS NULL OR closes_at > opens_at)
    )
  ),
  ADD CONSTRAINT tasks_time_limit_positive CHECK (
    time_limit_minutes IS NULL OR time_limit_minutes > 0
  );

COMMENT ON COLUMN public.tasks.opens_at IS '计划开放时刻；NULL表示随实际发布时间立即开放，发布后不可修改';
COMMENT ON COLUMN public.tasks.closes_at IS '计划截止时刻；NULL表示不设统一截止，不是实际手动结束时间closed_at';
COMMENT ON COLUMN public.tasks.time_limit_minutes IS '预留个人作答时长（正整数分钟）；NULL表示不限时，本阶段不启动个人计时或自动交卷';

-- qj_tasks_guard compares the complete record except status/closed_at/updated_at.
-- The new columns therefore remain immutable without weakening the existing guard.
