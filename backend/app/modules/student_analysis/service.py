"""Read-only student performance, with historical identity and knowledge projections."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from ...errors import ApiError
from ..analytics.service import number
from ..auth.service import timestamp
from . import repository


def student_view(value):
    if value["lastTaskAt"] is not None:
        value["lastTaskAt"] = timestamp(datetime.fromisoformat(value["lastTaskAt"]))
    return value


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


def knowledge_view(items, graded_answers, frozen_metadata):
    grouped, unclassified_tasks = {}, set()
    classified, unclassified = 0, 0
    metadata = {}
    # A newer ungraded task may provide a renamed frozen label, but cannot
    # create a knowledge result without a formal scored-answer contribution.
    for snapshot in frozen_metadata:
        for key, node in (frozen_nodes(snapshot) or {}).items():
            metadata.setdefault(key, node)
    for item in items:
        nodes = frozen_nodes(item["knowledge"])
        task_ids = set(item["taskIds"])
        if nodes is None:
            unclassified += item["answerCount"]
            unclassified_tasks.update(task_ids)
            continue
        classified += item["answerCount"]
        for key, node in nodes.items():
            value = grouped.setdefault(
                key,
                {
                    **metadata.get(key, node),
                    "scoreSum": Decimal(0),
                    "fullScoreSum": Decimal(0),
                    "answerCount": 0,
                    "taskIds": set(),
                },
            )
            value["scoreSum"] += Decimal(item["scoreSum"])
            value["fullScoreSum"] += Decimal(item["fullScoreSum"])
            value["answerCount"] += item["answerCount"]
            value["taskIds"].update(task_ids)
    children = {}
    for value in grouped.values():
        children.setdefault(value["parentId"], []).append(value)
    for values in children.values():
        values.sort(key=lambda value: (value["sortOrder"], value["nodeId"]))
    result, seen = [], set()

    def append(node):
        if node["nodeId"] in seen:
            return
        seen.add(node["nodeId"])
        result.append(
            {
                key: node[key]
                for key in ("nodeId", "nodeType", "parentId", "name", "sortOrder", "answerCount")
            }
            | {
                "scoreSum": number(node["scoreSum"]),
                "fullScoreSum": number(node["fullScoreSum"]),
                "rate": number(node["scoreSum"] / node["fullScoreSum"] * 100),
                "taskCount": len(node["taskIds"]),
            }
        )
        for child in children.get(node["nodeId"], []):
            append(child)

    for node in children.get(None, []):
        append(node)
    # Inconsistent historical hierarchy cannot cause recursion or silent omission.
    for key in sorted(grouped):
        append(grouped[key])
    return result, {
        "gradedAnswers": graded_answers,
        "classifiedAnswers": classified,
        "unclassifiedAnswers": unclassified,
        "unclassifiedTasks": len(unclassified_tasks),
    }


def task_view(task):
    full, total = Decimal(task["fullScore"]), task["totalScore"]
    task["fullScore"] = number(full)
    task["totalScore"] = number(total)
    task["scoreRate"] = None if total is None else number(Decimal(total) / full * 100)
    task["publishedAt"] = timestamp(datetime.fromisoformat(task["publishedAt"]))
    if task["submittedAt"] is not None:
        task["submittedAt"] = timestamp(datetime.fromisoformat(task["submittedAt"]))
    return task


class StudentAnalysisService:
    def __init__(self, auth):
        self.auth = auth

    def students(self, raw, filters):
        with self.auth.authorized(raw, teacher=True) as (conn, actor, _):
            packet = repository.students(conn, actor["id"], filters)
            return {
                "items": [student_view(item) for item in packet["students"]],
                "classes": packet["classes"],
                "subjects": packet["subjects"],
                "page": filters.page,
                "pageSize": filters.pageSize,
                "total": packet["total"],
                "asOf": timestamp(packet["as_of"]),
            }

    def performance(self, raw, student_id, filters):
        with self.auth.authorized(raw, teacher=True) as (conn, actor, _):
            packet = repository.performance(conn, actor["id"], student_id, filters)
            if packet["student"] is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            knowledge, coverage = knowledge_view(
                packet["knowledge_items"], packet["graded_answers"], packet["frozen_metadata"]
            )
            return {
                "student": student_view(packet["student"]),
                "scope": {
                    "studentId": str(student_id),
                    "subject": filters.subject,
                    "from": filters.from_,
                    "to": filters.to,
                },
                "asOf": timestamp(packet["as_of"]),
                "stats": {
                    "assigned": packet["assigned"],
                    "submitted": packet["submitted"],
                    "pending": packet["submitted"] - packet["graded"],
                    "graded": packet["graded"],
                    "averageRate": number(packet["average_rate"]),
                },
                "knowledgeCoverage": coverage,
                "knowledge": knowledge,
                "items": [task_view(item) for item in packet["tasks"]],
                "page": filters.page,
                "pageSize": filters.pageSize,
                "total": packet["assigned"],
            }
