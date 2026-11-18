"""Create an offline teacher preview beside, never inside, a V3 import ZIP.

Example:
  backend/.venv/bin/python tools/exam_import/preview_v3.py path/to/package \
    --output outputs/import-review.html --title '题目导入校对'

The package directory contains questions.json and assets/. This helper neither
imports records nor calls AI. Final ZIP validation uses the backend's parse_v3
and validate_v3 functions separately.
"""

from __future__ import annotations

import argparse
import base64
import html
import json
from decimal import Decimal
from pathlib import Path, PurePosixPath

LABELS = {"single": "单选题", "multiple": "多选题", "judge": "判断题", "blank": "填空题", "essay": "简答题"}


def escaped(value):
    return html.escape(str(value), quote=True)


def score_text(value):
    return format(Decimal(str(value)).normalize(), "f")


def answer_text(content):
    answer = content["referenceAnswer"]
    if content["questionType"] == "judge":
        return {"true": "正确", "false": "错误"}[answer]
    if content["questionType"] == "multiple":
        return "、".join(answer)
    if content["questionType"] == "blank":
        return "\n".join(f"第{index}空：{value}" for index, value in enumerate(answer, 1))
    return answer


class Preview:
    def __init__(self, source):
        self.source = Path(source).resolve()
        self.images = {}
        self.image_bytes = 0

    def image(self, name):
        if name not in self.images:
            posix = PurePosixPath(name)
            if "\\" in name or len(posix.parts) != 2 or posix.parts[0] != "assets" or posix.parts[1] in {".", ".."}:
                raise ValueError("Image must be a direct assets/ child")
            location = self.source.joinpath(*posix.parts)
            if location.is_symlink() or not location.resolve().is_relative_to(self.source):
                raise ValueError("Image is outside the package")
            data = location.read_bytes()
            if len(data) > 5 * 1024 * 1024:
                raise ValueError("Image exceeds 5 MiB")
            self.image_bytes += len(data)
            if len(self.images) >= 400 or self.image_bytes > 100 * 1024 * 1024:
                raise ValueError("Preview assets exceed V3 package limits")
            if data.startswith(b"\x89PNG\r\n\x1a\n"):
                mime = "image/png"
            elif data.startswith(b"\xff\xd8"):
                mime = "image/jpeg"
            elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
                mime = "image/webp"
            else:
                raise ValueError("Preview supports PNG, JPEG and WebP")
            self.images[name] = f"data:{mime};base64," + base64.b64encode(data).decode("ascii")
        return name

    def blocks(self, blocks):
        parts = []
        for block in blocks:
            if block["type"] == "text":
                parts.append(f'<p class="text">{escaped(block["text"])}</p>')
            elif block["type"] == "image":
                path = self.image(block["assetPath"])
                parts.append(f'<figure><img data-asset="{escaped(path)}" alt="{escaped(block.get("alt", ""))}"></figure>')
            else:
                raise ValueError("Unknown content block")
        return "".join(parts)

    def question(self, item, number):
        request, key = item["request"], item["importKey"]
        content = request["content"]
        if "knowledgePointIds" in content:
            raise ValueError("V3 omits knowledgePointIds")
        source = item.get("sourceNumber")
        source_label = f'原卷题号 {escaped(source)} · ' if source is not None else ""
        header = f'<header class="question-heading"><h2>第{number}题</h2><span>{LABELS[content["questionType"]]} · {score_text(request["defaultScore"])}分</span></header>'
        identity = f'<p class="question-source">{source_label}包内标识 {escaped(key)}</p>'
        options = "".join(
            f'<li data-option="{escaped(option["id"])}"><strong class="option-id">{escaped(option["id"])}.</strong><div class="option-content">{self.blocks(option["content"])}</div></li>'
            for option in content["options"]
        )
        option_list = f'<ol class="options">{options}</ol>' if options else ""
        blanks = f'<p class="blank-count">本题共{content["blankCount"]}空</p>' if content["questionType"] == "blank" else ""
        rubric = f'<div class="rubric"><strong>评分说明</strong><p>{escaped(content["rubric"])}</p></div>' if content["rubric"] else ""
        reference = f'<aside class="reference"><strong>参考答案</strong><p class="answer">{escaped(answer_text(content))}</p>{rubric}</aside>'
        return f'<article class="question" id="q{number:03}" data-import-key="{escaped(key)}">{header}{identity}<div class="stem">{self.blocks(content["stem"])}</div>{option_list}{blanks}{reference}</article>'


