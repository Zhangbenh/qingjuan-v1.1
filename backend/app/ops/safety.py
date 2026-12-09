"""Backup gate, fingerprint guard, and on-disk audit for operator writes.

These helpers do not insert or update question-bank tables. Apply commands
write only the rollback list and the audit log, both under a directory the
operator names. Database writes stay inside the application services.
"""

import hashlib
import json
import os
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg

from ..modules.auth.service import timestamp

BACKUP_MAX_AGE = timedelta(hours=12)
BACKUP_FUTURE_SKEW = timedelta(minutes=5)
_SHA256 = re.compile(r"[0-9a-f]{64}")
_SECRET_KEY = re.compile(r"password|passwd|secret|token_hash|csrf", re.IGNORECASE)
_DIGEST_TABLES = {"public.questions": "id", "public.knowledge_nodes": "id"}


class OpsRefusal(Exception):
    """A planned write was refused. The message is safe to print."""

    def __init__(self, code, message, **details):
        self.code = code
        self.message = message
        self.details = details
        super().__init__(code)

    def public(self):
        body = {"ok": False, "code": self.code, "message": self.message}
        for key in ("questionIds", "knowledgePointIds", "reason", "status", "currentUpdatedAt"):
            if key in self.details:
                body[key] = self.details[key]
        return body


def parse_time(value, code, message):
    if not isinstance(value, str):
        raise OpsRefusal(code, message)
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise OpsRefusal(code, message) from None
    if parsed.tzinfo is None:
        raise OpsRefusal(code, message)
    return parsed.astimezone(UTC)


