"""Explicit, credential-free local maintenance import of the reviewed v2 package.

Default execution is a read-only plan. --apply requires an explicit teacher and
a private receipt path. This is not a login bypass exposed by the HTTP service;
it uses the existing restricted application database account on this machine.
"""

from __future__ import annotations

import argparse
import copy
import json
import logging
import os
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings
from app.db import Database
from app.modules.media import repository as media_repository
from app.modules.media import storage
from app.modules.media.images import inspect_image, original_name
from app.modules.media.service import confirmed_abort
from app.modules.question_imports.legacy import QuestionCreateRequest
from app.modules.questions import repository as question_repository
from app.modules.questions.content import to_database, to_public, validate_content
from app.modules.questions.service import authorize_references
from verify_package import local_path, sha, verify

DEFAULT_PACKAGE = ROOT / "import-packages/grade5-science-a3-independent-v2"


class LocalImportError(RuntimeError):
    def __init__(self, code, message, *, outcome="not_applied", failure_type=None):
        self.code = code
        self.outcome = outcome
        self.failure_type = failure_type
        super().__init__(message)

    def public(self):
        return {
            "code": self.code,
            "message": str(self),
            "outcome": self.outcome,
            **({"failureType": self.failure_type} if self.failure_type else {}),
        }


@dataclass(frozen=True)
class MediaItem:
    asset_path: str
    media_id: UUID
    mime_type: str
    extension: str
    name: str
    storage_key: str
    sha256: str
    data: bytes = field(repr=False)


@dataclass(frozen=True)
class QuestionItem:
    import_key: str
    source_number: int
    question_id: UUID
    model: QuestionCreateRequest = field(repr=False)


@dataclass(frozen=True)
class ImportPlan:
    teacher: dict
    batch_id: UUID
    question_sha256: str
    manifest_sha256: str
    media: tuple[MediaItem, ...]
    questions: tuple[QuestionItem, ...]

    def result(self, status="planned", *, new_questions=0, new_media=0):
        return {
            "status": status,
            "teacher": {
                "id": str(self.teacher["id"]),
                "loginName": self.teacher["login_name"],
                "name": self.teacher["name"],
            },
            "batchId": str(self.batch_id),
            "questionDataSha256": self.question_sha256,
            "manifestSha256": self.manifest_sha256,
            "questionCount": len(self.questions),
            "mediaCount": len(self.media),
            "newQuestionCount": new_questions,
            "newMediaCount": new_media,
            "questions": [
                {
                    "importKey": item.import_key,
                    "sourceNumber": item.source_number,
                    "questionId": str(item.question_id),
                }
                for item in self.questions
            ],
            "media": [
                {
                    "assetPath": item.asset_path,
                    "mediaId": str(item.media_id),
                    "sha256": item.sha256,
                    "bytes": len(item.data),
                    "mimeType": item.mime_type,
                    "storageKey": item.storage_key,
                }
                for item in self.media
            ],
        }


def _teacher(record):
    if not record or record["role"] != "teacher" or record["status"] != "active":
        raise LocalImportError(
            "TEACHER_UNAVAILABLE", "必须指定现有且正常启用的教师账号"
        )
    return dict(record)


def lookup_teacher(conn, login, *, lock=False, expected_id=None):
    record = conn.execute(
        "SELECT id,name,login_name,role,status FROM public.users WHERE lower(login_name)=lower(%s)"
        + (" FOR UPDATE" if lock else ""),
        (login,),
    ).fetchone()
    result = _teacher(record)
    if expected_id is not None and result["id"] != expected_id:
        raise LocalImportError(
            "TEACHER_UNAVAILABLE", "目标教师发生变化，停止导入并重新核对"
        )
    return result


