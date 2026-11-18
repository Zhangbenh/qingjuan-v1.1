"""ID based directory projections; names are never used as identity."""

from uuid import UUID

from ...errors import ApiError
from ..auth.service import timestamp

GROUPS = {"book": "books", "unit": "units", "lesson": "lessons", "point": "points"}


def all_nodes(conn):
    return conn.execute("SELECT * FROM public.knowledge_nodes ORDER BY sort_order,id").fetchall()


def node_usage(conn, node_id, teacher_id):
    """Read node metadata and all usage totals in one statement snapshot.

    The finite four-level directory lets this query include a point itself or
    any ancestor without inferring ownership from display names. DISTINCT is
    applied to question IDs before counting, so several matching points still
    represent one question. Historical paper snapshots are not part of usage.
    """
    return conn.execute(
        """
        WITH target AS (
          SELECT id,updated_at FROM public.knowledge_nodes WHERE id=%s
        ), covered_points AS (
          SELECT p.id,
            p.status='active' AND l.status='active'
              AND u.status='active' AND b.status='active' AS selectable
          FROM public.knowledge_nodes p
          JOIN public.knowledge_nodes l ON l.id=p.parent_id
          JOIN public.knowledge_nodes u ON u.id=l.parent_id
          JOIN public.knowledge_nodes b ON b.id=u.parent_id
          CROSS JOIN target t
          WHERE p.node_type='point' AND t.id IN(p.id,l.id,u.id,b.id)
        ), covered_questions AS (
          SELECT DISTINCT q.id,q.created_by,q.status
          FROM public.questions q
          JOIN public.question_knowledge_links link ON link.question_id=q.id
          JOIN covered_points p ON p.id=link.point_id
          WHERE q.status IN ('active','archived')
        ), totals AS (
          SELECT count(*) FILTER(WHERE created_by=%s AND status='active') AS my_active,
            count(*) FILTER(WHERE created_by=%s AND status='archived') AS my_archived,
            count(*) FILTER(WHERE created_by=%s) AS my_total,
            count(*) FILTER(WHERE status='active') AS catalog_active,
            count(*) FILTER(WHERE status='archived') AS catalog_archived,
            count(*) AS catalog_total
          FROM covered_questions
        )
        SELECT t.id,t.updated_at,statement_timestamp() AS as_of,
          (SELECT count(*) FROM covered_points) AS covered_points,
          (SELECT count(*) FROM covered_points WHERE selectable) AS selectable_points,
          totals.*
        FROM target t CROSS JOIN totals
        """,
        (node_id, teacher_id, teacher_id, teacher_id),
    ).fetchone()


def public_node(row, nodes=None):
    active = row["status"] == "active"
    current = row
    if nodes is not None:
        while current["parent_id"] is not None:
            current = nodes[current["parent_id"]]
            active = active and current["status"] == "active"
    result = {
        "id": str(row["id"]),
        "nodeType": row["node_type"],
        "parentId": str(row["parent_id"]) if row["parent_id"] else None,
        "name": row["name"],
        "sortOrder": row["sort_order"],
        "status": row["status"],
        "effectiveActive": active,
        "selectable": row["node_type"] == "point" and active,
        "createdAt": timestamp(row["created_at"]),
        "updatedAt": timestamp(row["updated_at"]),
    }
    if row["node_type"] == "book":
        result.update(
            subject=row["subject"],
            publisher=row["publisher"],
            edition=row["edition"],
            gradeLevel=row["grade_level"],
            volume=row["volume"],
        )
    if row["node_type"] == "point":
        result.update(
            contentScope=row["content_scope"],
            description=row["description"],
            boundary=row["boundary"],
            sourceRefs=row["source_refs"],
        )
    return result


def projection(point_ids, rows):
    nodes = {row["id"]: row for row in rows}
    selected = set()
    for point in point_ids:
        current = nodes.get(UUID(str(point)))
        if current is None:
            raise ApiError("RESOURCE_NOT_FOUND")
        while current is not None:
            selected.add(current["id"])
            current = nodes.get(current["parent_id"])
    groups = {key: [] for key in GROUPS.values()}
    ordered = sorted(
        (nodes[key] for key in selected),
        key=lambda row: (list(GROUPS).index(row["node_type"]), row["sort_order"], str(row["id"])),
    )
    tags = []
    for row in ordered:
        groups[GROUPS[row["node_type"]]].append(public_node(row, nodes))
        if row["name"] not in tags:
            tags.append(row["name"])
    return {
        "knowledgePointIds": sorted(str(key) for key in point_ids),
        "knowledgeGroups": groups,
        "knowledgeTags": tags,
    }


def attach(conn, records):
    if not records:
        return records
    rows = all_nodes(conn)
    ids = [row["id"] for row in records]
    links = conn.execute(
        "SELECT question_id,point_id FROM public.question_knowledge_links WHERE question_id=ANY(%s)",
        (ids,),
    ).fetchall()
    grouped = {key: [] for key in ids}
    for link in links:
        grouped[link["question_id"]].append(link["point_id"])
    return [
        {**row, "knowledge_projection": projection(grouped[row["id"]], rows)} for row in records
    ]


def point_ids(conn, question_id):
    return {
        row["point_id"]
        for row in conn.execute(
            "SELECT point_id FROM public.question_knowledge_links WHERE question_id=%s",
            (question_id,),
        ).fetchall()
    }


def validate_selection(conn, point_ids, subject, retained=frozenset()):
    requested = {UUID(str(value)) for value in point_ids}
    if len(requested) != len(point_ids) or not 1 <= len(requested) <= 20:
        raise ApiError("INVALID_KNOWLEDGE_SELECTION")
    # Finite type hierarchy bounds this recursive walk. Stable lock order avoids deadlocks.
    rows = conn.execute(
        """WITH RECURSIVE chain AS (
        SELECT id,parent_id FROM public.knowledge_nodes WHERE id=ANY(%s)
        UNION SELECT n.id,n.parent_id FROM public.knowledge_nodes n JOIN chain c ON n.id=c.parent_id)
        SELECT n.* FROM public.knowledge_nodes n WHERE n.id IN(SELECT id FROM chain) ORDER BY n.id FOR SHARE""",
        (sorted(requested),),
    ).fetchall()
    nodes = {row["id"]: row for row in rows}
    for key in requested:
        current = nodes.get(key)
        if current is None or current["node_type"] != "point":
            raise ApiError("INVALID_KNOWLEDGE_SELECTION")
        while current is not None:
            if key not in retained and current["status"] != "active":
                raise ApiError("INVALID_KNOWLEDGE_SELECTION")
            if current["node_type"] == "book" and current["subject"] != subject:
                raise ApiError("INVALID_KNOWLEDGE_SELECTION")
            current = nodes.get(current["parent_id"])
    return projection(requested, rows)


def replace_links(conn, question_id, requested, actor_id, previous=frozenset()):
    requested = {UUID(str(value)) for value in requested}
    removed, added = set(previous) - requested, requested - set(previous)
    if removed:
        conn.execute(
            "DELETE FROM public.question_knowledge_links WHERE question_id=%s AND point_id=ANY(%s)",
            (question_id, sorted(removed)),
        )
    for key in sorted(added):
        conn.execute(
            "INSERT INTO public.question_knowledge_links(question_id,point_id,created_by) VALUES(%s,%s,%s)",
            (question_id, key, actor_id),
        )
