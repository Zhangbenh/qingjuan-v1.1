"""Teacher-readable directory with a separately configured maintenance authority."""

from datetime import datetime
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb

from ...errors import ApiError
from ..admin_accounts.audit import write_audit
from . import repository


class KnowledgeService:
    def __init__(self, auth, maintainers):
        self.auth, self.maintainers = auth, set(maintainers)

    def maintains(self, user):
        return bool(user.get("is_admin")) or user["id"] in self.maintainers

    def list(self, raw, filters):
        with self.auth.authorized(raw, teacher=True) as (conn, user, _session):
            rows = repository.all_nodes(conn)
            nodes = {row["id"]: row for row in rows}
            result = []
            for row in rows:
                current = row
                while current["parent_id"] is not None:
                    current = nodes[current["parent_id"]]
                if (
                    filters.parentId is not None
                    and row["parent_id"] != filters.parentId
                    or filters.nodeType
                    and row["node_type"] != filters.nodeType
                    or filters.bookId is not None
                    and current["id"] != filters.bookId
                    or filters.keyword.casefold() not in row["name"].casefold()
                    or filters.status != "all"
                    and row["status"] != filters.status
                ):
                    continue
                result.append(repository.public_node(row, nodes))
            return {
                "items": result,
                "permissions": {"canManage": self.maintains(user)},
            }

    def read(self, raw, node_id):
        with self.auth.authorized(raw, teacher=True) as (conn, _, _session):
            rows = repository.all_nodes(conn)
            nodes = {row["id"]: row for row in rows}
            if node_id not in nodes:
                raise ApiError("RESOURCE_NOT_FOUND")
            return repository.public_node(nodes[node_id], nodes)

    def usage(self, raw, node_id):
        with self.auth.authorized(raw, teacher=True) as (conn, user, _session):
            row = repository.node_usage(conn, node_id, user["id"])
            if row is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            from ..auth.service import timestamp

            return {
                "nodeId": str(row["id"]),
                "nodeUpdatedAt": timestamp(row["updated_at"]),
                "asOf": timestamp(row["as_of"]),
                "coveredPointCount": row["covered_points"],
                "selectablePointCount": row["selectable_points"],
                "myQuestions": {
                    "active": row["my_active"],
                    "archived": row["my_archived"],
                    "total": row["my_total"],
                },
                "catalogQuestions": (
                    {
                        "active": row["catalog_active"],
                        "archived": row["catalog_archived"],
                        "total": row["catalog_total"],
                    }
                    if self.maintains(user)
                    else None
                ),
            }

    def write(self, raw, csrf, model, node_id=None):
        with self.auth.authorized(raw, csrf, check_write=True, teacher=True) as (conn, user, _):
            if not self.maintains(user):
                raise ApiError("FORBIDDEN")
            try:
                if node_id is None:
                    data = model.model_dump()
                    row = conn.execute(
                        """INSERT INTO public.knowledge_nodes(id,node_type,parent_id,name,sort_order,status,subject,publisher,edition,grade_level,volume,content_scope,description,boundary,source_refs,created_by,updated_by)
                       VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                        (
                            uuid4(),
                            model.nodeType,
                            model.parentId,
                            model.name,
                            model.sortOrder,
                            model.status,
                            model.subject,
                            model.publisher,
                            model.edition,
                            model.gradeLevel,
                            model.volume,
                            model.contentScope,
                            model.description,
                            model.boundary or "" if model.nodeType == "point" else None,
                            Jsonb(data["sourceRefs"] or []) if model.nodeType == "point" else None,
                            user["id"],
                            user["id"],
                        ),
                    ).fetchone()
                else:
                    row = conn.execute(
                        "SELECT * FROM public.knowledge_nodes WHERE id=%s FOR UPDATE", (node_id,)
                    ).fetchone()
                    if row is None:
                        raise ApiError("RESOURCE_NOT_FOUND")
                    if row["updated_at"] != datetime.fromisoformat(model.expectedUpdatedAt):
                        from ..auth.service import timestamp

                        raise ApiError(
                            "UPDATE_CONFLICT", current_updated_at=timestamp(row["updated_at"])
                        )
                    if row["node_type"] != "point" and any(
                        getattr(model, key) is not None
                        for key in ["description", "boundary", "sourceRefs", "contentScope"]
                    ):
                        raise ApiError("VALIDATION_ERROR")
                    if row["node_type"] == "point" and (
                        model.description is None or model.contentScope is None
                    ):
                        raise ApiError("VALIDATION_ERROR")
                    row = conn.execute(
                        """UPDATE public.knowledge_nodes SET name=%s,sort_order=%s,status=%s,description=%s,boundary=%s,source_refs=%s,content_scope=%s,updated_by=%s WHERE id=%s RETURNING *""",
                        (
                            model.name,
                            model.sortOrder,
                            model.status,
                            model.description,
                            model.boundary or "" if row["node_type"] == "point" else None,
                            Jsonb([ref.model_dump() for ref in model.sourceRefs or []])
                            if row["node_type"] == "point"
                            else None,
                            model.contentScope,
                            user["id"],
                            node_id,
                        ),
                    ).fetchone()
            except psycopg.errors.UniqueViolation:
                raise ApiError("KNOWLEDGE_NODE_CONFLICT") from None
            except (psycopg.errors.CheckViolation, psycopg.errors.ForeignKeyViolation):
                raise ApiError("VALIDATION_ERROR") from None
            nodes = {value["id"]: value for value in repository.all_nodes(conn)}
            write_audit(
                conn,
                user["id"],
                "knowledge.create" if node_id is None else "knowledge.update",
                "knowledge_node",
                row["id"],
                {"name": row["name"], "nodeType": row["node_type"]},
            )
            return repository.public_node(row, nodes)
