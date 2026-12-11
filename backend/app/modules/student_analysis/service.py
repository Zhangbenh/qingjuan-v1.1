"""Read-only student performance, with historical identity and knowledge projections."""

import json
from datetime import datetime
from decimal import Decimal
from hashlib import sha256

from ...access import is_admin
from ...errors import ApiError
from ..analytics.service import number
from ..auth.service import timestamp
from ..knowledge.snapshot import frozen_nodes
from . import repository


def student_view(value):
    if value["lastTaskAt"] is not None:
        value["lastTaskAt"] = timestamp(datetime.fromisoformat(value["lastTaskAt"]))
    return value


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


def task_score_view(task):
    full, total = Decimal(task["fullScore"]), task["totalScore"]
    task["fullScore"] = number(full)
    task["totalScore"] = number(total)
    task["scoreRate"] = None if total is None else number(Decimal(total) / full * 100)
    task["publishedAt"] = timestamp(datetime.fromisoformat(task["publishedAt"]))


def task_view(task):
    task_score_view(task)
    if task["submittedAt"] is not None:
        task["submittedAt"] = timestamp(datetime.fromisoformat(task["submittedAt"]))
    return task


def recent_loss_points(items):
    points = {}
    for item in items:
        nodes = frozen_nodes(item["knowledge"]) or {}
        lost_score = Decimal(item["lostScore"])
        for node_id, node in nodes.items():
            if node["nodeType"] != "point":
                continue
            point = points.setdefault(
                node_id, {"nodeId": node_id, "lossCount": 0, "lostScore": Decimal(0)}
            )
            point["lossCount"] += item["lossCount"]
            point["lostScore"] += lost_score
    ranked = sorted(
        points.values(),
        key=lambda point: (-point["lossCount"], -point["lostScore"], point["nodeId"]),
    )
    return [{**point, "lostScore": number(point["lostScore"])} for point in ranked[:10]]


class StudentAnalysisService:
    def __init__(self, auth):
        self.auth = auth

    def students(self, raw, filters):
        with self.auth.authorized(raw, teacher=True) as (conn, actor, _):
            if filters.view == "classes":
                packet = repository.class_cards(
                    conn, actor["id"], filters, is_admin=is_admin(actor)
                )
                for group in packet["groups"]:
                    for card in group["students"]:
                        student_view(card["student"])
                result = {"groups": packet["groups"], "subject": packet["subject"]}
            else:
                packet = repository.students(conn, actor["id"], filters, is_admin=is_admin(actor))
                result = {"items": [student_view(item) for item in packet["students"]]}
            return {
                **result,
                "classes": packet["classes"],
                "subjects": packet["subjects"],
                "page": filters.page,
                "pageSize": filters.pageSize,
                "total": packet["total"],
                "asOf": timestamp(packet["as_of"]),
            }

    def performance(self, raw, student_id, filters):
        with self.auth.authorized(raw, teacher=True) as (conn, actor, _):
            packet = repository.performance(
                conn, actor["id"], student_id, filters, is_admin=is_admin(actor)
            )
            if packet["student"] is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            knowledge, coverage = knowledge_view(
                packet["knowledge_items"], packet["graded_answers"], packet["frozen_metadata"]
            )
            result = {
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
            if filters.includeRecent:
                for task in packet["recent_grades"]:
                    task_score_view(task)
                result["recent"] = {
                    "averageRate": number(packet["recent_average_rate"]),
                    "items": packet["recent_grades"],
                }
            if filters.includeRecentLossPoints:
                result["recentLossPoints"] = recent_loss_points(packet["recent_losses"])
            return result

    def knowledge_answers(self, raw, student_id, point_id, filters):
        with self.auth.authorized(raw, teacher=True) as (conn, actor, _):
            packet = repository.knowledge_answers(
                conn, actor["id"], student_id, point_id, filters, is_admin=is_admin(actor)
            )
            if not packet["visible_student"]:
                raise ApiError("RESOURCE_NOT_FOUND")
            key = str(point_id)
            paper_items = {
                item_id
                for item_id, snapshot in packet["snapshots"].items()
                if (frozen_nodes(snapshot) or {}).get(key, {}).get("nodeType") == "point"
            }
            matching = [item for item in packet["items"] if item["paperItemId"] in paper_items]
            revision = sha256(json.dumps(matching, sort_keys=True).encode()).hexdigest()
            offset = (filters.page - 1) * filters.pageSize
            rows = matching[offset : offset + filters.pageSize]
            for item in rows:
                item["submittedAt"] = timestamp(datetime.fromisoformat(item["submittedAt"]))
                item["score"] = number(item["score"])
                item["fullScore"] = number(item["fullScore"])
            return {
                "items": rows,
                "page": filters.page,
                "pageSize": filters.pageSize,
                "total": len(matching),
                "revision": revision,
            }
