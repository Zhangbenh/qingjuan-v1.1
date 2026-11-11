"""Account and membership persistence; services own authorization and transactions."""


def find_student(conn, student_id, *, lock=False):
    return conn.execute(
        "SELECT * FROM public.users WHERE id=%s AND role='student'"
        + (" FOR UPDATE" if lock else ""),
        (student_id,),
    ).fetchone()


def current_memberships(conn, student_id, now, *, lock=False):
    return conn.execute(
        """SELECT m.*,c.school_year,c.managed_by FROM public.class_members m
        JOIN public.classes c ON c.id=m.class_id
        WHERE m.user_id=%s AND m.joined_at<=%s AND m.left_at IS NULL AND c.status='active'
        ORDER BY m.class_id,m.id"""
        + (" FOR UPDATE OF m" if lock else ""),
        (student_id, now),
    ).fetchall()


def find_membership(conn, membership_id, student_id):
    return conn.execute(
        "SELECT * FROM public.class_members WHERE id=%s AND user_id=%s",
        (membership_id, student_id),
    ).fetchone()


def has_future_membership(conn, student_id, now):
    return conn.execute(
        """SELECT EXISTS(SELECT 1 FROM public.class_members m
        JOIN public.classes c ON c.id=m.class_id
        WHERE m.user_id=%s AND m.left_at IS NULL AND m.joined_at>%s
          AND c.status='active') AS value""",
        (student_id, now),
    ).fetchone()["value"]


def student_in_class(conn, class_id, student_id, now):
    return conn.execute(
        """SELECT u.*,m.id AS membership_id,m.class_id,m.joined_at
        FROM public.class_members m JOIN public.users u ON u.id=m.user_id
        WHERE m.class_id=%s AND m.user_id=%s AND m.joined_at<=%s AND m.left_at IS NULL
          AND u.role='student'""",
        (class_id, student_id, now),
    ).fetchone()


def list_students(conn, class_id, filters, now):
    where = "m.class_id=%s AND m.joined_at<=%s AND m.left_at IS NULL AND u.role='student'"
    params = [class_id, now]
    if filters.status != "all":
        where += " AND u.status=%s"
        params.append(filters.status)
    if filters.keyword:
        where += " AND (strpos(lower(u.name),lower(%s))>0 OR strpos(u.identity_number,%s)>0)"
        params.extend([filters.keyword, filters.keyword])
    rows = conn.execute(
        """WITH roster AS (
          SELECT u.id,u.name,u.identity_number,u.status,m.class_id,
          (SELECT count(*) FROM public.class_members current_m
            JOIN public.classes current_c ON current_c.id=current_m.class_id
            WHERE current_m.user_id=u.id AND current_m.joined_at<=%s
              AND current_m.left_at IS NULL AND current_c.status='active') AS current_count
          FROM public.class_members m JOIN public.users u ON u.id=m.user_id WHERE """
        + where
        + """) SELECT totals.total,page.* FROM (SELECT count(*) AS total FROM roster) totals
          LEFT JOIN LATERAL (SELECT * FROM roster ORDER BY identity_number,id LIMIT %s OFFSET %s)
            page ON true ORDER BY page.identity_number,page.id""",
        [now, *params, filters.pageSize, min((filters.page - 1) * filters.pageSize, 2**63 - 1)],
    ).fetchall()
    return rows[0]["total"], [row for row in rows if row["id"] is not None]


def create_student(conn, model, encoded_password):
    return conn.execute(
        """INSERT INTO public.users(name,login_name,password_hash,role,identity_number)
        VALUES(%s,%s,%s,'student',%s) RETURNING *""",
        (model.name, model.loginName, encoded_password, model.identityNumber),
    ).fetchone()


def update_student(conn, student_id, values):
    return conn.execute(
        """UPDATE public.users SET name=%s,login_name=%s,identity_number=%s,status=%s
        WHERE id=%s RETURNING *""",
        (
            values["name"],
            values["login_name"],
            values["identity_number"],
            values["status"],
            student_id,
        ),
    ).fetchone()


def create_membership(conn, class_id, student_id, now):
    return conn.execute(
        """INSERT INTO public.class_members(class_id,user_id,joined_at)
        VALUES(%s,%s,%s) RETURNING *""",
        (class_id, student_id, now),
    ).fetchone()


def end_membership(conn, membership_id, now):
    return conn.execute(
        """UPDATE public.class_members SET left_at=%s
        WHERE id=%s AND left_at IS NULL RETURNING *""",
        (now, membership_id),
    ).fetchone()
