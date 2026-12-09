"""Read-only question-bank reports. Callers must pass a read-only transaction."""

import csv
import hashlib
import os
from pathlib import Path
from uuid import UUID

from ..errors import ApiError
from ..modules.auth.service import timestamp
from ..modules.knowledge import repository as knowledge
from ..modules.question_import_jobs.catalog import book
from ..modules.question_import_jobs.package import parse_v3, validate_v3

# validate_v3 derives media ids from a teacher id. This command does not insert
# media, so the id is a fixed sentinel and must not be treated as a stored id.
VALIDATION_TEACHER_ID = UUID(int=0)

QUESTION_STATUSES = ("draft", "active", "archived")
NODE_TYPES = ("book", "unit", "lesson", "point")
NODE_STATUSES = ("active", "inactive")
FINGERPRINT_QUERIES = {
    "questions": "SELECT md5(to_jsonb(t)::text) AS digest FROM public.questions t ORDER BY t.id",
    "knowledgeNodes": (
        "SELECT md5(to_jsonb(t)::text) AS digest FROM public.knowledge_nodes t ORDER BY t.id"
    ),
    "links": (
        "SELECT md5(to_jsonb(t)::text) AS digest "
        "FROM public.question_knowledge_links t ORDER BY t.question_id, t.point_id"
    ),
}
REVIEW_COLUMNS = (
    "jobId",
    "bookId",
    "rowType",
    "importKey",
    "sourceNumber",
    "questionId",
    "questionStatus",
    "itemStatus",
    "questionType",
    "subject",
    "stemText",
    "currentPointIds",
    "suggestionPointIds",
    "suggestionPaths",
    "suggestionReasons",
    "suggestionEvidence",
    "suggestionAutoFill",
    "warnings",
    "errorCode",
    "errorMessage",
    "stale",
    "pointId",
    "pointPath",
    "pointName",
    "pointStatus",
    "contentScope",
    "description",
    "selectable",
    "updatedAt",
)


def _fingerprint(conn, sql):
    rows = conn.execute(sql).fetchall()
    payload = "\n".join(row["digest"] for row in rows).encode()
    return hashlib.sha256(payload).hexdigest()


def combine_fingerprints(parts):
    payload = "\n".join(
        f"{name}:{parts[name]}" for name in ("questions", "knowledgeNodes", "links")
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def baseline_report(conn):
    questions = dict.fromkeys(QUESTION_STATUSES, 0)
    for row in conn.execute("SELECT status, count(*) AS n FROM public.questions GROUP BY status"):
        if row["status"] in questions:
            questions[row["status"]] = row["n"]
    questions["total"] = sum(questions[status] for status in QUESTION_STATUSES)
    nodes = {kind: dict.fromkeys(NODE_STATUSES, 0) for kind in NODE_TYPES}
    grouped = conn.execute(
        "SELECT node_type, status, count(*) AS n FROM public.knowledge_nodes GROUP BY node_type, status"
    )
    for row in grouped:
        if row["node_type"] in nodes and row["status"] in nodes[row["node_type"]]:
            nodes[row["node_type"]][row["status"]] = row["n"]
    points = dict(nodes["point"])
    points["total"] = points["active"] + points["inactive"]
    links = conn.execute("SELECT count(*) AS n FROM public.question_knowledge_links").fetchone()[
        "n"
    ]
    parts = {name: _fingerprint(conn, sql) for name, sql in FINGERPRINT_QUERIES.items()}
    return {
        "ok": True,
        "questions": questions,
        "knowledgeNodes": nodes,
        "knowledgePoints": points,
        "links": links,
        "fingerprints": {**parts, "library": combine_fingerprints(parts)},
    }


def _book_public(row):
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "subject": row["subject"],
        "publisher": row["publisher"],
        "edition": row["edition"],
        "gradeLevel": row["grade_level"],
        "volume": row["volume"],
        "status": row["status"],
    }


def _failure(code, message, **extra):
    report = {"ok": False, "code": code, "message": message}
    report.update(extra)
    return report


def validate_package_file(conn, path, book_id):
    try:
        selected = book(conn, book_id)
    except ApiError as failure:
        return _failure(failure.code, failure.message)
    package_path = Path(path)
    if not package_path.is_file():
        return _failure("PACKAGE_FILE_UNREADABLE", "导入包文件不存在或无法读取")
    try:
        with package_path.open("rb") as handle, parse_v3(handle) as package:
            try:
                validate_v3(package, VALIDATION_TEACHER_ID, selected["subject"])
            except ApiError as failure:
                return _failure(
                    failure.code,
                    failure.message,
                    fieldErrors=failure.fields or [],
                    packageId=str(package.package_id),
                    book=_book_public(selected),
                )
            return {
                "ok": True,
                "packageId": str(package.package_id),
                "version": package.version,
                "contentHash": package.content_hash,
                "questionCount": len(package.questions),
                "mediaCount": len(package.media),
                "importKeys": [item.import_key for item in package.questions],
                "book": _book_public(selected),
                "mediaIdsPersisted": False,
            }
    except ApiError as failure:
        return _failure(
            failure.code,
            failure.message,
            fieldErrors=failure.fields or [],
            book=_book_public(selected),
        )


