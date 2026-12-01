"""Validate the curriculum chain captured in a frozen paper item."""

from uuid import UUID


def frozen_nodes(snapshot):
    """Accept only a complete frozen ID/ancestor chain; never infer from labels."""
    if not isinstance(snapshot, dict):
        return None
    points, groups = snapshot.get("knowledgePointIds"), snapshot.get("knowledgeGroups")
    if not isinstance(points, list) or not points or not isinstance(groups, dict):
        return None
    nodes = {}
    for plural, kind in (
        ("books", "book"),
        ("units", "unit"),
        ("lessons", "lesson"),
        ("points", "point"),
    ):
        values = groups.get(plural)
        if not isinstance(values, list):
            return None
        for node in values:
            if not isinstance(node, dict):
                return None
            try:
                identity = str(UUID(node["id"]))
                parent = node.get("parentId")
                parent = None if parent is None else str(UUID(parent))
                name, order = node["name"], node["sortOrder"]
                if (
                    node.get("nodeType") != kind
                    or not isinstance(name, str)
                    or not name
                    or not isinstance(order, int)
                    or isinstance(order, bool)
                    or order < 1
                    or identity in nodes
                    or (kind == "book") != (parent is None)
                ):
                    return None
                nodes[identity] = {
                    "nodeId": identity,
                    "nodeType": kind,
                    "parentId": parent,
                    "name": name,
                    "sortOrder": order,
                }
            except (KeyError, ValueError, TypeError, AttributeError):
                return None
    selected = {}
    for point in points:
        try:
            key = str(UUID(point))
        except (ValueError, TypeError, AttributeError):
            return None
        for kind in ("point", "lesson", "unit", "book"):
            current = nodes.get(key)
            if current is None or current["nodeType"] != kind:
                return None
            selected[key] = current
            key = current["parentId"]
        if key is not None:
            return None
    return selected
