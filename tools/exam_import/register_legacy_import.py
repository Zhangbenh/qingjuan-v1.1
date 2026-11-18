"""Register a verified historical 37-question import; never create/update questions or media."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings
from app.db import Database
from app.modules.question_imports import repository
from app.modules.question_imports.package import parse_package
from app.modules.question_imports.service import receipt_result
from build_upload_package import from_reviewed_legacy
from import_local import (
    DEFAULT_PACKAGE,
    LocalImportError,
    check_existing,
    lookup_teacher,
    plan_import,
)


def register(
    conn,
    media_root,
    reviewed_source,
    trusted_receipt,
    package,
    teacher_login,
    *,
    apply=False,
):
    teacher = lookup_teacher(conn, teacher_login, lock=apply)
    plan = plan_import(reviewed_source, teacher)
    trusted = json.loads(Path(trusted_receipt).read_text())
    if trusted != plan.result("imported", new_questions=37, new_media=40):
        raise LocalImportError(
            "RECEIPT_MISMATCH", "可信本机回执与原始批次不一致，停止登记"
        )
    document, assets = from_reviewed_legacy(reviewed_source, str(plan.batch_id))
    expected_questions = [
        (item["importKey"], item.get("sourceNumber"), item["request"])
        for item in document["questions"]
    ]
    actual_questions = [
        (item.import_key, item.source_number, item.request)
        for item in package.questions
    ]
    if (
        package.package_id != plan.batch_id
        or actual_questions != expected_questions
        or set(package.media) != set(assets)
        or any(
            item.path.read_bytes() != assets[path]
            for path, item in package.media.items()
        )
    ):
        raise LocalImportError(
            "PACKAGE_MISMATCH", "标准ZIP与可信37题/40图不一致，停止登记"
        )
    result_json = {
        "questionCount": 37,
        "mediaCount": 40,
        "items": [
            {
                "importKey": item.import_key,
                "sourceNumber": str(item.source_number),
                "questionId": str(item.question_id),
            }
            for item in plan.questions
        ],
    }
    existing = repository.find_receipt(conn, teacher["id"], package.package_id)
    if existing is not None:
        if (
            existing["content_hash"] != package.content_hash
            or existing["result_json"] != result_json
        ):
            raise LocalImportError(
                "RECEIPT_CONFLICT", "数据库已存在不匹配回执，停止登记"
            )
        # Already registered: later teacher edits must not invalidate an immutable success receipt.
        return {
            "registered": True,
            "inserted": False,
            "receipt": receipt_result(existing),
        }
    if check_existing(conn, media_root, plan, lock=apply) != "complete":
        raise LocalImportError(
            "INCOMPLETE_IMPORT", "必须先存在完整37题/40图，本命令不会导题"
        )
    if not apply:
        return {
            "registered": False,
            "inserted": False,
            "verifiedQuestions": 37,
            "verifiedMedia": 40,
            "packageId": str(plan.batch_id),
            "contentHash": package.content_hash,
        }
    row = repository.insert_receipt(
        conn,
        uuid4(),
        teacher["id"],
        package.package_id,
        package.content_hash,
        result_json,
    )
    return {
        "registered": True,
        "inserted": True,
        "receipt": receipt_result(row),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--teacher", required=True)
    parser.add_argument("--zip", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--source", type=Path, default=DEFAULT_PACKAGE)
    parser.add_argument(
        "--apply", action="store_true", help="Only insert the verified success receipt"
    )
    args = parser.parse_args()
    settings = Settings.from_env()
    db = Database(settings)
    db.pool.open(wait=True)
    try:
        with (
            args.zip.open("rb") as source,
            parse_package(source) as package,
            db.transaction() as conn,
        ):
            result = register(
                conn,
                settings.media_root,
                args.source,
                args.receipt,
                package,
                args.teacher,
                apply=args.apply,
            )
        # Print after commit only, never print credentials or private storage keys.
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except Exception as failure:  # noqa: BLE001 -- CLI redacts payload, credentials and SQL failures
        print(
            json.dumps(
                {
                    "status": "stopped",
                    "code": getattr(failure, "code", "REGISTRATION_FAILED"),
                    "message": "登记未确认完成，请核对后用同一原包重试；未重导题目。",
                },
                ensure_ascii=False,
            )
        )
        raise SystemExit(1) from None
    finally:
        db.pool.close()


if __name__ == "__main__":
    main()
