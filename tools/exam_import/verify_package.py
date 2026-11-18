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

from app.modules.question_imports.legacy import QuestionCreateRequest
from app.modules.questions.content import validate_content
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


def vector_geometry(element):
    return (
        element.tag,
        tuple(sorted(element.attrib.items())),
        (element.text or "").strip(),
        tuple(vector_geometry(child) for child in element),
    )


def image_references(questions):
    return {
        block["assetPath"]
        for question in questions
        for content in [question["request"]["content"]]
        for group in [content["stem"], *(o["content"] for o in content["options"])]
        for block in group
        if block["type"] == "image"
    }


def verify_selection(package_dir, package, manifest, source_root):
    """Compare the independent selection with the retained full source package."""
    selection = manifest["selection"]
    assert manifest["kind"] == "independent-selection"
    assert selection["sourcePackage"] == "grade5-science-a3-v1"
    base_dir = package_dir.parent / selection["sourcePackage"]
    assert not base_dir.is_symlink() and base_dir.resolve() != package_dir.resolve()
    base = read_json(base_dir / "questions.json")
    base_manifest = read_json(base_dir / "manifest.json")
    assert "selection" not in base_manifest
    verify(base_dir, source_root)
    assert selection["sourceQuestionDataSha256"] == sha(
        (base_dir / "questions.json").read_bytes()
    )
    assert selection["sourceManifestSha256"] == sha(
        (base_dir / "manifest.json").read_bytes()
    )
    assert selection["sourceQuestionCount"] == base["questionCount"] == 50
    assert selection["sourceFullScore"] == base["fullScore"] == 100
    excluded = {25, 26, 40, *range(41, 51)}
    exclusions = selection["excludedQuestions"]
    assert len(exclusions) == len(excluded) == 13
    assert {item["sourceNumber"] for item in exclusions} == excluded
    assert all(
        isinstance(item["reason"], str) and item["reason"] for item in exclusions
    )
    retained = [number for number in range(1, 51) if number not in excluded]
    assert selection["retainedSourceNumbers"] == retained
    assert [q["sourceNumber"] for q in package["questions"]] == retained

    expected = copy.deepcopy(
        [q for q in base["questions"] if q["sourceNumber"] not in excluded]
    )
    changes = []
    for question in expected:
        number = question["sourceNumber"]
        if number not in {34, 38}:
            continue
        block = question["request"]["content"]["stem"][0]
        original = block["text"]
        if number == 34:
            assert original.startswith("老师再用")
            block["text"] = original.replace("老师再用", "老师用", 1)
        else:
            assert original.startswith("接着，小组想")
            block["text"] = original.removeprefix("接着，")
        changes.append(
            {
                "sourceNumber": number,
                "blockIndex": 0,
                "originalText": original,
                "text": block["text"],
            }
        )
    assert selection["wordingAdjustments"] == changes
    assert package["questions"] == expected, "Unrecorded question content change"
    assert all(not item["copiedContexts"] for item in manifest["questions"])
    for field in (
        "sourceExam",
        "answerSource",
        "editorialInputs",
        "optionSourceInputs",
    ):
        assert manifest[field] == base_manifest[field], field
    source_only = {
        item["path"]
        for item in base_manifest["assets"]
        if item.get("usage") == "source_only"
    }
    selected_assets = image_references(expected) | source_only
    assert manifest["assets"] == [
        item for item in base_manifest["assets"] if item["path"] in selected_assets
    ]
    assert manifest["tables"] == [
        item for item in base_manifest["tables"] if item["assetPath"] in selected_assets
    ]
    return len(excluded)


