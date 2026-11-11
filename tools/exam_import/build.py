"""Build a review-only package from the selected Grade 5 Word examination.

Only the output directory is written. There is deliberately no database or HTTP
write capability here. Word is authoritative for visible question content; the
older editorial JSON files only supply provenance, tags, and explanations.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import html
import json
import re
import subprocess
from collections import Counter
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
SOURCE_NAME = "2026新编教科版五年级科学上册_期末试卷_A3双栏图文对齐版.docx"
ANSWER_NAME = "2026新编教科版五年级科学上册_期末试卷_参考答案.docx"
EDITORIAL = [
    ".work_basic15_images_20261028/all_questions.json",
    ".work_inquiry25_revision_20261029/all_questions_revised.json",
    ".work_practice5_20261029/all_questions.json",
    ".work_comprehensive5_connected_20261029/all_questions.json",
]
OPTION_INPUTS = [
    ".work_basic15_images_20261028/q1_lenses_web.svg",
    ".work_basic15_images_20261028/q5_A_backbasket_original.jpg",
    ".work_basic15_images_20261028/q5_B_yoke_whitespace_crop.png",
    ".work_basic15_images_20261028/q5_C_cart_alternative2_original.jpg",
    ".work_basic15_images_20261028/q5_D_truck_original.jpg",
]
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS = {"w": W, "a": A, "r": R}
QUESTION = re.compile(r"^\s*（\s*）\s*(\d{1,3})[.．]\s*")
OPTION = re.compile(r"(?<![A-Za-z0-9])([A-D])[.．]\s*")
SECTION = re.compile(r"^[一二三四]、(.+?)（本大题")
FIGURE_CAPTION = re.compile(r"^题\s*\d+(?:\s*[—–\-至]\s*\d+)?\s*图[\s\u3000]*(.*)$")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_json(path: Path, value) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def paragraph_text(element) -> str:
    parts = []
    for node in element.iter():
        if node.tag == f"{{{W}}}t":
            parts.append(node.text or "")
        elif node.tag == f"{{{W}}}tab":
            parts.append("\t")
        elif node.tag == f"{{{W}}}br":
            parts.append("\n")
    return "".join(parts)


def content_text(blocks) -> str:
    return "\n".join(b["text"] for b in blocks if b["type"] == "text")


def table_data(element):
    if element.findall(".//w:vMerge", NS) or element.findall(".//w:gridSpan", NS):
        raise ValueError("Merged table cells require an explicit import review")
    rows = []
    for row in element.findall("./w:tr", NS):
        rows.append(
            [
                "\n".join(paragraph_text(p) for p in cell.findall("./w:p", NS)).strip()
                for cell in row.findall("./w:tc", NS)
            ]
        )
    if not rows or any(len(row) != len(rows[0]) for row in rows):
        raise ValueError("Table row dimensions do not agree")
    widths = [
        int(c.get(f"{{{W}}}w")) for c in element.findall("./w:tblGrid/w:gridCol", NS)
    ]
    if len(widths) != len(rows[0]):
        widths = [1] * len(rows[0])
    return {"rows": rows, "columnWidths": widths}


def table_html(data) -> str:
    total = sum(data["columnWidths"])
    cols = "".join(
        f'<col style="width:{100 * width / total:.5f}%">'
        for width in data["columnWidths"]
    )
    rows = []
    for row_index, row in enumerate(data["rows"]):
        tag = "th" if row_index == 0 else "td"
        cells = "".join(f"<{tag}>{html.escape(cell)}</{tag}>" for cell in row)
        rows.append(f"<tr>{cells}</tr>")
    return (
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
        "<style>body{margin:0;background:white;font-family:'PingFang SC','Microsoft YaHei',sans-serif;}"
        "table{width:1040px;table-layout:fixed;border-collapse:collapse;font-size:20px;line-height:1.55;color:#111;}"
        "th,td{border:1.5px solid #222;padding:12px 10px;text-align:center;vertical-align:middle;white-space:pre-wrap;overflow-wrap:anywhere;}"
        "th{background:#f5f7f7;font-weight:600}</style>"
        f"<table><colgroup>{cols}</colgroup>{''.join(rows)}</table></html>"
    )


def read_answers(path: Path) -> dict[int, str]:
    with ZipFile(path) as archive:
        document = ET.fromstring(archive.read("word/document.xml"))
    rows = []
    for row in document.findall(".//w:tr", NS):
        rows.append(
            [
                "".join(paragraph_text(p) for p in c.findall(".//w:p", NS))
                for c in row.findall("./w:tc", NS)
            ]
        )
    result = {}
    for numbers, answers in zip(rows[::2], rows[1::2]):
        for number, answer in zip(numbers[1:], answers[1:]):
            if number.strip().isdigit():
                if int(number) in result:
                    raise ValueError("Duplicate question in reference-answer Word")
                result[int(number)] = answer.strip()
    if set(result) != set(range(1, 51)) or any(
        v not in "ABCD" or len(v) != 1 for v in result.values()
    ):
        raise ValueError(
            "Reference-answer Word does not contain exactly 50 valid answers"
        )
    return result


def read_editorial(source_root: Path):
    metadata, inputs = {}, []
    for name in EDITORIAL:
        path = source_root / name
        data = path.read_bytes()
        inputs.append(
            {
                "relativePath": name,
                "sha256": digest(data),
                "authority": "editorial_metadata_only",
            }
        )
        for item in json.loads(data)["items"]:
            number = int(item["number"])
            if number in metadata:
                raise ValueError(f"Duplicate editorial metadata for question {number}")
            metadata[number] = item
    if set(metadata) != set(range(1, 51)):
        raise ValueError("Editorial metadata does not cover question numbers 1—50")
    return metadata, inputs


def validate_output(source_root: Path, output: Path, overwrite: bool) -> None:
    """Never allow a generated package to overwrite source material or other work."""
    inputs = [
        source_root / "outputs" / SOURCE_NAME,
        source_root / "outputs" / ANSWER_NAME,
    ]
    inputs.extend(source_root / name for name in EDITORIAL)
    inputs.extend(source_root / name for name in OPTION_INPUTS)
    if any(source.resolve().is_relative_to(output.resolve()) for source in inputs):
        raise ValueError(
            "Output cannot be an input file or an ancestor of any source input"
        )
    if not output.exists():
        return
    if not output.is_dir():
        raise ValueError("Output must be a directory")
    if not any(output.iterdir()):
        return
    if not overwrite:
        raise ValueError(
            "Output already exists; use --overwrite only for this generated package"
        )
    try:
        manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
        package = json.loads((output / "questions.json").read_text(encoding="utf-8"))
        valid = (
            manifest.get("format") == "qingjuan-exam-import-manifest"
            and manifest.get("version") == 1
            and manifest.get("status") == "preview_only"
            and manifest.get("sourceExam", {}).get("fileName") == SOURCE_NAME
            and manifest.get("scope", {}).get("questionCount") == 50
            and isinstance(manifest.get("assets"), list)
            and isinstance(manifest.get("tables"), list)
            and isinstance(manifest.get("questions"), list)
            and len(manifest["questions"]) == 50
            and package.get("format") == "qingjuan-question-import-package"
            and package.get("version") == 1
            and package.get("status") == "preview_only"
            and [q.get("sourceNumber") for q in package.get("questions", [])]
            == list(range(1, 51))
        )
    except (OSError, ValueError, AttributeError, TypeError):
        valid = False
    if not valid:
        raise ValueError(
            "--overwrite only accepts a complete existing package produced by this tool"
        )
    if any(path.is_symlink() for path in output.rglob("*")):
        raise ValueError(
            "An existing generated package must not contain symbolic links"
        )


def build(
    source_root: Path, output: Path, *, overwrite: bool = False, render: bool = True
):
    source_root, output = source_root.resolve(), output.resolve()
    validate_output(source_root, output, overwrite)
    source = source_root / "outputs" / SOURCE_NAME
    answer_source = source_root / "outputs" / ANSWER_NAME
    answers = read_answers(answer_source)
    metadata, editorial_inputs = read_editorial(source_root)
    if any(metadata[n]["answer"] != answers[n] for n in range(1, 51)):
        raise ValueError("Editorial answer differs from the reference-answer Word")
    output.mkdir(parents=True, exist_ok=True)
    (output / "assets").mkdir(exist_ok=True)
    (output / "tables").mkdir(exist_ok=True)
    (output / "option-drawings").mkdir(exist_ok=True)
    original_assets, assets, tables = {}, {}, []
    option_source_inputs, option_images = [], {}
    for name in OPTION_INPUTS:
        raw = (source_root / name).read_bytes()
        option_source_inputs.append(
            {"relativePath": name, "sha256": digest(raw), "bytes": len(raw)}
        )
    svg_path = source_root / OPTION_INPUTS[0]
    svg = ET.fromstring(svg_path.read_bytes())
    svg_namespace = "http://www.w3.org/2000/svg"
    ET.register_namespace("", svg_namespace)
    groups = [node for node in svg if node.tag == f"{{{svg_namespace}}}g"]
    if len(groups) != 4:
        raise ValueError("Original option SVG must contain four source groups A—D")
    for index, key in enumerate("ABCD"):
        viewport = f"{index * 400} 0 400 340"
        drawing = ET.Element(
            f"{{{svg_namespace}}}svg",
            {"width": "400", "height": "340", "viewBox": viewport},
        )
        ET.SubElement(
            drawing,
            f"{{{svg_namespace}}}rect",
            {
                "x": str(index * 400),
                "y": "0",
                "width": "400",
                "height": "340",
                "fill": "white",
            },
        )
        drawing.append(copy.deepcopy(groups[index]))
        drawing_path = f"option-drawings/q1-{key}.svg"
        (output / drawing_path).write_text(
            ET.tostring(drawing, encoding="unicode"), encoding="utf-8"
        )
        option_images[(1, key)] = {
            "path": f"assets/option-q1-{key}.png",
            "kind": "option_image",
            "sourceNumber": 1,
            "optionId": key,
            "sourceInput": OPTION_INPUTS[0],
            "sourceSha256": option_source_inputs[0]["sha256"],
            "drawingPath": drawing_path,
            "viewBox": viewport,
            "transformation": "保持原SVG组的path与transform不变，仅分离对应视区并去掉原字母标记，导出PNG",
            "unchangedBytes": False,
        }
    for index, key in enumerate("ABCD"):
        source_path = source_root / OPTION_INPUTS[index + 1]
        data = source_path.read_bytes()
        asset_path = f"assets/option-q5-{key}{source_path.suffix.lower()}"
        (output / asset_path).write_bytes(data)
        option_images[(5, key)] = {
            "path": asset_path,
            "kind": "option_image",
            "sourceNumber": 5,
            "optionId": key,
            "sourceInput": OPTION_INPUTS[index + 1],
            "sourceSha256": digest(data),
            "transformation": "使用原组合图对应的独立照片，字节保持不变",
            "unchangedBytes": True,
        }
    with ZipFile(source) as archive:
        rels = ET.fromstring(archive.read("word/_rels/document.xml.rels"))
        relationships = {r.get("Id"): r for r in rels}
        document = ET.fromstring(archive.read("word/document.xml"))
        body = list(document.find("w:body", NS))
        image_captions, table_captions, caption_records, caption_indices = (
            {},
            {},
            [],
            set(),
        )
        for index, element in enumerate(body):
            text = paragraph_text(element).strip()
            match = FIGURE_CAPTION.fullmatch(text)
            if match is None:
                continue
            previous = index - 1
            while (
                previous >= 0
                and not paragraph_text(body[previous]).strip()
                and not body[previous].findall(".//a:blip", NS)
            ):
                previous -= 1
            if previous < 0 or not body[previous].findall(".//a:blip", NS):
                raise ValueError(
                    f"Figure caption at block {index} has no preceding image"
                )
            image_captions[previous] = match.group(1).strip()
            caption_indices.add(index)
            caption_records.append(
                {
                    "kind": "figure",
                    "sourceBodyIndex": index,
                    "imageBodyIndex": previous,
                    "originalText": text,
                    "caption": image_captions[previous],
                }
            )
        for index, element in enumerate(body):
            if element.tag != f"{{{W}}}tbl" or index == 0:
                continue
            previous = index - 1
            title = paragraph_text(body[previous]).strip()
            if (
                previous in caption_indices
                or not title
                or QUESTION.match(title)
                or len(title) > 60
                or title.endswith(("。", "？", "?", ":", "："))
            ):
                continue
            if body[previous].tag != f"{{{W}}}p" or body[previous].findall(
                ".//a:blip", NS
            ):
                continue
            table_captions[index] = title
            caption_indices.add(previous)
            caption_records.append(
                {
                    "kind": "table",
                    "sourceBodyIndex": previous,
                    "imageBodyIndex": index,
                    "originalText": title,
                    "caption": title,
                }
            )

        def original_image(relationship_id, caption=""):
            relation = relationships.get(relationship_id)
            if relation is None or relation.get("TargetMode") == "External":
                raise ValueError("Missing or external Word image requires review")
            relative = PurePosixPath("word") / relation.get("Target")
            if ".." in relative.parts:
                raise ValueError("Unexpected image archive path")
            data = archive.read(str(relative))
            extension = relative.suffix.lower()
            if extension not in {".png", ".jpg", ".jpeg"}:
                raise ValueError(f"Unsupported original image {extension}")
            file_name = f"original-{digest(data)[:20]}{extension}"
            asset_path = f"assets/{file_name}"
            (output / asset_path).write_bytes(data)
            original_assets[str(relative)] = asset_path
            assets[asset_path] = {
                "path": asset_path,
                "kind": "original_image",
                "sha256": digest(data),
                "bytes": len(data),
                "sourceArchivePath": str(relative),
                "unchangedBytes": True,
            }
            return {"type": "image", "assetPath": asset_path, "alt": caption}

        def blocks_for(index):
            if index in caption_indices:
                return []
            element = body[index]
            if element.tag == f"{{{W}}}tbl":
                table_index = table_indices[index]
                file_name = f"table-{table_index:03}.png"
                return [
                    {
                        "type": "image",
                        "assetPath": f"assets/{file_name}",
                        "alt": table_captions.get(index, ""),
                    }
                ]
            if element.tag != f"{{{W}}}p":
                return []
            result, text = [], []
            for node in element.iter():
                if node.tag == f"{{{W}}}t":
                    text.append(node.text or "")
                elif node.tag == f"{{{W}}}tab":
                    text.append("\t")
                elif node.tag == f"{{{W}}}br":
                    text.append("\n")
                elif node.tag == f"{{{A}}}blip":
                    if "".join(text).strip():
                        result.append({"type": "text", "text": "".join(text).strip()})
                    text = []
                    result.append(
                        original_image(
                            node.get(f"{{{R}}}embed"), image_captions.get(index, "")
                        )
                    )
            if "".join(text).strip():
                result.append({"type": "text", "text": "".join(text).strip()})
            return result

        table_indices = {}
        for index, element in enumerate(body):
            if element.tag != f"{{{W}}}tbl":
                continue
            table_index = len(tables) + 1
            table_indices[index] = table_index
            data = table_data(element)
            table = {
                "index": table_index,
                "bodyIndex": index,
                **data,
                "htmlPath": f"tables/table-{table_index:03}.html",
                "assetPath": f"assets/table-{table_index:03}.png",
            }
            (output / table["htmlPath"]).write_text(table_html(data), encoding="utf-8")
            tables.append(table)
        starts, section_by_question, current_section = {}, {}, ""
        for index, element in enumerate(body):
            text = paragraph_text(element)
            section = SECTION.match(text)
            if section:
                current_section = section.group(1)
            match = QUESTION.match(text)
            if match:
                number = int(match.group(1))
                if number in starts:
                    raise ValueError("Duplicate question number in source Word")
                starts[number] = index
                section_by_question[number] = current_section
        if list(starts) != list(range(1, 51)):
            raise ValueError("Source Word question numbers are not continuous 1—50")

        # These boundaries are found from the selected Word, never inferred from old JSON.
        common = {}
        for start, end, pattern in [
            (25, 26, r"^第25至26题共用实验情景$"),
            (41, 45, r"^三、实践创新"),
            (46, 50, r"^四、综合能力"),
        ]:
            found = [
                i
                for i in range(starts[start])
                if re.search(pattern, paragraph_text(body[i]))
            ]
            if len(found) != 1:
                raise ValueError(
                    f"Common context {start}—{end} not found unambiguously"
                )
            context_start = found[0] + (0 if start == 25 else 1)
            context = list(range(context_start, starts[start]))
            for number in range(start, end + 1):
                common[number] = {
                    "label": f"原卷第{start}—{end}题共同材料",
                    "indices": context,
                }
        excluded = {
            index for context in common.values() for index in context["indices"]
        }
        excluded.update(
            i for i, e in enumerate(body) if SECTION.match(paragraph_text(e))
        )
        excluded.update(
            i for i, e in enumerate(body) if paragraph_text(e) == "测试与改进"
        )
        own_stems, options, own_indices = {}, {}, {}
        for number, start in starts.items():
            stop = starts.get(number + 1, len(body))
            stem, choices = [], {key: [] for key in "ABCD"}
            current_option = None
            for index in range(start, stop):
                if index in excluded:
                    continue
                blocks = blocks_for(index)
                if index == start:
                    if not blocks or blocks[0]["type"] != "text":
                        raise ValueError("Question does not begin with visible text")
                    blocks[0]["text"] = QUESTION.sub("", blocks[0]["text"], count=1)
                for block in blocks:
                    if block["type"] != "text":
                        (choices[current_option] if current_option else stem).append(
                            block
                        )
                        continue
                    text = block["text"]
                    marks = list(OPTION.finditer(text))
                    if marks and not text[: marks[0].start()].strip():
                        for offset, mark in enumerate(marks):
                            key = mark.group(1)
                            end = (
                                marks[offset + 1].start()
                                if offset + 1 < len(marks)
                                else len(text)
                            )
                            value = text[mark.end() : end].strip()
                            if choices[key]:
                                raise ValueError(
                                    f"Duplicate option {key} in question {number}"
                                )
                            if not value:
                                raise ValueError("Empty source option")
                            choices[key].append({"type": "text", "text": value})
                            current_option = key
                    elif current_option:
                        raise ValueError(
                            f"Unexpected text after options in question {number}: {text}"
                        )
                    else:
                        stem.append(block)
            if number in {1, 5}:
                if any(choices.values()) or not any(b["type"] == "image" for b in stem):
                    raise ValueError(
                        "Expected source image-only options in question 1/5"
                    )
                stem = [block for block in stem if block["type"] != "image"]
                names = {"A": "背篓", "B": "扁担", "C": "四轮平板手推车", "D": "货车"}
                choices = {
                    key: [
                        {
                            "type": "image",
                            "assetPath": option_images[(number, key)]["path"],
                            "alt": names[key] if number == 5 else "",
                        }
                    ]
                    + ([{"type": "text", "text": names[key]}] if number == 5 else [])
                    for key in "ABCD"
                }
            elif any(not choices[key] for key in "ABCD"):
                raise ValueError(f"Question {number} is missing a source option")
            own_stems[number], options[number] = stem, choices
            own_indices[number] = [i for i in range(start, stop) if i not in excluded]

        questions, question_notes = [], []
        for number in range(1, 51):
            context_blocks, context_notes = [], []
            if number in common:
                context = common[number]
                for index in context["indices"]:
                    context_blocks.extend(blocks_for(index))
                context_notes.append(context["label"])
            if number in {26, 40}:
                dependency = 25 if number == 26 else 39
                context_blocks.append(
                    {
                        "type": "text",
                        "text": f"补充材料：原卷第{dependency}题的实验及记录（不含选项与答案）",
                    }
                )
                context_blocks.extend(own_stems[dependency])
                context_notes.append(
                    f"复制原卷第{dependency}题题干、配图及数据，不复制选项或答案"
                )
            stem = [*context_blocks, *own_stems[number]]
            tags = []
            for tag in [
                "五年级",
                "上册",
                "教科版",
                metadata[number].get("unit", ""),
                metadata[number].get("lesson", ""),
                section_by_question[number],
            ]:
                if tag and tag not in tags and len(tag) <= 50:
                    tags.append(tag)
            question = {
                "importKey": f"g5-a3-q{number:03}",
                "sourceNumber": number,
                "request": {
                    "defaultScore": 2,
                    "content": {
                        "questionType": "single",
                        "subject": "科学",
                        "stem": stem,
                        "options": [
                            {"id": key, "content": options[number][key]}
                            for key in "ABCD"
                        ],
                        "blankCount": 0,
                        "referenceAnswer": answers[number],
                        "rubric": "",
                        "knowledgeTags": tags,
                    },
                },
            }
            image_paths = {b["assetPath"] for b in stem if b["type"] == "image"}
            image_paths.update(
                b["assetPath"]
                for o in question["request"]["content"]["options"]
                for b in o["content"]
                if b["type"] == "image"
            )
            if len(image_paths) > 4:
                raise ValueError(f"Question {number} exceeds four different images")
            questions.append(question)
            question_notes.append(
                {
                    "importKey": question["importKey"],
                    "sourceNumber": number,
                    "category": section_by_question[number],
                    "sourceBodyIndices": own_indices[number],
                    "copiedContexts": context_notes,
                    "transformations": (
                        [
                            "从原镜片SVG中分离A—D对应图形，path与transform不变；每个选项只放对应图片，字母由选项编号显示，不添加镜片名称。"
                        ]
                        if number == 1
                        else [
                            "使用原组合图对应的背篓、扁担、四轮平板手推车、货车独立照片，图片和原名称置于各自选项内。"
                        ]
                        if number == 5
                        else []
                    ),
                    "editorialMetadata": metadata[number],
                }
            )

    if render:
        subprocess.run(
            [
                "node",
                str(Path(__file__).with_name("render_tables.mjs")),
                str(output.resolve()),
                str(ROOT / "frontend"),
            ],
            check=True,
        )
        for table in tables:
            path = output / table["assetPath"]
            data = path.read_bytes()
            assets[table["assetPath"]] = {
                "path": table["assetPath"],
                "kind": "table_render",
                "sha256": digest(data),
                "bytes": len(data),
                "tableIndex": table["index"],
                "unchangedBytes": False,
            }
    subprocess.run(
        [
            "node",
            str(Path(__file__).with_name("render_options.mjs")),
            str(output.resolve()),
            str(ROOT / "frontend"),
        ],
        check=True,
    )
    for option in option_images.values():
        data = (output / option["path"]).read_bytes()
        assets[option["path"]] = {**option, "sha256": digest(data), "bytes": len(data)}
    image_references = [
        block["assetPath"]
        for question in questions
        for block in [
            *question["request"]["content"]["stem"],
            *(
                block
                for option in question["request"]["content"]["options"]
                for block in option["content"]
            ),
        ]
        if block["type"] == "image"
    ]
    used_assets = set(image_references)
    for asset in assets.values():
        asset["usage"] = "question" if asset["path"] in used_assets else "source_only"
    manifest = {
        "format": "qingjuan-exam-import-manifest",
        "version": 1,
        "status": "preview_only",
        "sourceExam": {
            "fileName": SOURCE_NAME,
            "sha256": digest(source.read_bytes()),
            "authority": "all visible stems, options, figures, tables and order",
        },
        "answerSource": {
            "fileName": ANSWER_NAME,
            "sha256": digest(answer_source.read_bytes()),
            "authority": "reference answers 1—50",
        },
        "editorialInputs": editorial_inputs,
        "optionSourceInputs": option_source_inputs,
        "scope": {
            "grade": 5,
            "volume": "上册",
            "subject": "科学",
            "questionCount": 50,
            "fullScore": 100,
            "scoreEach": 2,
        },
        "conversionRules": [
            "题干、选项、原图、表格顺序以指定A3图文对齐Word为准，不用旧JSON覆盖终稿。",
            "Word原图原样保留用于溯源；表格单元格与列比例保留，转换成PNG兼容现有题库图文块。",
            "Q1每个选项放原SVG对应图形，去掉图内字母、不添加镜片名称；Q5每个选项放原独立照片与原名称。Word中两张组合图仅作溯源，不显示在题干。",
            "题N图等编号前缀删除；保留有意义的说明，置于对应图片下方。表格真实标题同样保留为其图注。",
            "25—26、41—45、46—50共同材料复制到各题；26与40补全前题实验记录以支持独立选题。",
            "解析、出处及原题号保存在清单，不混入学生题干，也不擅自把解析写入评分说明。",
            "本包仅供校对，不包含数据库编号，不调用接口或写入数据库；图片assetPath须在未来上传后替换为mediaId。",
        ],
        "sourceImagePaths": original_assets,
        "captionConversions": caption_records,
        "assets": sorted(assets.values(), key=lambda x: x["path"]),
        "tables": tables,
        "questions": question_notes,
        "checks": {
            "continuousQuestions": True,
            "answersMatchReferenceWordAndEditorialJson": True,
            "sourceTableCount": len(tables),
            "sourceImageFileCount": len(original_assets),
            "optionImageCount": len(option_images),
            "referencedAssetCount": len(used_assets),
            "imageReferenceCount": len(image_references),
            "answerDistribution": dict(sorted(Counter(answers.values()).items())),
            "maxDifferentImagesPerQuestion": max(
                len(
                    {
                        b["assetPath"]
                        for b in [
                            *q["request"]["content"]["stem"],
                            *(
                                b
                                for option in q["request"]["content"]["options"]
                                for b in option["content"]
                            ),
                        ]
                        if b["type"] == "image"
                    }
                )
                for q in questions
            ),
        },
    }
    package = {
        "format": "qingjuan-question-import-package",
        "version": 1,
        "status": "preview_only",
        "questionCount": 50,
        "fullScore": 100,
        "questions": questions,
    }
    write_json(output / "questions.json", package)
    write_json(output / "manifest.json", manifest)
    write_json(output / "tables" / "cells.json", tables)
    (output / "preview.html").write_text(preview(package, manifest), encoding="utf-8")
    (output / "README.md").write_text(package_readme(), encoding="utf-8")
    print(
        json.dumps(
            {
                "output": str(output),
                "questionCount": 50,
                "fullScore": 100,
                "assets": len(assets),
                "tables": len(tables),
                "status": "preview_only",
            },
            ensure_ascii=False,
        )
    )


def preview(package, manifest):
    count, full_score = package["questionCount"], package["fullScore"]
    selection = manifest.get("selection")
    preview_title = f"五年级科学 · {count}题导入预览"
    heading = "五年级科学 · 独立题导入预览" if selection else "五年级科学 · 导入预览"
    introduction = (
        f"依据五年级A3双栏图文对齐版整理，{count}道单选题，共{full_score}分。"
    )
    selection_note = "<p>请重点核对第1、5题的图示选项，第26、40题补充的前题记录，以及第41—50题共享情境。</p>"
    if selection:
        removed = "、".join(
            str(item["sourceNumber"]) for item in selection["excludedQuestions"]
        )
        reasons = "".join(
            f"<li>原第{item['sourceNumber']}题：{html.escape(item['reason'])}</li>"
            for item in selection["excludedQuestions"]
        )
        adjustments = "".join(
            f'<li>原第{item["sourceNumber"]}题：<p class="text">原文：{html.escape(item["originalText"])}</p><p class="text">当前：{html.escape(item["text"])}</p></li>'
            for item in selection["wordingAdjustments"]
        )
        introduction = f"从原50题100分版本中保留{count}道独立单选题，每题2分，共{full_score}分。保留原题号，不重新编号，也不补造题目。"
        selection_note = f'<section class="selection-note"><h2>已移除{len(selection["excludedQuestions"])}道强关联题</h2><p>原题号：{removed}。</p><p>移除共用实验、月球小车任务和校园观察展题组，以及需要前题记录才能作答的题目。原50题版本完整保留。</p><details><summary>逐题移除原因</summary><ul>{reasons}</ul></details><details><summary>两处去衔接词的措辞调整</summary><ul>{adjustments}</ul></details></section>'

    def blocks(items, *, show_captions=True):
        result = []
        for block in items:
            if block["type"] == "text":
                result.append(f'<p class="text">{html.escape(block["text"])}</p>')
            else:
                caption = html.escape(block.get("alt", "")) if show_captions else ""
                result.append(
                    f'<figure><img src="{html.escape(block["assetPath"], quote=True)}" alt="{html.escape(block.get("alt", ""), quote=True)}">{f"<figcaption>{caption}</figcaption>" if caption else ""}</figure>'
                )
        return "".join(result)

    cards = []
    for question, note in zip(package["questions"], manifest["questions"]):
        number = question["sourceNumber"]
        content = question["request"]["content"]
        has_option_images = any(
            block["type"] == "image"
            for option in content["options"]
            for block in option["content"]
        )
        option_class = "options image-options" if has_option_images else "options"
        choices = "".join(
            f'<li data-option="{o["id"]}"><b class="option-label">{o["id"]}.</b><div class="option-content">{blocks(o["content"], show_captions=False)}</div></li>'
            for o in content["options"]
        )
        editorial = note["editorialMetadata"]
        explanation = editorial.get("explanation", "")
        source_title = (
            editorial.get("source_title")
            or (
                editorial.get("source", {}).get("title")
                if isinstance(editorial.get("source"), dict)
                else ""
            )
            or "来源见manifest.json"
        )
        context_note = "；".join(note["copiedContexts"] + note["transformations"])
        cards.append(
            f'<article id="q{number:03}" class="question"><header><h2>第{number}题</h2><span>单选 · 2分 · {html.escape(note["category"])}</span></header><p class="tags">{html.escape(" / ".join(content["knowledgeTags"]))}</p>{blocks(content["stem"])}<ol class="{option_class}">{choices}</ol><section class="reference"><strong>参考答案：{content["referenceAnswer"]}</strong><p class="text">{html.escape(explanation or "原整理资料未提供解析")}</p><p class="muted">出处：{html.escape(str(source_title))}</p></section>{f"<details><summary>本题导入转换说明</summary><p>{html.escape(context_note)}</p></details>" if context_note else ""}</article>'
        )
    navigation = "".join(
        f'<a href="#q{question["sourceNumber"]:03}">{question["sourceNumber"]}</a>'
        for question in package["questions"]
    )
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{preview_title}</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#f3f6f6;color:#243c3c;font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;font-size:16px;line-height:1.8}}.layout{{max-width:1240px;margin:0 auto;display:grid;grid-template-columns:180px minmax(0,1fr);gap:24px;padding:24px}}aside{{position:sticky;top:24px;align-self:start;background:white;padding:16px;border-radius:8px}}.numbers{{display:grid;grid-template-columns:repeat(5,1fr);gap:5px}}.numbers a{{text-align:center;color:#0f766e;background:#eff7f5;border-radius:4px;text-decoration:none}}.intro,.question{{background:white;padding:28px;margin-bottom:24px;border:1px solid #dbe6e3;border-radius:8px}}h1{{font-size:26px;margin-top:0}}h2{{font-size:20px;margin:0}}.question header{{display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #e5eeeb;padding-bottom:12px}}.question header span,.tags,.muted,figcaption{{font-size:13px;color:#667f7b}}.text{{white-space:pre-wrap;overflow-wrap:anywhere}}figure{{margin:16px 0}}figure img{{display:block;max-width:100%;height:auto;max-height:520px;object-fit:contain;object-position:left center}}figcaption{{margin-top:6px}}.options{{padding:0;list-style:none}}.options li{{display:flex;gap:12px;padding:8px 0}}.options li p{{margin:0}}.option-content{{min-width:0}}.image-options{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}}.image-options li{{flex-direction:column;gap:8px;border:1px solid #dbe6e3;border-radius:8px;padding:12px}}.image-options figure{{margin:0 0 10px}}.image-options figure img{{width:100%;height:180px;object-fit:contain;object-position:center}}.image-options .option-content{{width:100%}}.image-options .text{{text-align:center}}.reference{{margin-top:20px;background:#f0f8f5;border-left:3px solid #0f766e;padding:16px}}.hide-reference .reference{{display:none}}.notice{{padding:12px 16px;background:#fff8e9;border:1px solid #f0dfb9;border-radius:6px}}details{{margin-top:16px;font-size:13px;color:#6f6652}}.question{{scroll-margin-top:20px}}@media(max-width:1050px){{.image-options{{grid-template-columns:repeat(2,minmax(0,1fr))}}}}@media(max-width:820px){{.layout{{grid-template-columns:1fr;padding:16px}}aside{{position:static}}.numbers{{grid-template-columns:repeat(10,1fr)}}.question,.intro{{padding:20px}}}}@media print{{aside,.controls{{display:none}}.layout{{display:block;max-width:none;padding:0}}.question{{break-inside:avoid;border:0}}.intro{{border:0}}}}
</style></head><body><div class="layout"><aside><strong>题号导航</strong><div class="numbers">{navigation}</div><p class="muted">预览包 · 尚未入库<br>{count}题 / 每题2分 / {full_score}分</p><label class="controls"><input id="answers" type="checkbox" checked>显示答案与解析</label></aside><main><section class="intro"><h1>{heading}</h1><p>{introduction}</p><p class="notice">本包仅供导入前校对，尚未写入题库。题干与选项按Word终稿提取；原图保留用于溯源，表格转换为清晰配图；图示选项已分别整理。解析与出处保留在核对资料中，不写入学生题干或评分说明。</p>{selection_note}</section>{"".join(cards)}</main></div><script>document.getElementById('answers').addEventListener('change',function(){{document.body.classList.toggle('hide-reference',!this.checked)}});</script></body></html>"""


