"""Implemented request boundaries for identity, roster, questions, media, papers and tasks.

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
        return self.operation_id not in {"A01", "A02", "A03", "P01", "P02", "P03"} and not (
            self.operation_id.startswith("AI")
        )

    @property
    def ai_import(self):
        return self.path.startswith("/api/v1/ai-import")

    @property
    def teacher(self):
        return self.path.startswith("/api/v1/teacher/")

    @property
    def student(self):
        return self.path.startswith("/api/v1/student/")

    @property
    def admin(self):
        return self.path.startswith("/api/v1/admin/")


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
    policy("AI01", "GET", "/ai-import/me"),
    policy("AI02", "GET", "/ai-import/books"),
    policy("AI03", "GET", "/ai-import/books/{bookId}/knowledge-points"),
    policy("AI04", "POST", "/ai-import/duplicate-checks", body=True),
    policy("AI05", "POST", "/ai-import/media", body="multipart"),
    policy("AI06", "GET", "/ai-import/media/{mediaId}"),
    policy("AI07", "POST", "/ai-import/questions", body=True),
    policy("AI08", "GET", "/ai-import/batches", query="page pageSize"),
    policy("AI09", "GET", "/ai-import/batches/{clientBatchId}"),
    policy("AI10", "GET", "/ai-import/batches/{clientBatchId}/questions/{importKey}"),
    policy("AI11", "PUT", "/ai-import/batches/{clientBatchId}/questions/{importKey}", body=True),
    policy("AI12", "DELETE", "/ai-import/batches/{clientBatchId}/questions/{importKey}"),
    policy("AI13", "POST", "/ai-import/batches/{clientBatchId}/seal", body=True),
    policy("AI14", "POST", "/ai-import/batches/{clientBatchId}/confirm", body=True),
    policy("AI15", "POST", "/ai-import/batches/{clientBatchId}/withdraw", body=True),
    policy("AI16", "POST", "/ai-import/mcp", body=True),
    policy("AI17", "GET", "/ai-import/mcp"),
    policy("AI18", "DELETE", "/ai-import/mcp"),
    policy("A92", "GET", "/admin/ai-import/batches", query="page pageSize status"),
    policy("A93", "GET", "/admin/ai-import/batches/{batchId}"),
    policy("A94", "GET", "/admin/ai-import/keys"),
    policy("A95", "POST", "/admin/ai-import/keys", body=True),
    policy("A96", "POST", "/admin/ai-import/keys/{keyId}/revoke"),
    policy("A69", "POST", "/teacher/question-import-jobs", body="multipart"),
    policy("A70", "GET", "/teacher/question-import-jobs", query="page pageSize bookId status"),
    policy("A71", "GET", "/teacher/question-import-jobs/{jobId}"),
    policy("A72", "POST", "/teacher/question-import-jobs/{jobId}/runs", body=True),
    policy(
        "A67",
        "GET",
        "/teacher/learning/students",
        query="keyword classId page pageSize view subject gradeLevel gradeScope",
    ),
    policy(
        "A68",
        "GET",
        "/teacher/learning/students/{studentId}",
        query="subject from to page pageSize includeRecent includeRecentLossPoints",
    ),
    policy(
        "A76",
        "GET",
        "/teacher/learning/students/{studentId}/knowledge/{pointId}/answers",
        query="subject mode from to page pageSize",
    ),
    policy(
        "R02",
        "GET",
        "/teacher/learning/classes/{classId}",
        query="subject from to pointId",
    ),
    policy(
        "R03",
        "GET",
        "/teacher/learning/grades/{gradeLevel}",
        query="schoolYear subject from to commonPapersOnly",
    ),
    policy(
        "R04",
        "GET",
        "/teacher/learning/leaderboards",
        query=(
            "subject subjectId subject_id scope classId class_id "
            "gradeLevel gradeId grade_id days limit"
        ),
    ),
    policy(
        "R05",
        "GET",
        "/student/leaderboards",
        query="subject subjectId subject_id days limit",
    ),
    policy("P01", "POST", "/pi/auth/login", body=True),
    policy("P02", "POST", "/pi/auth/logout"),
    policy("P03", "GET", "/pi/me"),
    policy(
        "A41",
        "GET",
        "/teacher/tasks/{taskId}/grading-queue",
        query="mode classId paperItemId reviewStatus pageSize cursor after",
    ),
    policy("A42", "GET", "/teacher/tasks/{taskId}/submissions/{taskStudentId}"),
    policy("A43", "GET", "/teacher/tasks/{taskId}/answers/{answerId}", query="includeExplanation"),
    policy("A44", "PUT", "/teacher/tasks/{taskId}/answers/{answerId}/grading-draft", body=True),
    policy(
        "A45",
        "DELETE",
        "/teacher/tasks/{taskId}/answers/{answerId}/grading-draft",
        query="expectedVersion",
    ),
    policy("A46", "PUT", "/teacher/tasks/{taskId}/answers/{answerId}/grade", body=True),
    policy("A47", "GET", "/teacher/tasks/{taskId}/analysis", query="classId"),
    policy("A48", "GET", "/teacher/tasks/{taskId}/results", query="classId page pageSize sort"),
    policy(
        "A74",
        "GET",
        "/teacher/tasks/{taskId}/analysis/questions/{paperItemId}/respondents",
        query="classId group optionId page pageSize",
    ),
    policy(
        "A49",
        "GET",
        "/student/tasks",
        query="page pageSize keyword taskStatus answerStatus includeInstructions",
    ),
    policy("A50", "GET", "/student/tasks/{taskId}"),
    policy("A51", "POST", "/student/tasks/{taskId}/start"),
    policy("A52", "PUT", "/student/tasks/{taskId}/answers/{paperItemId}", body=True),
    policy("A53", "POST", "/student/tasks/{taskId}/submit", body=True),
    policy(
        "A54",
        "GET",
        "/student/tasks/{taskId}/receipt",
        query="includeResult includeReview includeReviewPath",
    ),
    policy("A75", "GET", "/student/tasks/{taskId}/submission-status"),
    policy(
        "A56", "GET", "/teacher/knowledge-nodes", query="parentId nodeType bookId keyword status"
    ),
    policy("A57", "GET", "/teacher/knowledge-nodes/{nodeId}"),
    policy("A58", "POST", "/teacher/knowledge-nodes", body=True),
    policy("A59", "PATCH", "/teacher/knowledge-nodes/{nodeId}", body=True),
    policy("A60", "GET", "/teacher/knowledge-nodes/{nodeId}/usage"),
    policy("A01", "POST", "/auth/login", body=True),
    policy("A02", "POST", "/auth/logout"),
    policy("A03", "GET", "/me"),
    policy("A04", "PUT", "/me/password", body=True),
    policy("A05", "GET", "/teacher/dashboard", query="recentLimit pendingLimit"),
    policy("A82", "GET", "/teacher/subjects"),
    policy(
        "A06",
        "GET",
        "/teacher/questions",
        query=(
            "page pageSize keyword questionType subject status "
            "knowledgeNodeIds knowledgeMatch order includeFace "
            "includeRecentlyUsed hideRecentlyUsed exceptPaperId gradeLevel"
        ),
    ),
    policy("A73", "GET", "/teacher/questions/catalog", query="subject status"),
    policy("A55", "POST", "/teacher/questions/import", body="multipart"),
    policy("A07", "GET", "/teacher/questions/{questionId}"),
    policy("A08", "POST", "/teacher/questions", body=True),
    policy("A09", "PUT", "/teacher/questions/{questionId}", body=True),
    policy("A10", "PATCH", "/teacher/questions/{questionId}/status", body=True),
    policy("A61", "DELETE", "/teacher/questions/{questionId}", query="expectedUpdatedAt"),
    policy("A62", "POST", "/teacher/question-recognitions", body="multipart"),
    policy("A63", "GET", "/teacher/question-recognitions", query="page pageSize status requestId"),
    policy("A64", "GET", "/teacher/question-recognitions/{jobId}"),
    policy("A65", "POST", "/teacher/question-recognitions/{jobId}/runs", body=True),
    policy("A66", "GET", "/teacher/question-recognitions/{jobId}/files/{fileId}"),
    policy("A11", "POST", "/teacher/media", body="multipart"),
    policy("A12", "GET", "/media/{mediaId}/content"),
    policy(
        "A13",
        "GET",
        "/teacher/papers",
        query="page pageSize keyword subject status owner gradeLevel gradeScope",
    ),
    policy("A89", "POST", "/teacher/papers/auto-assembly/scope", body=True),
    policy("A90", "POST", "/teacher/papers/auto-assembly/draw", body=True),
    policy("A91", "POST", "/teacher/papers/auto-assembly/mastery", body=True),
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
    policy("A88", "GET", "/teacher/classes/rollover/reminder"),
    policy("A83", "GET", "/teacher/classes/rollover/preview"),
    policy("A84", "POST", "/teacher/classes/rollover/preview", body=True),
    policy("A85", "POST", "/teacher/classes/rollover", body=True),
    policy(
        "A86",
        "GET",
        "/teacher/classes/rollover/operations",
        query="page pageSize",
    ),
    policy("A87", "POST", "/teacher/classes/rollover/operations/{operationId}/undo"),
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
    policy(
        "A36",
        "GET",
        "/teacher/tasks",
        query="page pageSize keyword status subject schoolYear gradeLevel gradeScope classId from to owner",
    ),
    policy(
        "A77",
        "GET",
        "/admin/teachers",
        query="page pageSize keyword status",
    ),
    policy("A78", "POST", "/admin/teachers", body=True),
    policy("A79", "PATCH", "/admin/teachers/{teacherId}", body=True),
    policy("A80", "POST", "/admin/teachers/{teacherId}/reset-password", body=True),
    policy("A81", "GET", "/admin/audit-log", query="page pageSize"),
    policy("A37", "GET", "/teacher/tasks/{taskId}"),
    policy("A38", "POST", "/teacher/tasks", body=True),
    policy("A39", "POST", "/teacher/tasks/{taskId}/close"),
    policy(
        "A40",
        "GET",
        "/teacher/tasks/{taskId}/collection",
        query="page pageSize classId answerStatus gradingStatus keyword",
    ),
)


def find_policy(method, path):
    return next(
        (item for item in POLICIES if item.method == method and item.pattern.fullmatch(path)), None
    )