def _when(value):
    return None if value is None else timestamp(value)


def _error_brief(value):
    if not isinstance(value, dict):
        return None
    code, message = value.get("code"), value.get("message")
    if not isinstance(code, str) and not isinstance(message, str):
        return None
    return {
        "code": code if isinstance(code, str) else "",
        "message": message if isinstance(message, str) else "",
    }


def match_status_report(conn, job_id):
    job = conn.execute(
        """SELECT j.id, j.teacher_id, j.package_id, j.book_id, j.content_hash, j.status,
                  j.run_id, j.run_kind, j.attempt_count, j.lease_until, j.error_json,
                  j.started_at, j.finished_at, u.name AS teacher_name,
                  b.name AS book_name, b.subject, b.publisher, b.edition, b.grade_level,
                  b.volume, b.status AS book_status
           FROM public.question_import_jobs j
           JOIN public.users u ON u.id=j.teacher_id
           JOIN public.knowledge_nodes b ON b.id=j.book_id
           WHERE j.id=%s""",
        (job_id,),
    ).fetchone()
    if job is None:
        return None
    items = conn.execute(
        """SELECT i.import_key, i.source_number, i.question_id, i.status, i.error_json,
                  i.attempt_count, q.status AS question_status
           FROM public.question_import_items i
           LEFT JOIN public.questions q ON q.id=i.question_id
           WHERE i.job_id=%s ORDER BY i.created_at, i.id""",
        (job_id,),
    ).fetchall()
    counts = {
        "items": len(items),
        "queued": 0,
        "running": 0,
        "matched": 0,
        "failed": 0,
        "discarded": 0,
        "confirmed": 0,
        "draftQuestions": 0,
        "activeQuestions": 0,
        "archivedQuestions": 0,
    }
    failures, pending = [], []
    for item in items:
        if item["status"] in counts:
            counts[item["status"]] += 1
        question_status = item["question_status"]
        if question_status == "draft":
            counts["draftQuestions"] += 1
        elif question_status == "active":
            counts["activeQuestions"] += 1
        elif question_status == "archived":
            counts["archivedQuestions"] += 1
        brief = {
            "importKey": item["import_key"],
            "sourceNumber": item["source_number"],
            "questionId": None if item["question_id"] is None else str(item["question_id"]),
            "questionStatus": question_status,
            "attemptCount": item["attempt_count"],
        }
        if item["status"] == "failed":
            failures.append({**brief, "error": _error_brief(item["error_json"])})
        elif item["status"] in {"queued", "running"}:
            pending.append({**brief, "status": item["status"]})
    return {
        "ok": True,
        "jobId": str(job["id"]),
        "status": job["status"],
        "packageId": str(job["package_id"]),
        "contentHash": job["content_hash"],
        "teacherId": str(job["teacher_id"]),
        "teacherName": job["teacher_name"],
        "book": {
            "id": str(job["book_id"]),
            "name": job["book_name"],
            "subject": job["subject"],
            "publisher": job["publisher"],
            "edition": job["edition"],
            "gradeLevel": job["grade_level"],
            "volume": job["volume"],
            "status": job["book_status"],
        },
        "runId": str(job["run_id"]),
        "runKind": job["run_kind"],
        "attemptCount": job["attempt_count"],
        "leaseUntil": _when(job["lease_until"]),
        "startedAt": _when(job["started_at"]),
        "finishedAt": _when(job["finished_at"]),
        "error": _error_brief(job["error_json"]),
        "counts": counts,
        "failures": failures,
        "pending": pending,
    }


def _stem_text(stem):
    if not isinstance(stem, list):
        return ""
    parts = []
    for block in stem:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text":
            parts.append(str(block.get("text") or ""))
        elif block.get("type") == "image":
            parts.append("[图片]")
    return "\n".join(parts)


def _joined(values, separator):
    return separator.join(str(value) for value in values if value is not None and str(value) != "")


def points_under_book(conn, book_id):
    rows = knowledge.all_nodes(conn)
    nodes = {row["id"]: row for row in rows}
    found = []
    for row in rows:
        if row["node_type"] != "point":
            continue
        path, current, selectable = [], row, True
        while current is not None:
            path.insert(0, current["name"])
            selectable = selectable and current["status"] == "active"
            if current["parent_id"] is None:
                break
            current = nodes.get(current["parent_id"])
        if current is None or current["id"] != book_id:
            continue
        found.append(
            {
                "id": row["id"],
                "name": row["name"],
                "status": row["status"],
                "contentScope": row["content_scope"] or "",
                "description": row["description"] or "",
                "path": path,
                "selectable": selectable,
            }
        )
    found.sort(key=lambda item: (item["path"], str(item["id"])))
    return found