def package_readme():
    return """# 五年级科学A3图文对齐版导入预览包

当前状态：仅预览，未写入数据库。打开preview.html核对50题、配图、表格及参考答案。

- questions.json：50题结构化内容，每题2分；image.assetPath是包内路径，不是正式API的mediaId。
- assets/：25张Word原图、21张表格PNG，以及8张独立选项图片；两张原组合图仅作溯源，不在题目中重复显示。
- tables/：原表格单元格、列比例和生成PNG所用的本地HTML，便于核对。
- option-drawings/：第1题从原SVG分离的四个原图形，保留原path和transform，不含镜片名称或答案提示。
- manifest.json：原文件及图片摘要、每题原题号、共用材料复制记录、编辑解析和出处。

题干、选项与图表顺序以选定Word为准；旧JSON只补充标签、解析与出处。Q1每个选项只显示对应镜片图片，字母由选项编号呈现；Q5每个选项包含对应照片及原名称。题N图编号前缀删除，有意义的说明保留在图片下方；表格真实标题也保留为图注。Q26补充Q25比较数据，Q40补充Q39实验记录；均不包含前题选项和答案。其他共用材料复制到各小题，使以后单独组卷仍有完整情境。

将来正式导入时：确定归属教师 → 逐图A11上传 → 将assetPath替换为mediaId → 逐题A08保存 → 保存importKey与正式题目ID映射 → 按需A15还原50题100分试卷。当前工具没有HTTP或数据库写入能力。未提供单独解析／文档出处字段的内容保留在manifest，不擅自混进rubric。

原Word、参考答案及原JSON没有修改。只更新本生成目录前，请保留已填写的人工校对记录；使用构建器--overwrite会重建生成文件。
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source-root",
        type=Path,
        default=Path("/Users/zhangbenchley/Desktop/工作文档/期末出卷"),
    )
    parser.add_argument(
        "--output", type=Path, default=ROOT / "import-packages/grade5-science-a3-v1"
    )
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument(
        "--skip-table-render",
        action="store_true",
        help="Only for inspecting generated table HTML; not a complete package",
    )
    args = parser.parse_args()
    build(
        args.source_root,
        args.output,
        overwrite=args.overwrite,
        render=not args.skip_table_render,
    )


if __name__ == "__main__":
    main()
