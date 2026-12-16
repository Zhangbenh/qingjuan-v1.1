def list_visible(conn, user, filters):
    teaching = """EXISTS(SELECT 1 FROM public.class_members tm
        WHERE tm.class_id=c.id AND tm.user_id=%s AND tm.joined_at<=clock_timestamp()
          AND tm.left_at IS NULL)"""
    admin = bool(user.get("is_admin"))
    predicates, params = [], []
    if not admin:
        predicates.append(teaching)
        params.append(user["id"])
    if filters.scope == "managed":
        # Administrators already see every class. Ordinary teachers have no managed scope.
        if not admin:
            predicates.append("false")
    elif filters.scope == "teaching":
        predicates.append(teaching)
        params.append(user["id"])
    if filters.status != "all":
        predicates.append("c.status=%s")
        params.append(filters.status)
    if filters.schoolYear:
        predicates.append("c.school_year=%s")
        params.append(filters.schoolYear)
    if filters.gradeLevel:
        predicates.append("c.grade_level=%s")
        params.append(filters.gradeLevel)
    if filters.keyword:
        # Literal substring, not a client-supplied SQL wildcard expression.
        predicates.append("strpos(lower(c.name),lower(%s))>0")
        params.append(filters.keyword)
    where = " AND ".join(predicates) if predicates else "true"
    # Count and page share one MVCC snapshot, including an empty/out-of-range page.
    rows = conn.execute(
        """
        WITH visible AS (SELECT c.* FROM public.classes c WHERE """
        + where
        + """)
        SELECT totals.total, page.* FROM (SELECT count(*) AS total FROM visible) totals
        LEFT JOIN LATERAL (
        SELECT c.*,
          (SELECT count(*) FROM public.class_members m JOIN public.users u ON u.id=m.user_id
            WHERE m.class_id=c.id AND m.joined_at<=clock_timestamp() AND m.left_at IS NULL
              AND u.role='student') AS student_count,
          (SELECT count(*) FROM public.class_members m JOIN public.users u ON u.id=m.user_id
            WHERE m.class_id=c.id AND m.joined_at<=clock_timestamp() AND m.left_at IS NULL
              AND u.role='student' AND u.status='active') AS eligible_student_count,
    """
        + teaching
        + """ AS is_teaching FROM visible c """
        + """
        ORDER BY c.school_year,c.grade_level,c.class_number,c.id LIMIT %s OFFSET %s
        ) page ON true
        ORDER BY page.school_year,page.grade_level,page.class_number,page.id
    """,
        [
            *params,
            user["id"],
            filters.pageSize,
            min((filters.page - 1) * filters.pageSize, 2**63 - 1),
        ],
    ).fetchall()
    return rows[0]["total"], [row for row in rows if row["id"] is not None]


def find_class(conn, class_id):
    return conn.execute("SELECT * FROM public.classes WHERE id=%s", (class_id,)).fetchone()


def lock_classes(conn, class_ids):
    rows = conn.execute(
        "SELECT * FROM public.classes WHERE id=ANY(%s) ORDER BY id FOR UPDATE",
        (list(set(class_ids)),),
    ).fetchall()
    return {row["id"]: row for row in rows}


def is_teaching(conn, class_id, user_id, now):
    return conn.execute(
        """SELECT EXISTS(SELECT 1 FROM public.class_members
          WHERE class_id=%s AND user_id=%s AND joined_at<=%s AND left_at IS NULL) AS value""",
        (class_id, user_id, now),
    ).fetchone()["value"]


def detail_record(conn, class_id, actor_id, now):
    return conn.execute(
        """SELECT c.*,manager.name AS managed_by_name,
          EXISTS(SELECT 1 FROM public.class_members m WHERE m.class_id=c.id
            AND m.user_id=%s AND m.joined_at<=%s AND m.left_at IS NULL) AS is_teaching,
          (SELECT count(*) FROM public.class_members m JOIN public.users u ON u.id=m.user_id
            WHERE m.class_id=c.id AND m.joined_at<=%s AND m.left_at IS NULL
              AND u.role='student') AS student_count,
          (SELECT count(*) FROM public.class_members m JOIN public.users u ON u.id=m.user_id
            WHERE m.class_id=c.id AND m.joined_at<=%s AND m.left_at IS NULL
              AND u.role='student' AND u.status='active') AS eligible_student_count
          FROM public.classes c JOIN public.users manager ON manager.id=c.managed_by
          WHERE c.id=%s""",
        (actor_id, now, now, now, class_id),
    ).fetchone()