def verify(package_dir, source_root):
    package = read_json(package_dir / "questions.json")
    manifest = read_json(package_dir / "manifest.json")
    assert package["format"] == "qingjuan-question-import-package"
    assert package["version"] == 1 and package["status"] == "preview_only"
    assert manifest["status"] == "preview_only"
    questions = package["questions"]
    is_selection = "selection" in manifest
    excluded_count = (
        verify_selection(package_dir, package, manifest, source_root)
        if is_selection
        else 0
    )
    count = 37 if is_selection else 50
    assert package["questionCount"] == len(questions) == count
    assert (
        package["fullScore"]
        == sum(q["request"]["defaultScore"] for q in questions)
        == count * 2
    )
    assert manifest["scope"]["questionCount"] == count
    assert manifest["scope"]["fullScore"] == package["fullScore"]
    if not is_selection:
        assert [q["sourceNumber"] for q in questions] == list(range(1, 51))
    assert len({q["importKey"] for q in questions}) == count
    assert [q["importKey"] for q in manifest["questions"]] == [
        q["importKey"] for q in questions
    ]

    assets = {asset["path"]: asset for asset in manifest["assets"]}
    assert len(assets) == len(manifest["assets"])
    kinds = Counter(asset["kind"] for asset in assets.values())
    if not is_selection:
        assert len(assets) == 54
        assert kinds == {"original_image": 25, "table_render": 21, "option_image": 8}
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
    figure_number = re.compile(r"^题\s*\d+(?:\s*[—–\-至]\s*\d+)?\s*图")
    for question in questions:
        request = copy.deepcopy(question["request"])
        content = request["content"]
        assert request["defaultScore"] == 2
        assert content["questionType"] == "single" and content["subject"] == "科学"
        assert content["rubric"] == "", (
            "Editorial explanations must not become a rubric"
        )
        assert [option["id"] for option in content["options"]] == list("ABCD")
        assert not any(
            block["type"] == "text" and figure_number.match(block["text"])
            for group in [content["stem"], *(o["content"] for o in content["options"])]
            for block in group
        ), "Printed figure numbers must not remain in question content"
        if question["sourceNumber"] in {1, 5}:
            assert not any(b["type"] == "image" for b in content["stem"])
            assert all(
                sum(b["type"] == "image" for b in option["content"]) == 1
                for option in content["options"]
            ), "Each picture option must own its image"
            option_text = [
                "".join(b["text"] for b in o["content"] if b["type"] == "text")
                for o in content["options"]
            ]
            assert option_text == (
                ["", "", "", ""]
                if question["sourceNumber"] == 1
                else ["背篓", "扁担", "四轮平板手推车", "货车"]
            )
        image_paths = set()
        for group in [content["stem"], *(o["content"] for o in content["options"])]:
            for block in group:
                if block["type"] != "image":
                    continue
                assert not figure_number.match(block.get("alt", ""))
                assert not re.fullmatch(r"原卷(?:配图|表格\d+)", block.get("alt", ""))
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
    source_only = {
        name for name, item in assets.items() if item.get("usage") == "source_only"
    }
    assert len(source_only) == 2
    assert all(assets[name]["kind"] == "original_image" for name in source_only)
    assert set(references) == set(assets) - source_only
    assert not set(references) & source_only

    preview = (package_dir / "preview.html").read_text(encoding="utf-8")
    assert len(re.findall(r'<article\b[^>]*\bid="q\d{3}"', preview)) == count
    assert [
        int(number) for number in re.findall(r'<article\b[^>]*\bid="q(\d{3})"', preview)
    ] == [question["sourceNumber"] for question in questions]
    if is_selection:
        assert not re.search(
            r"第\s*\d+(?:\s*[—–\-至]\s*\d+)?\s*题",
            "\n".join(
                block["text"]
                for question in questions
                for content in [question["request"]["content"]]
                for group in [
                    content["stem"],
                    *(o["content"] for o in content["options"]),
                ]
                for block in group
                if block["type"] == "text"
            ),
        ), "A retained question references another source question"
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
        for record in manifest["optionSourceInputs"]:
            assert (
                sha(local_path(source_root, record["relativePath"]).read_bytes())
                == record["sha256"]
            )
        for record in assets.values():
            if record["kind"] != "option_image":
                continue
            original = local_path(source_root, record["sourceInput"])
            assert sha(original.read_bytes()) == record["sourceSha256"]
            if record["unchangedBytes"]:
                assert (
                    original.read_bytes()
                    == local_path(package_dir, record["path"]).read_bytes()
                )
            else:
                assert record["sourceNumber"] == 1
                source_vector = ET.fromstring(original.read_bytes())
                drawing = ET.fromstring(
                    local_path(package_dir, record["drawingPath"]).read_bytes()
                )
                svg = {"s": "http://www.w3.org/2000/svg"}
                source_groups = source_vector.findall("./s:g", svg)
                drawing_groups = drawing.findall("./s:g", svg)
                option_index = ord(record["optionId"]) - ord("A")
                assert len(source_groups) == 4 and len(drawing_groups) == 1
                assert vector_geometry(source_groups[option_index]) == vector_geometry(
                    drawing_groups[0]
                )
                assert drawing.attrib["viewBox"] == f"{400 * option_index} 0 400 340"
                assert not drawing.findall(".//s:text", svg)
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
            for change in manifest["captionConversions"]:
                raw = "".join(body[change["sourceBodyIndex"]].itertext())
                assert change["originalText"].strip() in raw
                assert not figure_number.match(change["caption"])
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
        "excludedQuestionCount": excluded_count,
        "selectionMatchesPreservedSourcePackage": is_selection,
        "apiSchemaValidated": len(questions),
        "assetCount": len(assets),
        "originalImages": kinds["original_image"],
        "renderedTables": kinds["table_render"],
        "optionImages": kinds["option_image"],
        "sourceOnlyImages": len(source_only),
        "referencedImageAssets": len(references),
        "optionPicturesBelongToTheirOptions": True,
        "printedFigureNumberLabelsRemoved": True,
        "optionSvgGeometryAndPhotoBytesVerified": source_verified,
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
