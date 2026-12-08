"""Build V3 upload ZIPs or reproduce a successful historical V1 receipt package."""

from __future__ import annotations

import argparse
import copy
import io
import json
import shutil
import sys
import zipfile
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryFile
from uuid import UUID

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.modules.question_import_jobs.package import parse_v3, validate_v3
from app.modules.question_imports.package import parse_package
from app.modules.question_imports.service import validate_package
from PIL import Image


def asset_paths(value):
    if isinstance(value, dict):
        if value.get("type") == "image":
            yield value["assetPath"]
        for child in value.values():
            yield from asset_paths(child)
    elif isinstance(value, list):
        for child in value:
            yield from asset_paths(child)


def exact_json(value):
    """Encode JSON without rounding decimal input or quoting its numbers."""
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Non-finite JSON number")
        return str(value)
    if isinstance(value, dict):
        return (
            "{"
            + ",".join(
                json.dumps(key, ensure_ascii=False) + ":" + exact_json(child)
                for key, child in value.items()
            )
            + "}"
        )
    if isinstance(value, list):
        return "[" + ",".join(exact_json(child) for child in value) + "]"
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def write_zip(destination, document, assets):
    """Validate before publishing the ZIP and keep its metadata reproducible."""
    version = document.get("version")
    if type(version) is not int or version not in {1, 3}:
        raise ValueError("只生成版本3导入包或版本1历史回执包")
    destination = Path(destination)
    entries = {
        "questions.json": (
            exact_json(document)
            if version == 3
            else json.dumps(document, ensure_ascii=False, indent=2)
        ).encode()
    }
    entries.update(assets)
    with TemporaryFile() as candidate:
        with zipfile.ZipFile(
            candidate, "w", compression=zipfile.ZIP_DEFLATED
        ) as archive:
            for name, data in sorted(entries.items()):
                item = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                item.compress_type = zipfile.ZIP_DEFLATED
                item.external_attr = 0o100600 << 16
                archive.writestr(item, data)
        candidate.seek(0)
        parser = parse_v3 if version == 3 else parse_package
        with parser(candidate) as package:
            if version == 3:
                first_content = package.questions[0].request.get("content")
                subject = (
                    first_content.get("subject")
                    if isinstance(first_content, dict)
                    else None
                )
                validate_v3(package, UUID(int=1), subject)
            else:
                validate_package(package, UUID(int=1))
            result = {
                "packageId": str(package.package_id),
                "questionCount": len(package.questions),
                "mediaCount": len(package.media),
                "contentHash": package.content_hash,
            }
        candidate.seek(0)
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("wb") as output:
            shutil.copyfileobj(candidate, output)
    return result


def referenced_assets(source, document):
    assets = {}
    for name in set(asset_paths(document)):
        path = source / name
        if path.is_symlink() or not path.resolve().is_relative_to(source):
            raise ValueError("Asset outside reviewed source package")
        assets[name] = path.read_bytes()
    return assets


def from_reviewed(source, package_id):
    source = Path(source).resolve()
    original = json.loads((source / "questions.json").read_text(), parse_float=Decimal)
    if original.get("version") == 2:
        raise ValueError("版本2导入包已停用，请使用审定题目源文件制作版本3包")
    questions = []
    for original_item in original["questions"]:
        item = {
            "importKey": original_item["importKey"],
            "request": copy.deepcopy(original_item["request"]),
        }
        if "sourceNumber" in original_item:
            item["sourceNumber"] = str(original_item["sourceNumber"])
        content = item["request"]["content"]
        content.pop("knowledgePointIds", None)
        content.pop("knowledgeTags", None)
        content.pop("knowledgeGroups", None)
        questions.append(item)
    document = {
        "version": 3,
        "packageId": str(UUID(package_id)),
        "questions": questions,
    }
    return document, referenced_assets(source, document)