def plan_import(package_dir, teacher, *, source_root=None):
    """Verify immutable package bytes and prepare deterministic IDs without writes."""
    _teacher(teacher)
    package_dir = Path(package_dir).expanduser().resolve()
    try:
        if not __debug__:
            raise ValueError("Offline verification assertions must remain enabled")
        before = {
            name: (package_dir / name).read_bytes()
            for name in ("questions.json", "manifest.json")
        }
        verification = verify(package_dir, Path(source_root) if source_root else None)
        if any(
            (package_dir / name).read_bytes() != data for name, data in before.items()
        ):
            raise ValueError("Package changed during verification")
        question_sha, manifest_sha = (
            sha(before["questions.json"]),
            sha(before["manifest.json"]),
        )
        if (
            verification["questionDataSha256"] != question_sha
            or verification["manifestSha256"] != manifest_sha
        ):
            raise ValueError("Verification hashes differ from planned input")
        package, manifest = (
            json.loads(before["questions.json"]),
            json.loads(before["manifest.json"]),
        )
        if (
            manifest.get("kind") != "independent-selection"
            or package["questionCount"] != 37
            or package["fullScore"] != 74
        ):
            raise ValueError("Only the reviewed independent v2 selection is accepted")
        teacher = {**teacher, "id": UUID(str(teacher["id"]))}
        batch_id = uuid5(
            NAMESPACE_URL,
            f"qingjuan:local-exam-import:v1:{teacher['id']}:{question_sha}:{manifest_sha}",
        )
        references = {
            block["assetPath"]
            for question in package["questions"]
            for content in [question["request"]["content"]]
            for group in [content["stem"], *(o["content"] for o in content["options"])]
            for block in group
            if block["type"] == "image"
        }
        records = {asset["path"]: asset for asset in manifest["assets"]}
        if len(references) != 40 or any(
            records[path]["usage"] != "question" for path in references
        ):
            raise ValueError(
                "The approved batch must contain exactly forty referenced images"
            )
        media = []
        for path in sorted(references):
            data = local_path(package_dir, path).read_bytes()
            if (
                sha(data) != records[path]["sha256"]
                or len(data) != records[path]["bytes"]
            ):
                raise ValueError("Image changed after verification")
            mime, extension = inspect_image(data)
            media_id = uuid5(batch_id, "asset:" + path)
            media.append(
                MediaItem(
                    path,
                    media_id,
                    mime,
                    extension,
                    original_name(Path(path).name),
                    f"{media_id.hex[:2]}/{media_id}.{extension}",
                    sha(data),
                    data,
                )
            )
        media_by_path = {item.asset_path: item for item in media}
        questions = []
        for question in package["questions"]:
            request = copy.deepcopy(question["request"])
            content = request["content"]
            for group in [content["stem"], *(o["content"] for o in content["options"])]:
                for block in group:
                    if block["type"] == "image":
                        block["mediaId"] = str(
                            media_by_path[block.pop("assetPath")].media_id
                        )
            model = QuestionCreateRequest.model_validate(request)
            validate_content(model.content.model_dump(mode="json"))
            questions.append(
                QuestionItem(
                    question["importKey"],
                    question["sourceNumber"],
                    uuid5(batch_id, "question:" + question["importKey"]),
                    model,
                )
            )
        return ImportPlan(
            teacher,
            batch_id,
            question_sha,
            manifest_sha,
            tuple(media),
            tuple(questions),
        )
    except LocalImportError:
        raise
    except Exception as failure:  # noqa: BLE001 -- redact all dependency and payload failures
        raise LocalImportError(
            "PACKAGE_INVALID",
            "导入包或题目图片未通过完整校验，未执行写入",
            failure_type=type(failure).__name__,
        ) from None


def _read_file(media_root, item, *, required):
    try:
        data = storage.read_original(media_root, item.storage_key, len(item.data))
    except FileNotFoundError:
        if not required:
            return False
        raise LocalImportError(
            "FILE_CONFLICT", "既有媒体元数据对应文件缺失，停止并核对"
        ) from None
    except (OSError, ValueError):
        raise LocalImportError(
            "FILE_CONFLICT", "既有确定性图片路径不可安全读取，停止并核对"
        ) from None
    if data != item.data:
        raise LocalImportError(
            "FILE_CONFLICT", "既有确定性图片路径的字节不匹配，绝不覆盖"
        )
    return True


def store_or_reuse_file(media_root, item):
    """An existing deterministic file is reusable only after exact-byte comparison."""
    if _read_file(media_root, item, required=False):
        return False
    try:
        key = storage.store_original(
            media_root, item.media_id, item.extension, item.data
        )
    except FileExistsError:
        _read_file(media_root, item, required=True)
        return False
    if key != item.storage_key:
        raise LocalImportError("FILE_CONFLICT", "图片服务生成的位置与导入计划不一致")
    return True


