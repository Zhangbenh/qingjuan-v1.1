"""Active teaching classes for the current teacher: status=active, current membership."""

TAUGHT_CLASSES = """
SELECT c.id, c.name, c.school_year, c.grade_level, c.class_number, c.status
FROM public.classes c
WHERE c.status = 'active'
  AND EXISTS (
    SELECT 1 FROM public.class_members m
    WHERE m.class_id = c.id AND m.user_id = %s
      AND m.joined_at <= statement_timestamp() AND m.left_at IS NULL
  )
ORDER BY c.school_year DESC, c.grade_level, c.class_number, c.id
"""


def taught_classes(conn, actor_id):
    return conn.execute(TAUGHT_CLASSES, (actor_id,)).fetchall()


def taught_grade_levels(conn, actor_id):
    grades = []
    seen = set()
    for row in taught_classes(conn, actor_id):
        grade = row["grade_level"]
        if grade not in seen:
            seen.add(grade)
            grades.append(grade)
    return sorted(grades)


def taught_class_ids(conn, actor_id):
    return [row["id"] for row in taught_classes(conn, actor_id)]
