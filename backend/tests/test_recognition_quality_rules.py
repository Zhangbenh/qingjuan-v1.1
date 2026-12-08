"""Source-derived edge cases and rule boundaries; no private images or model calls."""

from copy import deepcopy
from uuid import UUID

import pytest

from app.modules.question_recognitions.numbering import clean_numbering
from app.modules.question_recognitions.quality_rules import content_hash, rule_issues


def microscope(stem="）17.小科正在进行图中的操作。对这一操作及其后续步骤，判断正确的是______。"):
    return {
        "questionType": "single",
        "subject": "科学",
        "stem": [
            {"type": "text", "text": stem},
            {"type": "image", "mediaId": "source-picture", "alt": "题干配图"},
            {"type": "text", "text": "题 17 图 显微镜操作照片"},
        ],
        "options": [
            {"id": name, "content": [{"type": "text", "text": text}]}
            for name, text in [
                ("A", "A.正在对光，完成后直接画出细胞图"),
                ("B", "B.正在对光，完成后把玻片标本放上载物台"),
                ("C", "C.正在装片，完成后重新安放显微镜"),
                ("D", "D.正在调焦，完成后取下标本再对光"),
            ]
        ],
        "blankCount": 0,
        "referenceAnswer": "B",
        "rubric": "",
        "knowledgePointIds": ["same-point"],
    }


@pytest.mark.parametrize("prefix", ["）17.", ")17.", "） 17．", ") 17、", "（ ）17.", "( )17."])
def test_orphan_answer_box_and_source_number_are_removed(prefix):
    raw = microscope(prefix + "小科正在进行图中的操作。")
    before = deepcopy(raw)
    got = clean_numbering(raw)
    assert got["stem"][0]["text"] == "小科正在进行图中的操作。"
    assert got["stem"][2]["text"] == "显微镜操作照片"
    assert got["referenceAnswer"] == "B" and got["knowledgePointIds"] == ["same-point"]
    assert got["options"][0]["content"][0]["text"] == "正在对光，完成后直接画出细胞图"
    assert raw == before


@pytest.mark.parametrize(
    "caption",
    [
        "题17图 显微镜操作照片",
        "题 17 图 显微镜操作照片",
        "（题17图） 显微镜操作照片",
        "图17：显微镜操作照片",
    ],
)
def test_caption_locator_is_removed_but_real_caption_retained(caption):
    raw = microscope("题干")
    raw["stem"][2]["text"] = caption
    got = clean_numbering(raw)
    assert got["stem"][2]["text"] == "显微镜操作照片"


def test_caption_label_only_is_removed_and_image_preserved():
    raw = microscope("题干")
    raw["stem"][2]["text"] = "题17图"
    assert clean_numbering(raw)["stem"] == raw["stem"][:2]


@pytest.mark.parametrize(
    "caption", ["根据题17图判断", "图5中的器材", "图1.2所示器材", "图1-2 器材", "题干中有17幅图"]
)
def test_caption_references_and_decimal_figures_are_not_corrupted(caption):
    raw = microscope("题干")
    raw["stem"][2]["text"] = caption
    assert clean_numbering(raw)["stem"][2]["text"] == caption


def test_caption_like_text_without_adjacent_image_remains_untouched():
    raw = microscope("题干")
    raw["stem"] = [raw["stem"][0], raw["stem"][2]]
    assert clean_numbering(raw)["stem"][1]["text"] == "题 17 图 显微镜操作照片"


@pytest.mark.parametrize(
    "text",
    ["(5)×3等于多少", "5.0克的物体", "2026年的实验", "5毫米的刻度", "图5中的器材", "1/2杯水"],
)
def test_question_data_and_math_are_not_source_labels(text):
    raw = microscope(text)
    assert clean_numbering(raw)["stem"][0]["text"] == text
    issues = rule_issues(raw)
    assert not any(i["field"] == "stem.0.text" for i in issues)


