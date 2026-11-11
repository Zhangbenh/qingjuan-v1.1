"""Produce the reviewed independent-question selection without altering v1.

The selected question numbers and two wording changes are explicit decisions,
not an automatic classifier. This tool only reads the source preview package
and writes a separate preview package. It has no database or HTTP capability.
"""

from __future__ import annotations

import argparse
import copy
import json
import shutil
from collections import Counter
from pathlib import Path, PurePosixPath

from build import ROOT, digest, preview, write_json

SOURCE_NAME = "grade5-science-a3-v1"
OUTPUT_NAME = "grade5-science-a3-independent-v2"
EXCLUDED = (25, 26, 40, *range(41, 51))
RETAINED = tuple(number for number in range(1, 51) if number not in EXCLUDED)
KIND = "independent-selection"


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def image_paths(question):
    content = question["request"]["content"]
    return [
        block["assetPath"]
        for block in [
            *content["stem"],
            *(block for option in content["options"] for block in option["content"]),
        ]
        if block["type"] == "image"
    ]


def checked_path(root: Path, relative: str) -> Path:
    if not isinstance(relative, str) or "\\" in relative:
        raise ValueError("Package file names must be relative POSIX paths")
    path = PurePosixPath(relative)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError("Package path cannot leave the package directory")
    result = root / relative
    if result.is_symlink() or not result.resolve().is_relative_to(root.resolve()):
        raise ValueError("Package resources cannot use symbolic links")
    return result


def excluded_reason(number: int) -> str:
    if number in {25, 26}:
        return "原25—26题共用同一实验情境、装置和比较资料，按要求整组移除。"
    if number == 40:
        return "原40题明确要求结合原39题的实验记录，依赖前题资料，移除。"
    if 41 <= number <= 45:
        return "原41—45题围绕同一月球小车任务，共用任务指标和测试背景，按要求整组移除。"
    if 46 <= number <= 50:
        return "原46—50题共用雨后校园观察展情境，按要求整组移除。"
    raise ValueError("Unexpected excluded question")


def check_output(source: Path, output: Path, overwrite: bool, selection: dict) -> None:
    if output.is_relative_to(source) or source.is_relative_to(output):
        raise ValueError(
            "Output must be separate from the source package and its ancestors"
        )
    if not output.exists():
        return
    if not output.is_dir():
        raise ValueError("Output must be a directory")
    if not any(output.iterdir()):
        return
    if not overwrite:
        raise ValueError(
            "Output is not empty; use --overwrite only for this generated selection"
        )
    try:
        manifest = read_json(output / "manifest.json")
        package = read_json(output / "questions.json")
        old = manifest["selection"]
        valid = (
            manifest.get("format") == "qingjuan-exam-import-manifest"
            and manifest.get("version") == 1
            and manifest.get("kind") == KIND
            and manifest.get("status") == "preview_only"
            and old.get("sourcePackage") == selection["sourcePackage"]
            and old.get("sourceQuestionDataSha256")
            == selection["sourceQuestionDataSha256"]
            and old.get("sourceManifestSha256") == selection["sourceManifestSha256"]
            and old.get("retainedSourceNumbers") == list(RETAINED)
            and package.get("format") == "qingjuan-question-import-package"
            and package.get("version") == 1
            and package.get("status") == "preview_only"
            and package.get("questionCount") == len(RETAINED)
            and [q["sourceNumber"] for q in package["questions"]] == list(RETAINED)
        )
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        valid = False
    if not valid:
        raise ValueError(
            "--overwrite requires a valid existing v2 selection of the same source"
        )
    if any(path.is_symlink() for path in output.rglob("*")):
        raise ValueError("Existing selection must not contain symbolic links")


def invalidate_generated_reports(output: Path) -> None:
    """A rebuilt package must receive new checks instead of inheriting old reports."""
    for name in ("verification.json", "browser-verification.json"):
        report = checked_path(output, name)
        if report.exists():
            if not report.is_file():
                raise ValueError("A generated verification report path must be a file")
            report.unlink()