def from_reviewed_legacy(source, package_id):
    """Reproduce the historical v1 envelope only for receipt verification/replay."""
    source = Path(source).resolve()
    original = json.loads((source / "questions.json").read_text())
    if original.get("version") != 1:
        raise ValueError("历史回执只能从版本1来源复现")
    questions = []
    for original_item in original["questions"]:
        item = {
            "importKey": original_item["importKey"],
            "request": copy.deepcopy(original_item["request"]),
        }
        if "sourceNumber" in original_item:
            item["sourceNumber"] = str(original_item["sourceNumber"])
        questions.append(item)
    document = {
        "version": 1,
        "packageId": str(UUID(package_id)),
        "questions": questions,
    }
    return document, referenced_assets(source, document)


def example():
    questions = []
    for index, (kind, stem, answer) in enumerate(
        [
            ("single", "【格式示例】下列哪项描述了凸透镜的形状特征？", "A"),
            ("multiple", "【格式示例】选出凸透镜的两项形状特征。", ["A", "B"]),
            ("judge", "【格式示例】凸透镜中央厚、边缘薄。", "true"),
            ("blank", "【格式示例】凸透镜中央____，边缘____。", ["厚", "薄"]),
            (
                "essay",
                "【格式示例】描述凸透镜的形状特征。",
                "凸透镜中央厚、边缘薄。",
            ),
        ],
        1,
    ):
        options = []
        if kind in {"single", "multiple"}:
            options = [
                {
                    "id": "A",
                    "content": [
                        {
                            "type": "text",
                            "text": "中央厚、边缘薄" if kind == "single" else "中央厚",
                        }
                    ],
                },
                {
                    "id": "B",
                    "content": [
                        {
                            "type": "text",
                            "text": "边缘薄"
                            if kind == "multiple"
                            else "中央薄、边缘厚",
                        }
                    ],
                },
            ]
            if kind == "multiple":
                options.append(
                    {"id": "C", "content": [{"type": "text", "text": "各处厚度相同"}]}
                )
            else:
                options[0]["content"].append(
                    {
                        "type": "image",
                        "assetPath": "assets/sample.png",
                        "alt": "图片字段示例",
                    }
                )
        questions.append(
            {
                "importKey": f"example-{index}",
                "sourceNumber": f"0{index}",
                "request": {
                    "defaultScore": 2.5,
                    "content": {
                        "questionType": kind,
                        "subject": "科学",
                        "stem": [{"type": "text", "text": stem}],
                        "options": options,
                        "blankCount": 2 if kind == "blank" else 0,
                        "referenceAnswer": answer,
                        "rubric": "格式示例，请替换为实际评分说明。",
                        "explanation": "格式示例，请替换为实际解题解析。组卷时优先使用这里的解析。",
                    },
                },
            }
        )
    buffer = io.BytesIO()
    Image.new("RGB", (24, 24), (15, 118, 110)).save(buffer, format="PNG")
    return {
        "version": 3,
        "packageId": "91ec032c-8e72-43ca-84a4-18c26afdfa37",
        "questions": questions,
    }, {"assets/sample.png": buffer.getvalue()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        type=Path,
        help="Reviewed package directory; omitted for generic five-type example",
    )
    parser.add_argument("--package-id", help="Fixed UUID; required with --source")
    parser.add_argument(
        "--legacy-receipt-only",
        action="store_true",
        help="仅复现已成功批次的版本1原包，供回执核验；不能导入新题",
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.source and not args.package_id:
        parser.error("--source requires --package-id")
    if args.legacy_receipt_only and not args.source:
        parser.error("--legacy-receipt-only requires --source")
    if args.legacy_receipt_only:
        document, assets = from_reviewed_legacy(args.source, args.package_id)
    else:
        document, assets = (
            from_reviewed(args.source, args.package_id) if args.source else example()
        )
    print(json.dumps(write_zip(args.output, document, assets), ensure_ascii=False))


if __name__ == "__main__":
    main()
