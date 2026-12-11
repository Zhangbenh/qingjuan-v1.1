-- Administrator role constraints, the last-admin trigger, and the append-only audit log.
-- Every mutation is rolled back. The questions table gains no visibility column.
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'users' AND column_name = 'is_admin'
      AND is_nullable = 'NO' AND data_type = 'boolean' AND column_default = 'false'
  ) THEN
    RAISE EXCEPTION 'users.is_admin must be boolean NOT NULL DEFAULT false';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'users_admin_is_teacher' AND conrelid = 'public.users'::regclass
  ) THEN
    RAISE EXCEPTION 'users_admin_is_teacher is missing';
  END IF;
  IF to_regclass('public.admin_audit_log') IS NULL THEN
    RAISE EXCEPTION 'admin_audit_log is missing';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_trigger
    WHERE tgname = 'users_keep_active_admin' AND tgrelid = 'public.users'::regclass AND NOT tgisinternal
  ) THEN
    RAISE EXCEPTION 'users_keep_active_admin is missing';
  END IF;
  IF EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'questions'
      AND column_name IN ('visibility', 'shared', 'is_shared')
  ) THEN
    RAISE EXCEPTION 'questions must not gain a visibility column';
  END IF;
  IF NOT (
    has_table_privilege('qingjuan_app', 'public.admin_audit_log', 'SELECT')
    AND has_table_privilege('qingjuan_app', 'public.admin_audit_log', 'INSERT')
    AND NOT has_table_privilege('qingjuan_app', 'public.admin_audit_log', 'UPDATE')
    AND NOT has_table_privilege('qingjuan_app', 'public.admin_audit_log', 'DELETE')
    AND NOT has_table_privilege('qingjuan_app', 'public.admin_audit_log', 'TRUNCATE')
  ) THEN
    RAISE EXCEPTION 'qingjuan_app must keep SELECT and INSERT only on admin_audit_log';
  END IF;
END $$;

BEGIN;
DO $$
DECLARE
  first_id uuid := gen_random_uuid();
  second_id uuid := gen_random_uuid();
  student_id uuid := gen_random_uuid();
BEGIN
  INSERT INTO public.users(id, name, login_name, password_hash, role)
  VALUES
    (first_id, '约束管理员甲', 'constraint.admin.a', 'not-a-password', 'teacher'),
    (second_id, '约束管理员乙', 'constraint.admin.b', 'not-a-password', 'teacher');
  INSERT INTO public.users(id, name, login_name, password_hash, role, identity_number)
  VALUES (student_id, '约束学生', 'constraint.admin.student', 'not-a-password', 'student', 'C-014');

  BEGIN
    UPDATE public.users SET is_admin = true WHERE id = student_id;
    RAISE EXCEPTION 'a student was allowed to become an administrator';
  EXCEPTION WHEN check_violation THEN
    NULL;
  END;
  IF (SELECT is_admin FROM public.users WHERE id = student_id) THEN
    RAISE EXCEPTION 'rejected student administrator flag persisted';
  END IF;

  UPDATE public.users SET is_admin = true WHERE id = first_id;
  BEGIN
    UPDATE public.users SET is_admin = false WHERE id = first_id;
    RAISE EXCEPTION 'the last administrator was demoted';
  EXCEPTION WHEN check_violation THEN
    NULL;
  END;
  BEGIN
    UPDATE public.users SET status = 'disabled' WHERE id = first_id;
    RAISE EXCEPTION 'the last administrator was disabled';
  EXCEPTION WHEN check_violation THEN
    NULL;
  END;
  BEGIN
    DELETE FROM public.users WHERE id = first_id;
    RAISE EXCEPTION 'the last administrator was deleted';
  EXCEPTION WHEN check_violation THEN
    NULL;
  END;
  IF NOT (SELECT is_admin AND status = 'active' FROM public.users WHERE id = first_id) THEN
    RAISE EXCEPTION 'rejected last-administrator change persisted';
  END IF;

  UPDATE public.users SET is_admin = true WHERE id = second_id;
  UPDATE public.users SET is_admin = false WHERE id = first_id;
  IF (SELECT is_admin FROM public.users WHERE id = first_id)
     OR NOT (SELECT is_admin FROM public.users WHERE id = second_id) THEN
    RAISE EXCEPTION 'a second administrator must allow demotion of the first';
  END IF;

  INSERT INTO public.admin_audit_log(actor_id, action, target_type, target_id, detail)
  VALUES (second_id, 'teacher.update', 'teacher', first_id, '{"status":"disabled"}'::jsonb);
  BEGIN
    INSERT INTO public.admin_audit_log(actor_id, action, target_type, target_id, detail)
    VALUES (second_id, 'teacher.reset_password', 'teacher', first_id, '{"password":"secret"}'::jsonb);
    RAISE EXCEPTION 'an audit detail containing a password was stored';
  EXCEPTION WHEN check_violation THEN
    NULL;
  END;
  IF EXISTS (
    SELECT 1 FROM public.admin_audit_log
    WHERE detail ?| ARRAY['password','passwordHash','password_hash','newPassword','initialPassword','currentPassword']
  ) THEN
    RAISE EXCEPTION 'audit log contains a password field';
  END IF;
END $$;
ROLLBACK;
