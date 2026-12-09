"""Operator commands for the question bank.

baseline, pkg validate, match-status and kp-review only read. confirm, kp-add
and import default to a dry-run. Their writes go through the application
services and are loaded from app.ops.apply, which this module does not import
until those commands run.
"""

import argparse
import json
import sys
from pathlib import Path
from uuid import UUID

from ..config import Settings
from ..db import Database
from ..errors import ApiError
from .reports import (
    baseline_report,
    match_status_report,
    review_rows,
    validate_package_file,
    write_review,
)


def _emit(payload):
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))


def _parser():
    parser = argparse.ArgumentParser(prog="qj-ops", description="青卷题库运维")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("baseline", help="各状态题数、知识点数、关联数和全库指纹")
    package = commands.add_parser("pkg", help="导入包")
    package_commands = package.add_subparsers(dest="pkg_command", required=True)
    validate = package_commands.add_parser("validate", help="用服务器的版本3规则校验导入包")
    validate.add_argument("package", help="版本3 ZIP 路径")
    validate.add_argument("--book", required=True, help="册书编号（UUID）")
    status = commands.add_parser("match-status", help="一个导入批次的匹配进度和失败条目")
    status.add_argument("--job", required=True, help="导入批次编号（UUID）")
    review = commands.add_parser("kp-review", help="导出草稿、AI 建议和该册可选知识点")
    review.add_argument("--job", required=True, help="导入批次编号（UUID）")
    review.add_argument("-o", "--output", required=True, help="新建的 CSV 路径，不覆盖已有文件")
    confirm = commands.add_parser("confirm", help="按计划改草稿知识点并确认入库")
    confirm.add_argument("plan", help="确认计划 CSV")
    confirm.add_argument("--job", required=True, help="导入批次编号（UUID）")
    confirm.add_argument("--login", required=True, help="批次所属教师的登录名")
    _write_flags(confirm)
    points = commands.add_parser("kp-add", help="按已批准计划新增知识点")
    points.add_argument("plan", help="带批准记录的知识点计划 JSON")
    points.add_argument("--login", required=True, help="目录维护教师的登录名")
    _write_flags(points)
    import_cmd = commands.add_parser("import", help="用版本3包建立导入批次和草稿")
    import_cmd.add_argument("package", help="版本3 ZIP 路径")
    import_cmd.add_argument("--book", required=True, help="册书编号（UUID）")
    import_cmd.add_argument("--login", required=True, help="导入教师的登录名")
    _write_flags(import_cmd)
    return parser


def _write_flags(parser):
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="默认：同一事务内演练后回滚")
    mode.add_argument("--apply", action="store_true", help="显式提交；必须另有新鲜备份记录")
    parser.add_argument("--backup", help="新鲜备份记录 JSON，--apply 时必填")
    parser.add_argument("--audit-dir", help="已存在的审计目录，--apply 时必填")


def _uuid(value):
    try:
        return UUID(value)
    except (TypeError, ValueError):
        print("编号不是有效的 UUID。", file=sys.stderr)
        return None


def _run(args):
    settings = Settings.from_env()
    database = Database(settings)
    database.pool.open(wait=False)
    try:
        with database.readonly() as conn:
            if args.command == "baseline":
                _emit(baseline_report(conn))
                return 0
            if args.command == "pkg":
                report = validate_package_file(conn, args.package, UUID(args.book))
                _emit(report)
                return 0 if report["ok"] else 1
            if args.command == "match-status":
                report = match_status_report(conn, UUID(args.job))
                if report is None:
                    _emit({"ok": False, "code": "RESOURCE_NOT_FOUND", "message": "导入批次不存在"})
                    return 1
                _emit(report)
                return 0
            rows = review_rows(conn, UUID(args.job))
        if rows is None:
            _emit({"ok": False, "code": "RESOURCE_NOT_FOUND", "message": "导入批次不存在"})
            return 1
        write_review(args.output, rows)
        _emit({"ok": True, "output": args.output, "rows": len(rows)})
        return 0
    finally:
        database.pool.close()


def main():
    args = _parser().parse_args()
    if args.command == "confirm" and _uuid(args.job) is None:
        return 1
    if args.command == "import" and _uuid(args.book) is None:
        return 1
    if args.command in {"confirm", "kp-add", "import"}:
        from .apply import run_write

        return run_write(args)
    if args.command == "pkg":
        if _uuid(args.book) is None:
            return 1
    elif args.command in {"match-status", "kp-review"} and _uuid(args.job) is None:
        return 1
    if args.command == "kp-review":
        output = Path(args.output)
        if output.exists():
            print("报告文件已存在，未覆盖。", file=sys.stderr)
            return 1
        if not output.parent.is_dir():
            print("报告目录不存在，未创建文件。", file=sys.stderr)
            return 1
    try:
        return _run(args)
    except ApiError as failure:
        _emit({"ok": False, "code": failure.code, "message": failure.message})
        return 1
    except FileExistsError:
        print("报告文件已存在，未覆盖。", file=sys.stderr)
        return 1
    except FileNotFoundError:
        print("报告目录不存在，未创建文件。", file=sys.stderr)
        return 1
    except Exception:  # noqa: BLE001 -- driver errors can echo a database URL
        # Connection and driver errors can echo a URL. Do not print them.
        print("只读查询失败，请检查数据库状态和本机配置。", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
