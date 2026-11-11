#!/usr/bin/env python3
"""Verify a preview package without connecting to a database or HTTP service."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5
from xml.etree import ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.modules.questions.content import validate_content
from app.modules.questions.schemas import QuestionCreateRequest
from PIL import Image

NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def local_path(root, value):
    assert isinstance(value, str) and value, "Missing relative file path"
    relative = Path(value)
    assert not relative.is_absolute() and ".." not in relative.parts, value
    result = root / relative
    assert result.is_file() and not result.is_symlink(), value
    assert result.resolve().is_relative_to(root.resolve()), value
    return result


def paragraphs(element):
    return [
        "".join(t.text or "" for t in p.findall(".//w:t", NS))
        for p in element.findall("./w:p", NS)
    ]


def verify(package_dir, source_root):
    package = read_json(package_dir / "questions.json")
    manifest = read_json(package_dir / "manifest.json")
    assert package["format"] == "qingjuan-question-import-package"
    assert package["version"] == 1 and package["status"] == "preview_only"
    assert manifest["status"] == "preview_only"
    questions = package["questions"]
    assert package["questionCount"] == len(questions) == 50
    assert (
        package["fullScore"]
        == sum(q["request"]["defaultScore"] for q in questions)
        == 100
    )
    assert [q["sourceNumber"] for q in questions] == list(range(1, 51))
    assert len({q["importKey"] for q in questions}) == 50
    assert [q["importKey"] for q in manifest["questions"]] == [
        q["importKey"] for q in questions
    ]

    assets = {asset["path"]: asset for asset in manifest["assets"]}
    assert len(assets) == len(manifest["assets"]) == 46
    kinds = Counter(asset["kind"] for asset in assets.values())
    assert kinds == {"original_image": 25, "table_render": 21}
    for name, record in assets.items():
        path = local_path(package_dir, name)
        data = path.read_bytes()
        assert len(data) == record["bytes"] and sha(data) == record["sha256"], name
        assert 0 < len(data) <= 5 * 1024 * 1024, name
        with Image.open(path) as image:
            assert image.format in {"PNG", "JPEG", "WEBP"}, name
            assert image.width * image.height <= 25_000_000, name
            assert getattr(image, "n_frames", 1) == 1, name
            image.load()

    references = Counter()
    max_images = 0
    for question in questions:
        request = copy.deepcopy(question["request"])
        content = request["content"]
        assert request["defaultScore"] == 2
        assert content["questionType"] == "single" and content["subject"] == "科学"
        assert content["rubric"] == "", (
            "Editorial explanations must not become a rubric"
        )
        assert [option["id"] for option in content["options"]] == list("ABCD")
        image_paths = set()
        for group in [content["stem"], *(o["content"] for o in content["options"])]:
            for block in group:
                if block["type"] != "image":
                    continue
                name = block.pop("assetPath")
                assert name in assets
                references[name] += 1
                image_paths.add(name)
                block["mediaId"] = str(uuid5(NAMESPACE_URL, name))
        max_images = max(max_images, len(image_paths))
        model = QuestionCreateRequest.model_validate(request)
        validate_content(model.content.model_dump(mode="json"))
        assert len(json.dumps(request, ensure_ascii=False).encode()) <= 2 * 1024 * 1024
    assert max_images <= 4
    assert set(references) == set(assets), "Every packaged image must be referenced"

    preview = (package_dir / "preview.html").read_text(encoding="utf-8")
    assert len(re.findall(r'<article\b[^>]*\bid="q\d{3}"', preview)) == 50
    assert not re.search(
        r'<(?:img|script|link|iframe)\b[^>]*(?:src|href)=["\'](?:https?:)?//', preview
    )
    assert not re.search(r"\b(?:fetch|XMLHttpRequest|WebSocket)\s*\(", preview)
    for name in re.findall(r'<img\b[^>]*\bsrc="([^"]+)"', preview):
        assert name in assets
        local_path(package_dir, name)
    for table in manifest["tables"]:
        local_path(package_dir, table["htmlPath"])
        assert table["assetPath"] in assets

    source_verified = False
    if source_root:
        exam_path = source_root / "outputs" / manifest["sourceExam"]["fileName"]
        key_path = source_root / "outputs" / manifest["answerSource"]["fileName"]
        assert sha(exam_path.read_bytes()) == manifest["sourceExam"]["sha256"]
        assert sha(key_path.read_bytes()) == manifest["answerSource"]["sha256"]
        for record in manifest["editorialInputs"]:
            assert (
                sha(local_path(source_root, record["relativePath"]).read_bytes())
                == record["sha256"]
            )
        with ZipFile(exam_path) as archive:
            document = ET.fromstring(archive.read("word/document.xml"))
            body = list(document.find("w:body", NS))
            assert len(document.findall(".//w:tbl", NS)) == 21
            for table in manifest["tables"]:
                original = body[table["bodyIndex"]]
                rows = [
                    [
                        "\n".join(paragraphs(cell)).strip()
                        for cell in row.findall("./w:tc", NS)
                    ]
                    for row in original.findall("./w:tr", NS)
                ]
                assert table["rows"] == rows, table["index"]
            for record in assets.values():
                if record["kind"] == "original_image":
                    assert (
                        sha(archive.read(record["sourceArchivePath"]))
                        == record["sha256"]
                    )
        with ZipFile(key_path) as archive:
            document = ET.fromstring(archive.read("word/document.xml"))
            rows = [
                [
                    "\n".join(paragraphs(cell)).strip()
                    for cell in row.findall("./w:tc", NS)
                ]
                for row in document.findall(".//w:tr", NS)
            ]
            answers = {}
            for numbers, values in zip(rows[::2], rows[1::2]):
                for number, answer in zip(numbers[1:], values[1:]):
                    if number.isdigit():
                        assert int(number) not in answers
                        answers[int(number)] = answer
        assert len(answers) == 50
        assert all(
            q["request"]["content"]["referenceAnswer"] == answers[q["sourceNumber"]]
            for q in questions
        )
        source_verified = True

    return {
        "status": "passed",
        "scope": "offline_preview_only_no_database_or_http",
        "questionCount": len(questions),
        "fullScore": package["fullScore"],
        "apiSchemaValidated": len(questions),
        "assetCount": len(assets),
        "originalImages": kinds["original_image"],
        "renderedTables": kinds["table_render"],
        "maxDifferentImagesPerQuestion": max_images,
        "sourceFilesAnswersTableCellsAndOriginalImageBytesVerified": source_verified,
        "questionDataSha256": sha((package_dir / "questions.json").read_bytes()),
        "manifestSha256": sha((package_dir / "manifest.json").read_bytes()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "package",
        nargs="?",
        type=Path,
        default=ROOT / "import-packages/grade5-science-a3-v1",
    )
    parser.add_argument("--source-root", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    report = verify(args.package.resolve(), args.source_root)
    result = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.report:
        args.report.write_text(result, encoding="utf-8")
    print(result, end="")


if __name__ == "__main__":
    main()