def build_selection(source: Path, output: Path, *, overwrite: bool = False):
    source, output = source.resolve(), output.resolve()
    if source.name != SOURCE_NAME:
        raise ValueError("This explicit selection only accepts grade5-science-a3-v1")
    if output.is_relative_to(source) or source.is_relative_to(output):
        raise ValueError(
            "Output cannot be within, equal to, or above the source package"
        )
    source_data = (source / "questions.json").read_bytes()
    source_manifest_data = (source / "manifest.json").read_bytes()
    original = json.loads(source_data)
    source_manifest = json.loads(source_manifest_data)
    if (
        original.get("format") != "qingjuan-question-import-package"
        or original.get("version") != 1
        or original.get("status") != "preview_only"
        or original.get("questionCount") != 50
        or original.get("fullScore") != 100
        or [q.get("sourceNumber") for q in original.get("questions", [])]
        != list(range(1, 51))
        or source_manifest.get("format") != "qingjuan-exam-import-manifest"
        or source_manifest.get("version") != 1
        or source_manifest.get("status") != "preview_only"
        or source_manifest.get("selection")
    ):
        raise ValueError(
            "Source must be the complete original 50-question preview package"
        )
    source_notes = {q["sourceNumber"]: q for q in source_manifest["questions"]}
    if set(source_notes) != set(range(1, 51)):
        raise ValueError("Source provenance does not cover exactly 50 questions")
    questions = [
        copy.deepcopy(q) for q in original["questions"] if q["sourceNumber"] in RETAINED
    ]
    adjustments = []
    for question in questions:
        if question["request"]["defaultScore"] != 2:
            raise ValueError("This selection requires the original two-point questions")
        number = question["sourceNumber"]
        if number not in {34, 38}:
            continue
        block = question["request"]["content"]["stem"][0]
        old = block["text"]
        prefix, replacement = (
            ("老师再用", "老师用") if number == 34 else ("接着，小组想", "小组想")
        )
        if block["type"] != "text" or not old.startswith(prefix):
            raise ValueError(
                f"Question {number} wording differs from the reviewed source"
            )
        block["text"] = replacement + old[len(prefix) :]
        adjustments.append(
            {
                "sourceNumber": number,
                "blockIndex": 0,
                "originalText": old,
                "text": block["text"],
            }
        )
    selection = {
        "sourcePackage": SOURCE_NAME,
        "sourceQuestionDataSha256": digest(source_data),
        "sourceManifestSha256": digest(source_manifest_data),
        "sourceQuestionCount": 50,
        "sourceFullScore": 100,
        "retainedSourceNumbers": list(RETAINED),
        "excludedQuestions": [
            {"sourceNumber": number, "reason": excluded_reason(number)}
            for number in EXCLUDED
        ],
        "wordingAdjustments": adjustments,
    }
    check_output(source, output, overwrite, selection)
    references = [path for question in questions for path in image_paths(question)]
    used = set(references)
    source_only = {
        a["path"] for a in source_manifest["assets"] if a["usage"] == "source_only"
    }
    if len(source_only) != 2:
        raise ValueError(
            "Source must retain the two original composite figures for traceability"
        )
    paths = used | source_only
    assets = [copy.deepcopy(a) for a in source_manifest["assets"] if a["path"] in paths]
    if {a["path"] for a in assets} != paths:
        raise ValueError("A selected question references a missing source asset")
    notes = [copy.deepcopy(source_notes[number]) for number in RETAINED]
    for note in notes:
        if note["copiedContexts"]:
            raise ValueError(
                f"Retained question {note['sourceNumber']} still has a copied shared context"
            )
        note["copiedContexts"] = []
    tables = [
        copy.deepcopy(t) for t in source_manifest["tables"] if t["assetPath"] in used
    ]
    drawings = {a["drawingPath"] for a in assets if a.get("drawingPath")}
    copied_files = (
        {a["path"] for a in assets} | {t["htmlPath"] for t in tables} | drawings
    )
    for asset in assets:
        data = checked_path(source, asset["path"]).read_bytes()
        if digest(data) != asset["sha256"] or len(data) != asset["bytes"]:
            raise ValueError(f"Source asset is inconsistent: {asset['path']}")
    output.mkdir(parents=True, exist_ok=True)
    if overwrite:
        invalidate_generated_reports(output)
    for relative in sorted(copied_files):
        src = checked_path(source, relative)
        dst = checked_path(output, relative)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    full_score = sum(q["request"]["defaultScore"] for q in questions)
    package = {
        **copy.deepcopy(original),
        "questionCount": len(questions),
        "fullScore": full_score,
        "questions": questions,
    }
    body_indices = {index for note in notes for index in note["sourceBodyIndices"]}
    manifest = copy.deepcopy(source_manifest)
    manifest.update(
        {
            "kind": KIND,
            "selection": selection,
            "scope": {
                **manifest["scope"],
                "questionCount": len(questions),
                "fullScore": full_score,
            },
            "questions": notes,
            "assets": assets,
            "tables": tables,
            "sourceImagePaths": {
                key: value
                for key, value in manifest["sourceImagePaths"].items()
                if value in paths
            },
            "captionConversions": [
                item
                for item in manifest["captionConversions"]
                if item["imageBodyIndex"] in body_indices
            ],
            "captionConversionScope": "retained_questions_and_source_only_figures",
            "conversionRules": [
                "从已核对的原50题v1包中筛选独立题，保留原题号与importKey，不补造替代题。",
                "移除原25、26、40、41—50共13道强关联题；逐题理由见selection.excludedQuestions。",
                "只将原34题的老师再用改为老师用、原38题的接着，小组想改为小组想；完整前后文本见selection.wordingAdjustments。",
                "其余题目内容、答案、分值、选项、配图及图注均原样继承v1；资源只复制实际使用项与两张仅溯源组合图。",
                "解析、出处及原题号继续保存在manifest，不混入学生题干或评分说明。",
                "当前仅供预览，没有上传图片、调用业务接口或写入数据库。",
            ],
            "checks": {
                "continuousQuestions": False,
                "sourceNumbersPreserved": True,
                "uniqueSourceNumbers": True,
                "answersMatchReferenceWordAndEditorialJson": True,
                "sourceTableCount": len(tables),
                "sourceImageFileCount": sum(
                    a["kind"] == "original_image" for a in assets
                ),
                "optionImageCount": sum(a["kind"] == "option_image" for a in assets),
                "referencedAssetCount": len(used),
                "imageReferenceCount": len(references),
                "answerDistribution": dict(
                    sorted(
                        Counter(
                            q["request"]["content"]["referenceAnswer"]
                            for q in questions
                        ).items()
                    )
                ),
                "maxDifferentImagesPerQuestion": max(
                    len(set(image_paths(q))) for q in questions
                ),
                "copiedContextsCount": 0,
            },
        }
    )
    write_json(output / "questions.json", package)
    write_json(output / "manifest.json", manifest)
    (output / "tables").mkdir(exist_ok=True)
    write_json(output / "tables/cells.json", tables)
    (output / "preview.html").write_text(preview(package, manifest), encoding="utf-8")
    (output / "README.md").write_text(readme(manifest), encoding="utf-8")
    (output / "REVIEW.md").write_text(review(manifest), encoding="utf-8")
    if (source / "questions.json").read_bytes() != source_data or (
        source / "manifest.json"
    ).read_bytes() != source_manifest_data:
        raise ValueError(
            "Source package changed during selection; stop and review before using output"
        )
    print(
        json.dumps(
            {
                "output": str(output),
                "questionCount": len(questions),
                "fullScore": full_score,
                "excludedQuestions": len(EXCLUDED),
                "assets": len(assets),
                "referencedAssets": len(used),
                "imageReferences": len(references),
                "tables": len(tables),
                "status": "preview_only",
            },
            ensure_ascii=False,
        )
    )


