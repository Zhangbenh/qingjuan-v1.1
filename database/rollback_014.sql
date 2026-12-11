-- Removes only the objects added by 014_admin_role.sql.
-- Does not update or delete any other table. Run only after a backup, and only
-- when the new column and audit table should disappear. Rolling the program
-- back to v1.1.7 does not require this script.

DROP TRIGGER IF EXISTS users_keep_active_admin ON public.users;
DROP FUNCTION IF EXISTS public.qj_keep_active_admin();
DROP TABLE IF EXISTS public.admin_audit_log;
ALTER TABLE public.users DROP CONSTRAINT IF EXISTS users_admin_is_teacher;
ALTER TABLE public.users DROP COLUMN IF EXISTS is_admin;