def _blank(job_id, book_id):
    row = dict.fromkeys(REVIEW_COLUMNS, "")
    row["jobId"] = str(job_id)
    row["bookId"] = str(book_id)
    return row


def review_rows(conn, job_id):
    job = conn.execute(
        "SELECT id, book_id FROM public.question_import_jobs WHERE id=%s", (job_id,)
    ).fetchone()
    if job is None:
        return None
    items = conn.execute(
        """SELECT i.import_key, i.source_number, i.question_id, i.status, i.suggestions_json,
                  i.warnings_json, i.error_json, i.based_on_updated_at,
                  q.status AS question_status, q.updated_at AS question_updated_at,
                  q.question_type, q.subject, q.stem
           FROM public.question_import_items i
           LEFT JOIN public.questions q ON q.id=i.question_id
           WHERE i.job_id=%s ORDER BY i.created_at, i.id""",
        (job_id,),
    ).fetchall()
    question_ids = [item["question_id"] for item in items if item["question_id"] is not None]
    linked = {key: [] for key in question_ids}
    if question_ids:
        for link in conn.execute(
            """SELECT question_id, point_id FROM public.question_knowledge_links
               WHERE question_id=ANY(%s) ORDER BY question_id, point_id""",
            (question_ids,),
        ):
            linked[link["question_id"]].append(str(link["point_id"]))
    rows = []
    for item in items:
        row = _blank(job["id"], job["book_id"])
        suggestions = item["suggestions_json"] if isinstance(item["suggestions_json"], list) else []
        warnings = item["warnings_json"] if isinstance(item["warnings_json"], list) else []
        error = _error_brief(item["error_json"]) or {"code": "", "message": ""}
        paths, reasons, evidence, auto_fill, point_ids = [], [], [], [], []
        for suggestion in suggestions:
            if not isinstance(suggestion, dict):
                continue
            point_ids.append(str(suggestion.get("knowledgePointId") or ""))
            path = suggestion.get("path")
            paths.append(" / ".join(path) if isinstance(path, list) else "")
            reasons.append(str(suggestion.get("reason") or ""))
            evidence.append(str(suggestion.get("evidence") or ""))
            eligible = suggestion.get("autoFillEligible")
            auto_fill.append("true" if eligible is True else "false" if eligible is False else "")
        if (
            item["question_id"] is None
            or item["based_on_updated_at"] is None
            or item["question_updated_at"] is None
        ):
            stale = ""
        else:
            stale = (
                "true" if item["based_on_updated_at"] != item["question_updated_at"] else "false"
            )
        row.update(
            rowType="item",
            importKey=item["import_key"],
            sourceNumber=item["source_number"] or "",
            questionId="" if item["question_id"] is None else str(item["question_id"]),
            questionStatus=item["question_status"] or "",
            itemStatus=item["status"],
            questionType=item["question_type"] or "",
            subject=item["subject"] or "",
            stemText=_stem_text(item["stem"]),
            currentPointIds=";".join(linked.get(item["question_id"], [])),
            suggestionPointIds=_joined(point_ids, " | "),
            suggestionPaths=_joined(paths, " | "),
            suggestionReasons=_joined(reasons, " | "),
            suggestionEvidence=_joined(evidence, " | "),
            suggestionAutoFill=_joined(auto_fill, " | "),
            warnings=_joined((str(value) for value in warnings), " | "),
            errorCode=error["code"],
            errorMessage=error["message"],
            stale=stale,
            updatedAt=""
            if item["question_updated_at"] is None
            else timestamp(item["question_updated_at"]),
        )
        rows.append(row)
    for point in points_under_book(conn, job["book_id"]):
        row = _blank(job["id"], job["book_id"])
        row.update(
            rowType="candidate",
            pointId=str(point["id"]),
            pointPath=" / ".join(point["path"]),
            pointName=point["name"],
            pointStatus=point["status"],
            contentScope=point["contentScope"],
            description=point["description"],
            selectable="true" if point["selectable"] else "false",
        )
        rows.append(row)
    return rows


def csv_text(value):
    text = "" if value is None else str(value)
    if text[:1] in {"=", "+", "-", "@", "\t", "\r"}:
        return "'" + text
    return text


def write_review(path, rows):
    destination = Path(path)
    if destination.exists():
        raise FileExistsError(destination)
    if not destination.parent.is_dir():
        raise FileNotFoundError(destination)
    temporary = destination.with_name(f".{destination.name}.{os.getpid()}.tmp")
    written = False
    try:
        with temporary.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=REVIEW_COLUMNS, lineterminator="\n")
            writer.writeheader()
            for row in rows:
                writer.writerow({key: csv_text(row.get(key, "")) for key in REVIEW_COLUMNS})
        os.replace(temporary, destination)
        written = True
    finally:
        if not written:
            temporary.unlink(missing_ok=True)