def readme(manifest):
    scope = manifest["scope"]
    return f"""# 五年级科学独立题导入预览包

当前版本：{scope["questionCount"]}道单选题，每题2分，共{scope["fullScore"]}分。仅预览，尚未写入数据库。

从原50题100分的A3图文对齐版中，移除原25、26、40、41—50共13道强关联题。保留原题号1—24、27—39和原importKey，不补题、不重新编号。原50题v1包完整保留。

- preview.html：离线预览37题、题号导航、参考答案与解析，顶部说明排除范围。
- questions.json：37题结构化内容；assetPath仍是本地资源占位，不是正式mediaId。
- manifest.json：原文件来源、选取的v1摘要、逐题排除理由、两处措辞调整及资源来源。
- assets/：40个实际使用资源及两张仅溯源的原组合图，保持v1原字节。
- tables/：实际使用的13张表格数据与原HTML；表格原编号保留。
- option-drawings/：第1题对应的四个原独立镜片图形。
- REVIEW.md：本版改动与人工核对重点。

只将原34题“老师再用”改为“老师用”，原38题“接着，小组想”改为“小组想”。除此以外，保留题目的题干、选项、答案、分值和图片不变；解析仍为核对资料，不写入评分说明。

此工具没有数据库或HTTP写入能力。正式入库仍须另外确定归属教师、完成预览核对，并通过既有图片与题库接口保存。
"""


def review(manifest):
    rows = "\n".join(
        f"| {item['sourceNumber']} | {item['reason']} |"
        for item in manifest["selection"]["excludedQuestions"]
    )
    changes = "\n\n".join(
        f"原第{item['sourceNumber']}题：\n\n- 原文：{item['originalText']}\n- 当前：{item['text']}"
        for item in manifest["selection"]["wordingAdjustments"]
    )
    return f"""# 五年级科学独立题版核对说明

本版37题、74分，原题号为1—24、27—39。原50题100分v1版本完整保留，未写入数据库。

## 移除范围

| 原题号 | 移除理由 |
| --- | --- |
{rows}

## 两处独立化措辞调整

{changes}

仅去除题间衔接词，不修改题内条件、问题、选项、答案或分值。其他保留题与v1逐题对应。

## 核对重点

- 原34、38题能够直接阅读，不再要求已做过前题。
- 第1、5题的图片继续位于各自选项内；有意义的图注位于图片下方。
- 保留原题号，导航有25、26等空缺是有意选择，不代表漏导。
- 42个资源中40个用于当前题目，两张组合图仅作溯源；被移除题目的专用资源没有复制。
- 当前是导入预览包，自动及浏览器检查结果由独立验证报告记录，最终仍供教师审阅。
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source", type=Path, default=ROOT / "import-packages" / SOURCE_NAME
    )
    parser.add_argument(
        "--output", type=Path, default=ROOT / "import-packages" / OUTPUT_NAME
    )
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    build_selection(args.source, args.output, overwrite=args.overwrite)


if __name__ == "__main__":
    main()
