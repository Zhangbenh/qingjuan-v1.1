"""Implemented request boundaries for identity, roster, questions, media and papers.

The target OpenAPI has additional future operations. Only deployed routes belong here.
"""

import re
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class OperationPolicy:
    operation_id: str
    method: str
    path: str
    pattern: re.Pattern
    body_kind: Literal["none", "json", "multipart"]
    query_fields: frozenset[str]

    @property
    def json_body(self):
        return self.body_kind == "json"

    @property
    def authenticated(self):
        return self.operation_id not in {"A01", "A02", "A03"}

    @property
    def teacher(self):
        return self.path.startswith("/api/v1/teacher/")


def policy(operation_id, method, path, *, body=False, query=""):
    path = "/api/v1" + path
    expression = "/".join(
        r"[^/]+" if part.startswith("{") and part.endswith("}") else re.escape(part)
        for part in path.split("/")
    )
    return OperationPolicy(
        operation_id,
        method,
        path,
        re.compile("^" + expression + "$"),
        "json" if body is True else "multipart" if body == "multipart" else "none",
        frozenset(query.split()),
    )


POLICIES = (
    policy("A01", "POST", "/auth/login", body=True),
    policy("A02", "POST", "/auth/logout"),
    policy("A03", "GET", "/me"),
    policy("A04", "PUT", "/me/password", body=True),
    policy(
        "A06",
        "GET",
        "/teacher/questions",
        query="page pageSize keyword questionType subject status knowledgeTag",
    ),
    policy("A07", "GET", "/teacher/questions/{questionId}"),
    policy("A08", "POST", "/teacher/questions", body=True),
    policy("A09", "PUT", "/teacher/questions/{questionId}", body=True),
    policy("A10", "PATCH", "/teacher/questions/{questionId}/status", body=True),
    policy("A11", "POST", "/teacher/media", body="multipart"),
    policy("A12", "GET", "/media/{mediaId}/content"),
    policy("A13", "GET", "/teacher/papers", query="page pageSize keyword subject status"),
    policy("A14", "GET", "/teacher/papers/{paperId}"),
    policy("A15", "POST", "/teacher/papers", body=True),
    policy("A16", "PUT", "/teacher/papers/{paperId}", body=True),
    policy("A17", "POST", "/teacher/papers/{paperId}/copy", body=True),
    policy("A18", "PATCH", "/teacher/papers/{paperId}/status", body=True),
    policy("A19", "DELETE", "/teacher/papers/{paperId}", query="expectedUpdatedAt"),
    policy(
        "A20",
        "GET",
        "/teacher/classes",
        query="page pageSize keyword schoolYear gradeLevel status scope",
    ),
    policy("A21", "GET", "/teacher/classes/{classId}"),
    policy("A22", "POST", "/teacher/classes", body=True),
    policy("A23", "PATCH", "/teacher/classes/{classId}", body=True),
    policy("A24", "PATCH", "/teacher/classes/{classId}/status", body=True),
    policy("A25", "GET", "/teacher/classes/{classId}/teachers"),
    policy(
        "A26", "GET", "/teacher/classes/{classId}/teacher-candidates", query="page pageSize keyword"
    ),
    policy("A27", "PUT", "/teacher/classes/{classId}/teachers", body=True),
    policy(
        "A28", "GET", "/teacher/classes/{classId}/students", query="page pageSize keyword status"
    ),
    policy("A29", "GET", "/teacher/classes/{classId}/students/{studentId}"),
    policy("A30", "POST", "/teacher/classes/{classId}/students", body=True),
    policy("A31", "POST", "/teacher/classes/{classId}/students/join", body=True),
    policy("A32", "PATCH", "/teacher/classes/{classId}/students/{studentId}", body=True),
    policy("A33", "POST", "/teacher/classes/{classId}/students/{studentId}/transfer", body=True),
    policy("A34", "POST", "/teacher/classes/{classId}/students/{studentId}/leave", body=True),
    policy(
        "A35", "POST", "/teacher/classes/{classId}/students/{studentId}/reset-password", body=True
    ),
)


def find_policy(method, path):
    return next(
        (item for item in POLICIES if item.method == method and item.pattern.fullmatch(path)), None
    )
