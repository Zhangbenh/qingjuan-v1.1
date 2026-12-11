"""Teacher account reads. Writes stay in the service so the last-admin guard is one place."""

_TEACHER = "role='teacher'"

_CLASSES = """
SELECT coalesce(jsonb_agg(jsonb_build_object('id',c.id,'name',c.name)
         ORDER BY c.school_year DESC,c.grade_level,c.name COLLATE "C",c.id), '[]'::jsonb)
FROM public.class_members m
JOIN public.classes c ON c.id=m.class_id
WHERE m.user_id=u.id AND m.subject IS NOT NULL AND m.left_at IS NULL
  AND m.joined_at<=clock_timestamp() AND c.status='active'
"""

_TASKS = """
SELECT coalesce(jsonb_agg(jsonb_build_object(
         'taskId',t.id,'title',t.title,
         'uncollected',t.status='open',
         'ungradedAttempts',(
           SELECT count(*) FROM public.task_students s
           WHERE s.task_id=t.id AND s.status='submitted' AND EXISTS (
             SELECT 1 FROM public.answer_records a
             WHERE a.task_student_id=s.id AND a.score IS NULL)))
       ORDER BY t.published_at DESC,t.id), '[]'::jsonb)
FROM public.tasks t
WHERE t.published_by=u.id AND (
  t.status='open' OR EXISTS (
    SELECT 1 FROM public.task_students s
    JOIN public.answer_records a ON a.task_student_id=s.id
    WHERE s.task_id=t.id AND s.status='submitted' AND a.score IS NULL))
"""


def _page(filters):
    return filters.pageSize, (filters.page - 1) * filters.pageSize


def list_teachers(conn, filters):
    status = None if filters.status == "all" else filters.status
    total = conn.execute(
        f"""SELECT count(*) FROM public.users u WHERE {_TEACHER}
            AND (%s::text IS NULL OR u.status=%s)
            AND (%s='' OR strpos(lower(u.name),lower(%s))>0
                 OR strpos(lower(u.login_name),lower(%s))>0)""",
        (status, status, filters.keyword, filters.keyword, filters.keyword),
    ).fetchone()["count"]
    rows = conn.execute(
        f"""SELECT u.id,u.name,u.login_name,u.status,u.is_admin,u.updated_at,
              ({_CLASSES}) AS teaching_classes,
              ({_TASKS}) AS attention_tasks
            FROM public.users u
            WHERE {_TEACHER}
              AND (%s::text IS NULL OR u.status=%s)
              AND (%s='' OR strpos(lower(u.name),lower(%s))>0
                   OR strpos(lower(u.login_name),lower(%s))>0)
            ORDER BY u.name COLLATE "C",u.id
            LIMIT %s OFFSET %s""",
        (status, status, filters.keyword, filters.keyword, filters.keyword, *_page(filters)),
    ).fetchall()
    return total, rows


def teacher_snapshot(conn, teacher_id):
    return conn.execute(
        f"""SELECT u.id,u.name,u.login_name,u.status,u.is_admin,u.updated_at,
              ({_CLASSES}) AS teaching_classes,
              ({_TASKS}) AS attention_tasks
            FROM public.users u WHERE u.id=%s AND {_TEACHER}""",
        (teacher_id,),
    ).fetchone()


def lock_teacher(conn, teacher_id):
    return conn.execute(
        f"""SELECT id,name,login_name,password_hash,role,status,is_admin,updated_at
            FROM public.users WHERE id=%s AND {_TEACHER} FOR UPDATE""",
        (teacher_id,),
    ).fetchone()


def other_active_admins(conn, teacher_id):
    return conn.execute(
        """SELECT count(*) FROM public.users
           WHERE id<>%s AND role='teacher' AND status='active' AND is_admin""",
        (teacher_id,),
    ).fetchone()["count"]


def insert_teacher(conn, name, login_name, password_hash, is_admin):
    return conn.execute(
        """INSERT INTO public.users(name,login_name,password_hash,role,is_admin)
           VALUES(%s,%s,%s,'teacher',%s)
           RETURNING id,name,login_name,status,is_admin,updated_at""",
        (name, login_name, password_hash, is_admin),
    ).fetchone()


def update_teacher(conn, teacher_id, *, name, status, is_admin):
    return conn.execute(
        """UPDATE public.users SET name=%s,status=%s,is_admin=%s
           WHERE id=%s RETURNING id,name,login_name,status,is_admin,updated_at""",
        (name, status, is_admin, teacher_id),
    ).fetchone()


def list_audit(conn, filters):
    total = conn.execute("SELECT count(*) FROM public.admin_audit_log").fetchone()["count"]
    rows = conn.execute(
        """SELECT l.id,l.actor_id,actor.name AS actor_name,l.action,l.target_type,
                  l.target_id,l.detail,l.created_at
           FROM public.admin_audit_log l
           JOIN public.users actor ON actor.id=l.actor_id
           ORDER BY l.created_at DESC,l.id DESC
           LIMIT %s OFFSET %s""",
        _page(filters),
    ).fetchall()
    return total, rows
