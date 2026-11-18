"""One MVCC statement for global counts and two independently bounded task lists."""

from ..tasks.repository import METRICS, VISIBLE


def read_dashboard(conn, actor_id, filters):
    rows = conn.execute(
        "WITH visible AS ("
        + VISIBLE
        + "t.published_by=%s),"
        + METRICS
        + """, prepared AS (
          SELECT v.*,tp.progress,tc.classes FROM visible v
          JOIN task_progress tp ON tp.task_id=v.id
          JOIN task_classes tc ON tc.task_id=v.id
        ), totals AS (
          SELECT (SELECT count(*) FROM visible WHERE status='open') AS open_tasks,
            count(*) FILTER(WHERE grading_status='pending') AS pending_submissions,
            count(*) FILTER(WHERE status='submitted') AS submitted_submissions,
            count(*) FILTER(WHERE grading_status='graded') AS graded_submissions
          FROM recipients
        ), selected AS (
          (SELECT 'recent'::text AS list_kind,
            row_number() OVER(ORDER BY published_at DESC,id) AS list_position,p.*
           FROM prepared p ORDER BY published_at DESC,id LIMIT %s)
          UNION ALL
          (SELECT 'pending'::text AS list_kind,
            row_number() OVER(ORDER BY published_at,id) AS list_position,p.*
           FROM prepared p WHERE (progress->>'pending')::bigint>0
           ORDER BY published_at,id LIMIT %s)
        )
        SELECT totals.*,statement_timestamp() AS as_of,selected.* FROM totals
        LEFT JOIN selected ON true ORDER BY list_kind,list_position""",
        (actor_id, filters.recentLimit, filters.pendingLimit),
    ).fetchall()
    return (
        rows[0],
        [row for row in rows if row["list_kind"] == "recent"],
        [row for row in rows if row["list_kind"] == "pending"],
    )