def load_backup(path):
    """Read a backup receipt. Refuse when it is missing, stale, or mismatched.

    This does not start a backup. A receipt names either one ``archive`` file
    or both a ``database`` file and a ``media`` file. Each named file must be
    a regular file whose bytes hash to the recorded sha256. Freshness is the
    same 12-hour window for both shapes.
    """
    receipt = Path(path) if path else None
    if receipt is None or not receipt.is_file():
        raise OpsRefusal("BACKUP_REQUIRED", "没有新鲜备份记录，已拒绝提交。")
    try:
        payload = json.loads(receipt.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise OpsRefusal("BACKUP_REQUIRED", "备份记录无法读取，已拒绝提交。") from None
    if not isinstance(payload, dict):
        raise OpsRefusal("BACKUP_REQUIRED", "备份记录无法读取，已拒绝提交。")
    created = parse_time(
        payload.get("createdAt"), "BACKUP_STALE", "备份记录不是12小时内的新鲜备份，已拒绝提交。"
    )
    now = datetime.now(UTC)
    if now - created > BACKUP_MAX_AGE or created - now > BACKUP_FUTURE_SKEW:
        raise OpsRefusal("BACKUP_STALE", "备份记录不是12小时内的新鲜备份，已拒绝提交。")
    backup_id = payload.get("id")
    if (
        not isinstance(backup_id, str)
        or not backup_id.strip()
        or len(backup_id) > 200
        or any(char in backup_id for char in "\r\n")
    ):
        raise OpsRefusal("BACKUP_REQUIRED", "备份记录缺少编号，已拒绝提交。")
    archive = payload.get("archive")
    database = payload.get("database")
    media = payload.get("media")
    if archive is not None and (database is not None or media is not None):
        raise OpsRefusal("BACKUP_MISMATCH", "备份记录不能同时给出归档和分开的数据库、媒体文件。")
    if archive is not None:
        archive_path = _verify_artifact(archive)
        database_path = None
        media_path = None
    else:
        archive_path = None
        database_path = _verify_artifact(database)
        media_path = _verify_artifact(media)
    return {
        "id": backup_id,
        "createdAt": timestamp(created),
        "archivePath": archive_path,
        "databasePath": database_path,
        "mediaPath": media_path,
    }


def _file_sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _verify_artifact(entry):
    if not isinstance(entry, dict):
        raise OpsRefusal("BACKUP_MISMATCH", "备份记录与文件摘要不一致，已拒绝提交。")
    raw_path, digest = entry.get("path"), entry.get("sha256")
    if (
        not isinstance(raw_path, str)
        or not isinstance(digest, str)
        or not _SHA256.fullmatch(digest)
    ):
        raise OpsRefusal("BACKUP_MISMATCH", "备份记录与文件摘要不一致，已拒绝提交。")
    file = Path(raw_path)
    if not file.is_file():
        raise OpsRefusal("BACKUP_MISMATCH", "备份记录与文件摘要不一致，已拒绝提交。")
    if _file_sha256(file) != digest:
        raise OpsRefusal("BACKUP_MISMATCH", "备份记录与文件摘要不一致，已拒绝提交。")
    return str(file)


def remove_proven_media(root, relative_paths):
    """Unlink only relative paths the caller already proved this command created.

    A path that is not a regular file inside the media root is left in place.
    """
    from ..modules.media.storage import InvalidStoragePath, checked_path

    removed = []
    for relative in relative_paths:
        if not isinstance(relative, str):
            continue
        try:
            path = checked_path(root, relative)
        except InvalidStoragePath:
            continue
        if path.is_symlink() or not path.is_file():
            continue
        path.unlink(missing_ok=True)
        removed.append(relative)
    return removed


def require_audit_dir(path):
    if not path:
        raise OpsRefusal("AUDIT_DIR_UNAVAILABLE", "审计目录不存在，未提交。")
    directory = Path(path)
    if not directory.is_dir():
        raise OpsRefusal("AUDIT_DIR_UNAVAILABLE", "审计目录不存在，未提交。")
    return directory


def media_files(root):
    directory = Path(root)
    if not directory.is_dir():
        return set()
    found = set()
    for path in directory.rglob("*"):
        if path.is_file():
            found.add(path.relative_to(directory).as_posix())
    return found


def scrub(value):
    if isinstance(value, dict):
        return {
            str(key): scrub(item) for key, item in value.items() if not _SECRET_KEY.search(str(key))
        }
    if isinstance(value, list):
        return [scrub(item) for item in value]
    if isinstance(value, str | int | bool) or value is None:
        return value
    return str(value)


def _reject_secrets(payload):
    if "password_hash" in payload or "passwordHash" in payload or "postgresql://" in payload:
        raise OpsRefusal("AUDIT_REJECTED", "审计内容含有凭据，已拒绝写入。")


def write_json_file(path, document, *, overwrite):
    if path.exists() and not overwrite:
        raise OpsRefusal("AUDIT_DIR_UNAVAILABLE", "回滚清单已存在，未提交。")
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    payload = json.dumps(scrub(document), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    _reject_secrets(payload)
    written = False
    try:
        with temporary.open("w", encoding="utf-8") as handle:
            handle.write(payload)
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
        written = True
        os.chmod(path, 0o600)
    finally:
        if not written:
            temporary.unlink(missing_ok=True)


def append_jsonl(directory, record):
    path = Path(directory) / "audit.jsonl"
    payload = json.dumps(scrub(record), ensure_ascii=False, sort_keys=True) + "\n"
    _reject_secrets(payload)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(descriptor, payload.encode())
    finally:
        os.close(descriptor)
    os.chmod(path, 0o600)
    return path


def fingerprint(mapping):
    lines = [f"{key}:{mapping[key]}" for key in sorted(mapping, key=str)]
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def _timeout(failure):
    raise OpsRefusal("FINGERPRINT_TIMEOUT", "全库指纹查询超过5秒语句时限，已回滚。") from failure


def _digests(conn, table, ids):
    if table not in _DIGEST_TABLES:
        raise OpsRefusal("FINGERPRINT_TIMEOUT", "全库指纹查询超过5秒语句时限，已回滚。")
    if not ids:
        return {}
    try:
        rows = conn.execute(
            f"SELECT id, md5(to_jsonb(t)::text) AS digest FROM {table} t WHERE id = ANY(%s)",
            (list(ids),),
        ).fetchall()
    except psycopg.errors.QueryCanceled as failure:
        _timeout(failure)
    return {row["id"]: row["digest"] for row in rows}


def snapshot(conn, excluded_question_ids):
    """Digest every question outside the plan, plus every existing knowledge node.

    The plan's drafts are excluded because confirm is expected to change them.
    New rows inserted later are not part of this map.
    """
    excluded = list(excluded_question_ids)
    try:
        if excluded:
            questions = conn.execute(
                """SELECT id, md5(to_jsonb(t)::text) AS digest
                   FROM public.questions t WHERE NOT (id = ANY(%s))""",
                (excluded,),
            ).fetchall()
        else:
            questions = conn.execute(
                "SELECT id, md5(to_jsonb(t)::text) AS digest FROM public.questions t"
            ).fetchall()
        nodes = conn.execute(
            """SELECT id, node_type, md5(to_jsonb(t)::text) AS digest
               FROM public.knowledge_nodes t"""
        ).fetchall()
        protected = [row["id"] for row in questions]
        links = []
        if protected:
            links = conn.execute(
                """SELECT question_id, point_id, md5(to_jsonb(t)::text) AS digest
                   FROM public.question_knowledge_links t WHERE question_id = ANY(%s)""",
                (protected,),
            ).fetchall()
    except psycopg.errors.QueryCanceled as failure:
        _timeout(failure)
    return {
        "questions": {row["id"]: row["digest"] for row in questions},
        "nodes": {row["id"]: row["digest"] for row in nodes},
        "points": {row["id"]: row["digest"] for row in nodes if row["node_type"] == "point"},
        "links": {(row["question_id"], row["point_id"]): row["digest"] for row in links},
    }


def _link_digests(conn, question_ids):
    if not question_ids:
        return {}
    try:
        rows = conn.execute(
            """SELECT question_id, point_id, md5(to_jsonb(t)::text) AS digest
               FROM public.question_knowledge_links t WHERE question_id = ANY(%s)""",
            (list(question_ids),),
        ).fetchall()
    except psycopg.errors.QueryCanceled as failure:
        _timeout(failure)
    return {(row["question_id"], row["point_id"]): row["digest"] for row in rows}


def _changed(before, after, limit=20):
    keys = [key for key, digest in before.items() if after.get(key) != digest]
    return [str(key) for key in keys[:limit]]


def assert_preserved(conn, before):
    """Roll the caller back when a pre-existing active question or point changed.

    Parent catalog nodes and links of questions outside the plan are held to
    the same rule. Inserts are absent from ``before`` and do not trip it.
    """
    questions = _digests(conn, "public.questions", before["questions"])
    nodes = _digests(conn, "public.knowledge_nodes", before["nodes"])
    points = {key: nodes.get(key) for key in before["points"]}
    links = _link_digests(conn, before["questions"])
    extra_links = [key for key in links if key not in before["links"]]
    changed_questions = _changed(before["questions"], questions)
    changed_points = _changed(before["points"], points)
    changed_nodes = _changed(before["nodes"], nodes)
    if (
        changed_questions
        or changed_points
        or changed_nodes
        or extra_links
        or links != before["links"]
    ):
        link_questions = [str(key[0]) for key in extra_links[:20]]
        raise OpsRefusal(
            "PRESERVATION_FAILED",
            "已有可用题或知识点发生变化，已回滚。",
            questionIds=(changed_questions + link_questions)[:20],
            knowledgePointIds=changed_points,
        )
    return {
        "protectedQuestions": {
            "before": fingerprint(before["questions"]),
            "after": fingerprint(questions),
        },
        "knowledgePoints": {
            "before": fingerprint(before["points"]),
            "after": fingerprint(points),
        },
    }


def bank_counts(conn):
    try:
        row = conn.execute(
            """SELECT
             (SELECT count(*) FROM public.questions WHERE status='draft') AS draft,
             (SELECT count(*) FROM public.questions WHERE status='active') AS active,
             (SELECT count(*) FROM public.questions WHERE status='archived') AS archived,
             (SELECT count(*) FROM public.knowledge_nodes WHERE node_type='point') AS points,
             (SELECT count(*) FROM public.question_knowledge_links) AS links"""
        ).fetchone()
    except psycopg.errors.QueryCanceled as failure:
        _timeout(failure)
    return {key: row[key] for key in ("draft", "active", "archived", "points", "links")}