def check_existing(conn, media_root, plan, *, lock):
    suffix = " FOR UPDATE" if lock else ""
    media = conn.execute(
        "SELECT * FROM public.media_files WHERE id=ANY(%s) ORDER BY id" + suffix,
        ([item.media_id for item in plan.media],),
    ).fetchall()
    questions = conn.execute(
        "SELECT * FROM public.questions WHERE id=ANY(%s) ORDER BY id" + suffix,
        ([item.question_id for item in plan.questions],),
    ).fetchall()
    if not media and not questions:
        # Detect collisions before creating any new file or inserting any row.
        for item in plan.media:
            _read_file(media_root, item, required=False)
        return "empty"
    if len(media) != len(plan.media) or len(questions) != len(plan.questions):
        raise LocalImportError(
            "IMPORT_PARTIAL", "本批次只存在部分编号，停止导入并人工核对，不自动补写"
        )
    media_by_id = {row["id"]: row for row in media}
    questions_by_id = {row["id"]: row for row in questions}
    for item in plan.media:
        row = media_by_id[item.media_id]
        if (
            row["uploaded_by"] != plan.teacher["id"]
            or row["original_name"] != item.name
            or row["storage_key"] != item.storage_key
            or row["mime_type"] != item.mime_type
            or row["size_bytes"] != len(item.data)
        ):
            raise LocalImportError(
                "IMPORT_CONFLICT", "本批次既有媒体的归属或内容不匹配，停止核对"
            )
        _read_file(media_root, item, required=True)
    for item in plan.questions:
        row = questions_by_id[item.question_id]
        if (
            row["created_by"] != plan.teacher["id"]
            or row["default_score"] != item.model.defaultScore
            or {key: value for key, value in to_public(row).items()
                if key in item.model.content.__class__.model_fields}
            != item.model.content.model_dump(mode="json")
        ):
            raise LocalImportError(
                "IMPORT_CONFLICT", "本批次既有题目已变化或归属不匹配，绝不覆盖"
            )
    return "complete"


def _has_explanation_column(conn):
    return (
        conn.execute(
            """SELECT 1 FROM information_schema.columns
            WHERE table_schema='public' AND table_name='questions' AND column_name='explanation'"""
        ).fetchone()
        is not None
    )


def insert_question(conn, item, teacher_id):
    """Parameterized insertion with a predetermined ID; intentionally never UPDATE.

    content_values always yields explanation between rubric and knowledge_tags.
    Migration 013 adds that column with default ''. This tool still reproduces a
    pre-013 import, so the historical column list is used until the column exists.
    """
    content = item.model.content.model_dump(mode="json")
    authorize_references(conn, teacher_id, content)
    values = question_repository.content_values(to_database(content))
    if _has_explanation_column(conn):
        statement = """INSERT INTO public.questions(id,question_type,subject,stem,options,blank_count,
        reference_answer,rubric,explanation,knowledge_tags,default_score,created_by)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id"""
        parameters = (item.question_id, *values, item.model.defaultScore, teacher_id)
    else:
        statement = """INSERT INTO public.questions(id,question_type,subject,stem,options,blank_count,
        reference_answer,rubric,knowledge_tags,default_score,created_by)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id"""
        parameters = (
            item.question_id,
            *values[:7],
            values[8],
            item.model.defaultScore,
            teacher_id,
        )
    return conn.execute(statement, parameters).fetchone()


