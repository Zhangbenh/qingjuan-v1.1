"""Select local candidates and check which AI suggestions may be prefilled."""

import re
from collections import Counter
from math import log, sqrt

SHORTLIST_SIZE = 24
IMAGE_REVIEW = "题目含配图，请结合原图核对推荐的知识点。"
EVIDENCE_REVIEW = "暂时无法核对完整的题面依据，请确认所考查的知识点。"

# Compare nearby points from the 2026 science catalog using their stable IDs.
IMAGE_MATCHING_BOUNDARIES = {
    # 月球车结构与任务环境的适应
    "aa42c183-833e-58c0-a2f7-3fd3804cb4fe": (
        "问车轮、悬架、相机或供能结构怎样适应月面环境或执行任务时选本点。"
        "只问光能如何转为给电动机供电的电能时，优先比较太阳能小车的动力链。"
    ),
    # 太阳能小车的组装与动力链
    "7182b8a5-6e7c-58ea-9975-eb3a99e4221c": (
        "问哪一部件接收光并向电动机供电，或问供能、电机与车轮的连接及传动时选本点。"
        "题面出现月球小车不等于在考查结构如何适应月面环境。"
    ),
    # 摩擦力的产生与阻碍作用
    "9011e424-f747-52fa-aac7-2e7543f5dac6": (
        "问摩擦力是否存在、如何产生、阻碍什么运动时选本点。单纯解释题干里的阻碍一词不构成独立考查。"
    ),
    # 匀速拉动时摩擦力的测量
    "4870772a-854e-52e7-aa17-6fc980f88310": (
        "问为什么、何时或怎样用拉力读数表示摩擦力时选本点。"
        "题干给出匀速测法供比较结果时，该测法属于解题依据。"
    ),
    # 接触面粗糙程度与摩擦力
    "49957748-43d3-5760-85a8-46a31c63c894": (
        "问轮面粗糙程度怎样影响摩擦力，并能确认同地面、同载重、车轮锁止且只改变轮面时选本点。"
        "只问哪组读数较大或改用木块、没有问及粗糙程度的影响时，请说明与教材考点的差异。"
    ),
}


def evidence_sources(question):
    sources = {}

    def add(blocks, prefix, label):
        for index, block in enumerate(blocks, start=1):
            ref = f"{prefix}{index}"
            if block["type"] == "text" and block["text"].strip():
                sources[ref] = {"type": "text", "text": block["text"], "label": label}
            elif block["type"] == "image":
                sources[ref] = {"type": "image", "mediaId": block["mediaId"], "label": label}

    add(question.get("stem", []), "S", "题干")
    kind, answer = question.get("questionType"), question.get("referenceAnswer")
    if kind in {"single", "multiple"}:
        selected = {answer} if isinstance(answer, str) else set(answer or [])
        for option in question.get("options", []):
            if option["id"] in selected:
                add(option["content"], f"O{option['id']}", f"正确选项 {option['id']}")
    elif kind in {"blank", "essay"} and answer:
        values = answer if isinstance(answer, list) else [answer]
        add([{"type": "text", "text": text} for text in values], "A", "参考答案")
    if rubric := question.get("rubric"):
        add([{"type": "text", "text": rubric}], "R", "评分说明")
    return sources


def text_grams(text):
    words = re.findall(r"[\u3400-\u9fff]+|[a-z0-9]+", text.lower())
    return {
        word[index : index + size]
        for word in words
        for size in (2, 3)
        for index in range(len(word) - size + 1)
    }


def shortlist(candidates, sources, *, has_images):
    if has_images or len(candidates) <= SHORTLIST_SIZE:
        return candidates
    query = text_grams(" ".join(source.get("text", "") for source in sources.values()))
    if not query:
        return candidates
    indexed, frequency = [], Counter()
    for candidate in candidates:
        name = text_grams(candidate["path"][-1])
        scope = text_grams(
            " ".join(
                (
                    candidate["path"][-2],
                    candidate.get("description") or "",
                    candidate.get("contentScope") or "",
                )
            )
        )
        frequency.update(name | scope)
        indexed.append((candidate["knowledgePointId"], name, scope))
    weights = {
        term: 1 + log((len(candidates) + 1) / (count + 1)) for term, count in frequency.items()
    }

    def relevance(row):
        _, name, scope = row
        score = 2 * sum(weights[term] for term in sorted(query & name))
        score += sum(weights[term] for term in sorted(query & scope))
        return score / sqrt(max(1, len(name | scope)))

    ranked = sorted(indexed, key=relevance, reverse=True)
    _, top_name, top_scope = ranked[0]
    if len(query & (top_name | top_scope)) < 2:
        return candidates
    selected = {point for point, _, _ in ranked[:SHORTLIST_SIZE]}
    return [item for item in candidates if item["knowledgePointId"] in selected]


def verified_quote(text, excerpt):
    source, quote = "".join(text.split()), "".join(excerpt.split())
    parts = [part for part in re.split(r"\.{3,}|…+", quote) if part]
    if not parts:
        return False
    position = 0
    for part in parts:
        index = source.find(part, position)
        if index < 0:
            return False
        position = index + len(part)
    return True


def review_recommendations(result, sources, *, has_images):
    complete = True
    for suggestion in result["suggestions"]:
        evidence, has_text = [], False
        for line in suggestion["evidence"].splitlines():
            ref, separator, raw = line.partition("|")
            source, quote = sources.get(ref.strip()), raw.strip()
            if not separator or not source or not quote:
                complete = False
            elif source["type"] == "text" and verified_quote(source["text"], quote):
                has_text |= len("".join(quote.split())) >= 4 or (
                    ref.startswith(("O", "A"))
                    and quote == source["text"].strip()
                    and len(quote) >= 2
                )
                evidence.append(f"{source['label']}：{quote}")
            elif source["type"] == "image":
                evidence.append(f"{source['label']}配图（AI 观察）：{quote}")
            else:
                complete = False
        complete &= has_text
        suggestion["evidence"] = "\n".join(evidence)[:1000] or EVIDENCE_REVIEW

    review = ([IMAGE_REVIEW] if has_images else []) + ([EVIDENCE_REVIEW] if not complete else [])
    result["warnings"] = list(dict.fromkeys([*review, *result["warnings"]]))[:20]
    eligible = not result["warnings"]
    for suggestion in result["suggestions"]:
        suggestion["autoFillEligible"] = eligible
    return result
