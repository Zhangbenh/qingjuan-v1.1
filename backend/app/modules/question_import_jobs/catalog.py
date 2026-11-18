"""Matching scope is a selected active book, never an inferred grade from AI."""

from uuid import UUID

from ...errors import ApiError
from ..knowledge import repository as knowledge


def book(conn, book_id, *, require_active=True):
    value = conn.execute("SELECT * FROM public.knowledge_nodes WHERE id=%s", (book_id,)).fetchone()
    if value is None or value["node_type"] != "book":
        raise ApiError("RESOURCE_NOT_FOUND")
    if require_active and value["status"] != "active":
        raise ApiError("INVALID_KNOWLEDGE_SELECTION")
    return value


def candidates(conn, book_id):
    selected = book(conn, book_id)
    rows = knowledge.all_nodes(conn)
    nodes = {row["id"]: row for row in rows}
    result = []
    for row in rows:
        if row["node_type"] != "point":
            continue
        path, current, active = [], row, True
        while current is not None:
            path.insert(0, current["name"])
            active = active and current["status"] == "active"
            if current["parent_id"] is None:
                break
            current = nodes.get(current["parent_id"])
        if not active or current is None or current["id"] != selected["id"]:
            continue
        result.append(
            {
                "knowledgePointId": str(row["id"]),
                "path": path,
                "description": row["description"],
                "boundary": row["boundary"],
                "contentScope": row["content_scope"],
            }
        )
    return result


def validate_scope(conn, book_id, point_ids, subject, *, require_active=True):
    selected = book(conn, book_id, require_active=require_active)
    if selected["subject"] != subject:
        raise ApiError("INVALID_KNOWLEDGE_SELECTION")
    requested = {UUID(str(value)) for value in point_ids}
    if requested:
        rows = knowledge.all_nodes(conn)
        nodes = {row["id"]: row for row in rows}
        for point_id in requested:
            current = nodes.get(point_id)
            if current is None or current["node_type"] != "point":
                raise ApiError("INVALID_KNOWLEDGE_SELECTION")
            while current["parent_id"] is not None:
                current = nodes.get(current["parent_id"])
                if current is None:
                    raise ApiError("INVALID_KNOWLEDGE_SELECTION")
            if current["id"] != selected["id"]:
                raise ApiError("INVALID_KNOWLEDGE_SELECTION")