def test_raw_artifacts_have_stable_field_local_blocking_issues():
    raw = microscope()
    issues = rule_issues(raw)
    assert {i["code"] for i in issues} == {
        "SOURCE_NUMBER_REMAINS",
        "CAPTION_NUMBER_REMAINS",
        "OPTION_LABEL_DUPLICATE",
    }
    assert any(i["field"] == "stem.0.text" and i["code"] == "SOURCE_NUMBER_REMAINS" for i in issues)
    assert any(
        i["field"] == "stem.2.text" and i["code"] == "CAPTION_NUMBER_REMAINS" for i in issues
    )
    assert any(
        i["field"] == "options.A.content.0.text" and i["location"] == "option:A" for i in issues
    )
    assert issues == rule_issues(deepcopy(raw))
    for issue in issues:
        UUID(issue["id"])
        assert (
            issue["severity"] == "blocking" and issue["requiresEdit"] and issue["state"] == "open"
        )
    assert rule_issues(clean_numbering(raw)) == []


def test_unmatched_closing_parenthesis_cannot_silently_pass():
    raw = clean_numbering(microscope("）小科正在观察"))
    issue = rule_issues(raw)[0]
    assert issue["code"] == "ORPHAN_PREFIX" and issue["requiresEdit"]


def test_issue_identity_changes_only_with_its_evidence():
    raw = microscope()
    before = rule_issues(raw)
    raw["defaultScore"] = 10
    raw["knowledgePointIds"] = ["other"]
    assert rule_issues(raw) == before
    raw["options"][0]["content"][0]["text"] = "A.新的选项内容"
    after = rule_issues(raw)
    a_before = next(i for i in before if i["field"] == "options.A.content.0.text")
    a_after = next(i for i in after if i["field"] == "options.A.content.0.text")
    assert a_before["id"] != a_after["id"]
    assert (
        next(i for i in before if i["field"] == "stem.0.text")["id"]
        == next(i for i in after if i["field"] == "stem.0.text")["id"]
    )


def test_content_hash_ignores_score_and_curriculum_projection_but_not_answer_or_picture():
    raw = clean_numbering(microscope())
    digest = content_hash(raw)
    raw.update(
        defaultScore=10,
        knowledgePointIds=["other"],
        knowledgeGroups={"book": "different"},
        knowledgeTags=["tag"],
        explanation="只改解析不影响内容哈希",
    )
    assert content_hash(raw) == digest
    raw["explanation"] = ""
    assert content_hash(raw) == digest
    raw["referenceAnswer"] = "A"
    assert content_hash(raw) != digest
    raw["referenceAnswer"] = "B"
    raw["stem"][1]["mediaId"] = "different-picture"
    assert content_hash(raw) != digest


def test_letter_only_choice_beside_source_picture_needs_explicit_source_review():
    raw = clean_numbering(microscope())
    raw["options"][0]["content"] = [{"type": "text", "text": "A"}]
    issues = rule_issues(raw)
    assert len(issues) == 1 and issues[0]["code"] == "OPTION_CONTENT_UNRESOLVED"
    assert issues[0]["field"] == "options.A.content" and not issues[0]["requiresEdit"]


def test_visual_uncertainty_remains_explicit_and_overstatement_is_flagged():
    raw = clean_numbering(microscope())
    observations = [
        {
            "id": "obs-1",
            "location": "stem",
            "text": "疑似正在调节反光镜或聚光器。",
            "mediaIds": ["source-picture"],
        }
    ]
    suggestions = [
        {"pointId": "p1", "reason": "视觉观察确认操作为对光。", "evidenceSource": "printed_text"}
    ]
    before = deepcopy((raw, observations, suggestions))
    issues = rule_issues(raw, observations, suggestions)
    assert {i["code"] for i in issues} == {
        "VISUAL_EVIDENCE_UNCERTAIN",
        "KNOWLEDGE_CERTAINTY_OVERSTATED",
    }
    assert all(i["severity"] == "blocking" and not i["requiresEdit"] for i in issues)
    assert (raw, observations, suggestions) == before


def test_request_for_teacher_confirmation_is_not_an_overstatement():
    raw = clean_numbering(microscope())
    observations = [{"id": "obs-1", "location": "stem", "text": "图片中疑似正在对光。"}]
    suggestions = [{"pointId": "p1", "reason": "需要教师对照原图确认操作后再选用。"}]
    assert {i["code"] for i in rule_issues(raw, observations, suggestions)} == {
        "VISUAL_EVIDENCE_UNCERTAIN"
    }