def create_class(conn, model, actor_id):
    return conn.execute(
        """INSERT INTO public.classes(name,school_year,grade_level,class_number,managed_by)
        VALUES(%s,%s,%s,%s,%s) RETURNING *""",
        (model.name, model.schoolYear, model.gradeLevel, model.classNumber, actor_id),
    ).fetchone()


def rename_class(conn, class_id, name):
    return conn.execute(
        "UPDATE public.classes SET name=%s WHERE id=%s RETURNING *", (name, class_id)
    ).fetchone()


def archive_class(conn, class_id):
    return conn.execute(
        "UPDATE public.classes SET status='archived' WHERE id=%s RETURNING *", (class_id,)
    ).fetchone()


def has_unended_students(conn, class_id):
    return conn.execute(
        """SELECT EXISTS(SELECT 1 FROM public.class_members m JOIN public.users u ON u.id=m.user_id
        WHERE m.class_id=%s AND m.left_at IS NULL AND u.role='student') AS value""",
        (class_id,),
    ).fetchone()["value"]


def touch_classes(conn, class_ids):
    rows = []
    # Caller already holds these parent locks; preserve a deterministic write order as well.
    for class_id in sorted(set(class_ids)):
        rows.append(
            conn.execute(
                "UPDATE public.classes SET name=name WHERE id=%s RETURNING *", (class_id,)
            ).fetchone()
        )
    return {row["id"]: row for row in rows}


def teacher_memberships(conn, class_id, now, *, lock=False):
    return conn.execute(
        """SELECT m.*,u.name FROM public.class_members m JOIN public.users u ON u.id=m.user_id
        WHERE m.class_id=%s AND m.left_at IS NULL AND m.joined_at<=%s AND u.role='teacher'
        ORDER BY u.name,m.user_id,m.subject,m.id"""
        + (" FOR UPDATE OF m" if lock else ""),
        (class_id, now),
    ).fetchall()


def lock_teachers(conn, teacher_ids):
    if not teacher_ids:
        return []
    return conn.execute(
        "SELECT id,role,status FROM public.users WHERE id=ANY(%s) ORDER BY id FOR UPDATE",
        (list(set(teacher_ids)),),
    ).fetchall()


def end_teacher_membership(conn, membership_id, now):
    conn.execute("UPDATE public.class_members SET left_at=%s WHERE id=%s", (now, membership_id))


def create_teacher_membership(conn, class_id, teacher_id, subject, now):
    return conn.execute(
        """INSERT INTO public.class_members(class_id,user_id,subject,joined_at)
        VALUES(%s,%s,%s,%s) RETURNING *""",
        (class_id, teacher_id, subject, now),
    ).fetchone()


def teacher_candidates(conn, filters):
    where = "role='teacher' AND status='active'"
    params = []
    keyword = filters.keyword.strip()
    if keyword:
        where += " AND (strpos(lower(name),lower(%s))>0 OR strpos(lower(login_name),lower(%s))>0)"
        params.extend((keyword, keyword))
    rows = conn.execute(
        "WITH candidates AS (SELECT id,name FROM public.users WHERE "
        + where
        + """ )
        SELECT totals.total,page.* FROM (SELECT count(*) AS total FROM candidates) totals
        LEFT JOIN LATERAL (SELECT * FROM candidates ORDER BY name,id LIMIT %s OFFSET %s) page
          ON true ORDER BY page.name,page.id""",
        [*params, filters.pageSize, min((filters.page - 1) * filters.pageSize, 2**63 - 1)],
    ).fetchall()
    return rows[0]["total"], [row for row in rows if row["id"] is not None]
