-- Additive only. Existing rows receive is_admin = false from the column default.
-- This file does not UPDATE, DELETE, or backfill any existing row, and it does
-- not grant administrator to any person. That one-row grant stays outside migrations.

ALTER TABLE public.users
  ADD COLUMN is_admin boolean NOT NULL DEFAULT false;

ALTER TABLE public.users
  ADD CONSTRAINT users_admin_is_teacher CHECK (NOT is_admin OR role = 'teacher');

COMMENT ON COLUMN public.users.is_admin IS
  '管理员仍是 teacher 角色。默认否。授予或取消不改变 role。';

CREATE TABLE public.admin_audit_log (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  actor_id uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
  action text NOT NULL CHECK (action ~ '^[a-z][a-z0-9_.]{0,63}$'),
  target_type text NOT NULL CHECK (target_type ~ '^[a-z][a-z0-9_]{0,31}$'),
  target_id uuid,
  detail jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT admin_audit_log_detail_object CHECK (jsonb_typeof(detail) = 'object'),
  CONSTRAINT admin_audit_log_no_password CHECK (
    NOT (detail ?| ARRAY['password','passwordHash','password_hash','newPassword','initialPassword','currentPassword'])
  )
);

CREATE INDEX admin_audit_log_created_idx ON public.admin_audit_log (created_at DESC, id DESC);
CREATE INDEX admin_audit_log_actor_idx ON public.admin_audit_log (actor_id, created_at DESC);

COMMENT ON TABLE public.admin_audit_log IS
  '管理操作记录。只追加，说明里不存密码。应用账号仅 SELECT 与 INSERT。';

-- Reject an update or delete that would leave zero active administrators.
-- A database that still has zero administrators is unchanged: the guard only
-- fires when an existing active administrator is removed.
CREATE FUNCTION public.qj_keep_active_admin() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE remaining integer;
BEGIN
  IF TG_OP = 'UPDATE' THEN
    IF OLD.is_admin AND OLD.status = 'active' AND OLD.role = 'teacher'
       AND NOT (NEW.is_admin AND NEW.status = 'active' AND NEW.role = 'teacher') THEN
      SELECT count(*) INTO remaining FROM public.users
      WHERE id <> OLD.id AND is_admin AND status = 'active' AND role = 'teacher';
      IF remaining = 0 THEN
        RAISE EXCEPTION 'at least one active administrator is required' USING ERRCODE = '23514';
      END IF;
    END IF;
    RETURN NEW;
  END IF;
  IF OLD.is_admin AND OLD.status = 'active' AND OLD.role = 'teacher' THEN
    SELECT count(*) INTO remaining FROM public.users
    WHERE id <> OLD.id AND is_admin AND status = 'active' AND role = 'teacher';
    IF remaining = 0 THEN
      RAISE EXCEPTION 'at least one active administrator is required' USING ERRCODE = '23514';
    END IF;
  END IF;
  RETURN OLD;
END $$;

CREATE TRIGGER users_keep_active_admin
  BEFORE UPDATE OR DELETE ON public.users
  FOR EACH ROW EXECUTE FUNCTION public.qj_keep_active_admin();