STYLE = """
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:#f3f7f6;color:#21383c;font:16px/1.8 -apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif}
main{max-width:1160px;margin:auto;padding:28px 32px 64px}.intro{padding:24px 28px;background:white;border:1px solid #dce6e2;border-radius:10px}h1{font-size:26px;line-height:1.45;margin:0 0 10px}h2{font-size:20px;margin:0}.intro p{margin:8px 0;color:#5f7679}.controls{display:flex;flex-wrap:wrap;align-items:center;gap:20px;margin-top:18px}.controls label{cursor:pointer}.numbers{display:flex;flex-wrap:wrap;gap:6px;margin-top:18px}.numbers a{min-width:34px;border:1px solid #cfe0db;border-radius:5px;text-align:center;text-decoration:none;color:#0f766e;background:#fbfdfc;padding:2px 6px}.question{background:white;border:1px solid #dce6e2;border-radius:10px;padding:24px 28px;margin-top:20px;scroll-margin-top:20px;overflow-wrap:anywhere}.question-heading{display:flex;justify-content:space-between;align-items:center;gap:16px}.question-heading span{font-size:14px;color:#0f766e;white-space:nowrap}.question-source{font-size:12px;color:#708689;margin:2px 0 18px}.text,.answer,.rubric p{white-space:pre-wrap;margin:10px 0}.stem>figure{margin:16px 0}figure{margin:8px 0;max-width:100%}img{display:block;max-width:100%;height:auto;margin:auto;max-height:480px;object-fit:contain}.options{list-style:none;padding:0;margin:16px 0;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}.options li{display:flex;gap:12px;min-width:0;border:1px solid #dce6e2;border-radius:7px;padding:12px 16px}.option-id{flex:none;color:#304a4e}.option-content{min-width:0;flex:1}.option-content>.text:first-child{margin-top:0}.option-content>.text:last-child{margin-bottom:0}.option-content img{max-height:300px}.reference{background:#f0f8f5;border-left:3px solid #0f766e;border-radius:5px;margin-top:20px;padding:14px 18px;font-size:15px}.reference>strong,.rubric>strong{font-size:14px;color:#0f766e}.rubric{border-top:1px solid #d7e8e1;margin-top:12px;padding-top:10px}.rubric p{margin-bottom:0}.hide-answers .reference{display:none}.blank-count{font-size:13px;color:#667f82}.source-note{font-size:13px}.footer{font-size:12px;color:#708689;margin:24px 0 0}
@media(max-width:760px){main{padding:16px}.question,.intro{padding:18px}.options{grid-template-columns:1fr}.question-heading{align-items:flex-start}}
@media print{body{background:white;font-size:12pt}main{max-width:none;padding:0}.intro{border:0;padding:0}.controls,.numbers,.footer{display:none}.question{break-inside:avoid;border-radius:0;margin-top:16px;padding:16px}.question-source{font-size:9pt}img{max-height:100mm}.options{gap:8px}}
"""


def build(source, output, *, title="题目导入包校对预览", notes=()):
    preview = Preview(source)
    document = json.loads((preview.source / "questions.json").read_text(), parse_float=Decimal)
    if document.get("version") != 3:
        raise ValueError("Only V3 packages are supported")
    questions = document["questions"]
    if not 1 <= len(questions) <= 100:
        raise ValueError("V3 requires 1-100 questions")
    total = sum((Decimal(str(item["request"]["defaultScore"])) for item in questions), Decimal(0))
    cards = "".join(preview.question(item, number) for number, item in enumerate(questions, 1))
    numbers = "".join(f'<a href="#q{i:03}" aria-label="第{i}题">{i}</a>' for i in range(1, len(questions) + 1))
    notes_html = "".join(f'<p class="source-note">{escaped(note)}</p>' for note in notes)
    images_json = json.dumps(preview.images, ensure_ascii=False).replace("<", "\\u003c")
    rendered = f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escaped(title)}</title><style>{STYLE}</style></head><body><main><section class="intro"><h1>{escaped(title)}</h1><p>共{len(questions)}题 · 分值合计{score_text(total)}分 · ZIP版本3</p><p>本页用于教师校对。上传后由系统匹配知识点，仍须逐题确认。</p>{notes_html}<p class="source-note">包编号：{escaped(document["packageId"])}</p><div class="controls"><label><input type="checkbox" id="answers" checked> 显示参考答案与评分说明</label></div><nav class="numbers" aria-label="题号导航">{numbers}</nav></section>{cards}<p class="footer">此预览内嵌全部题图，不读取网络，不提交数据。上传ZIP只包含questions.json及assets图片。</p></main><script>const pictures={images_json};document.querySelectorAll('img[data-asset]').forEach(image=>{{image.src=pictures[image.dataset.asset];}});document.getElementById('answers').addEventListener('change',event=>{{document.body.classList.toggle('hide-answers',!event.target.checked);}});</script></body></html>'''
    destination = Path(output).resolve()
    if destination.is_relative_to(preview.source):
        raise ValueError("Preview must be outside the import package directory")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(rendered)
    return {"preview": str(destination), "questionCount": len(questions), "mediaCount": len(preview.images), "fullScore": score_text(total), "offline": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--title", default="题目导入包校对预览")
    parser.add_argument("--note", action="append", default=[])
    arguments = parser.parse_args()
    print(json.dumps(build(arguments.source, arguments.output, title=arguments.title, notes=arguments.note), ensure_ascii=False))


if __name__ == "__main__":
    main()