def atomic_report(path, report):
    path = Path(path).expanduser()
    if path.suffix != ".json" or path.is_symlink():
        raise LocalImportError(
            "REPORT_INVALID", "导入记录须为独立的JSON文件，不能使用符号链接"
        )
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        descriptor, temporary = tempfile.mkstemp(
            prefix=".import-receipt-", suffix=".tmp", dir=path.parent
        )
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            os.fchmod(handle.fileno(), 0o600)
            json.dump(report, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        if path.is_symlink():
            raise OSError("Receipt path became a symbolic link")
        os.replace(temporary, path)
        temporary = None
        descriptor = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    except Exception as failure:  # noqa: BLE001 -- redact all dependency and payload failures
        raise LocalImportError(
            "REPORT_UNAVAILABLE",
            "无法安全保存导入映射记录",
            failure_type=type(failure).__name__,
        ) from None
    finally:
        if temporary is not None:
            try:
                os.unlink(temporary)
            except OSError:
                pass


def _publish(report, result, *, print_if_absent=False):
    if report is not None:
        atomic_report(report, result)
    elif print_if_absent:
        print(
            json.dumps(
                {"phase": "before_database_write", **result}, ensure_ascii=False
            ),
            flush=True,
        )


def run_import(
    db,
    media_root,
    package_dir,
    teacher_login,
    *,
    apply=False,
    report=None,
    source_root=None,
):
    """Plan or apply one atomic batch using a caller-owned restricted Database."""
    package_dir, media_root = Path(package_dir).resolve(), Path(media_root).resolve()
    if (
        not isinstance(teacher_login, str)
        or not teacher_login
        or teacher_login != teacher_login.strip()
    ):
        raise LocalImportError("TEACHER_UNAVAILABLE", "必须显式提供目标教师登录名")
    if report is not None:
        target = Path(report).expanduser().resolve()
        if target.is_relative_to(package_dir) or target.is_relative_to(media_root):
            raise LocalImportError(
                "REPORT_INVALID", "导入记录不能写入预览包或私有图片目录"
            )
    try:
        with db.transaction() as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            teacher = lookup_teacher(conn, teacher_login)
    except LocalImportError:
        raise
    except Exception as failure:  # noqa: BLE001 -- redact all dependency and payload failures
        raise LocalImportError(
            "DATABASE_UNAVAILABLE",
            "无法读取目标教师，未执行导入",
            failure_type=type(failure).__name__,
        ) from None
    plan = plan_import(package_dir, teacher, source_root=source_root)
    planned = plan.result()
    # Persist all deterministic identifiers before the first file or business row write.
    _publish(report, planned, print_if_absent=apply)
    lock_key = int.from_bytes(plan.batch_id.bytes[:8], "big", signed=True)
    body_finished, writes_started = False, False
    try:
        with db.transaction() as conn:
            if not apply:
                conn.execute("SET TRANSACTION READ ONLY")
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (lock_key,))
            lookup_teacher(
                conn, teacher_login, lock=apply, expected_id=plan.teacher["id"]
            )
            existing = check_existing(conn, media_root, plan, lock=apply)
            if existing == "complete":
                result = plan.result("already_imported")
            elif not apply:
                result = planned
            else:
                for item in plan.media:
                    writes_started = True
                    store_or_reuse_file(media_root, item)
                    media_repository.insert_media(
                        conn,
                        {
                            "id": item.media_id,
                            "original_name": item.name,
                            "storage_key": item.storage_key,
                            "mime_type": item.mime_type,
                            "size_bytes": len(item.data),
                            "uploaded_by": plan.teacher["id"],
                        },
                    )
                for item in plan.questions:
                    insert_question(conn, item, plan.teacher["id"])
                result = plan.result(
                    "imported",
                    new_questions=len(plan.questions),
                    new_media=len(plan.media),
                )
                # Nothing below this marker modifies the transaction. Its exit commits.
                body_finished = True
    except Exception as failure:  # noqa: BLE001 -- redact all dependency and payload failures
        if isinstance(failure, LocalImportError):
            error = failure
        elif body_finished and not confirmed_abort(failure):
            error = LocalImportError(
                "COMMIT_UNKNOWN",
                "数据库提交结果未知；图片和编号记录已保留，请先核对，不自动重试",
                outcome="unknown",
                failure_type=type(failure).__name__,
            )
        elif writes_started:
            error = LocalImportError(
                "TRANSACTION_ABORTED",
                "整批数据库写入已回滚；图片保守保留，下次显式操作先核对后复用",
                outcome="rolled_back",
                failure_type=type(failure).__name__,
            )
        else:
            error = LocalImportError(
                "DATABASE_UNAVAILABLE",
                "无法完成批次核对，未执行业务写入",
                failure_type=type(failure).__name__,
            )
        failed = {**planned, "status": "needs_review", "error": error.public()}
        try:
            _publish(report, failed)
        except LocalImportError:
            pass  # Preserve the original safe error and the earlier planned receipt.
        raise error from None
    try:
        _publish(report, result)
    except LocalImportError:
        # A report failure after confirmed COMMIT must never masquerade as rollback.
        result["reportWarning"] = (
            "数据库结果已确认，但导入记录未能更新；请按计划编号核对，勿重复创建"
        )
    return result


def report_location(value):
    path = Path(value).expanduser()
    private = ROOT / ".local-imports"
    if path.is_symlink() or not path.resolve().is_relative_to(private.resolve()):
        raise LocalImportError(
            "REPORT_INVALID", "--report必须明确指向项目.local-imports目录内的JSON记录"
        )
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", nargs="?", type=Path, default=DEFAULT_PACKAGE)
    parser.add_argument("--teacher-login", required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--source-root", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    database = None
    try:
        if args.apply and args.report is None:
            raise LocalImportError(
                "REPORT_INVALID",
                "实际导入须显式指定--report .local-imports/下的JSON记录",
            )
        report = report_location(args.report) if args.report is not None else None
        logging.getLogger("psycopg.pool").setLevel(logging.CRITICAL)
        settings = Settings.from_env()
        database = Database(settings)
        database.pool.open(wait=True)
        result = run_import(
            database,
            settings.media_root,
            args.package,
            args.teacher_login,
            apply=args.apply,
            report=report,
            source_root=args.source_root,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except LocalImportError as failure:
        print(
            json.dumps(
                {"status": "needs_review", "error": failure.public()},
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        return 1
    except Exception as failure:  # noqa: BLE001 -- redact all dependency and payload failures
        print(
            json.dumps(
                {
                    "status": "needs_review",
                    "error": {
                        "code": "LOCAL_IMPORT_FAILED",
                        "message": "本机导入无法完成，请核对环境及计划记录",
                        "failureType": type(failure).__name__,
                    },
                },
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        return 1
    finally:
        if database is not None:
            database.pool.close()


if __name__ == "__main__":
    raise SystemExit(main())
