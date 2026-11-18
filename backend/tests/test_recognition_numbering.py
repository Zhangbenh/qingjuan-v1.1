from copy import deepcopy

import pytest

from app.modules.question_recognitions.numbering import clean_numbering


def content(text, option="A.背篓"):
    return {
        "stem": [
            {"type": "text", "text": text},
            {"type": "text", "text": "2.保留正文中的步骤编号"},
        ],
        "options": [
            {
                "id": "A",
                "content": [{"type": "image", "mediaId": "same"}, {"type": "text", "text": option}],
            }
        ],
    }


@pytest.mark.parametrize("prefix", ["5.", "5．", "5、", "(5)", "（5）", "第5题：", "（ ）5."])
def test_source_number_removed_without_mutating_raw(prefix):
    raw = content(prefix + "要搬运大量书本。")
    before = deepcopy(raw)
    got = clean_numbering(raw)
    assert got["stem"][0]["text"] == "要搬运大量书本。"
    assert got["stem"][1]["text"] == "2.保留正文中的步骤编号"
    assert got["options"][0]["content"][1]["text"] == "背篓"
    assert raw == before


@pytest.mark.parametrize(
    "text", ["5.0克的物体", "2026年的实验", "5毫米的刻度", "图5中的器材", "1/2杯水"]
)
def test_quantities_and_inner_identifiers_survive(text):
    assert clean_numbering(content(text))["stem"][0]["text"] == text


def test_picture_only_option_has_no_repeated_letter_and_keeps_image():
    got = clean_numbering(content("题干", "A"))
    assert got["options"][0]["content"] == [{"type": "image", "mediaId": "same"}]


def test_only_matching_option_label_is_stripped():
    assert (
        clean_numbering(content("题干", "B.不是本选项编号"))["options"][0]["content"][1]["text"]
        == "B.不是本选项编号"
    )


def test_parenthesized_operand_is_not_a_source_number():
    assert clean_numbering(content("(5)×3等于多少？"))["stem"][0]["text"] == "(5)×3等于多少？"


def test_numeric_option_id_does_not_consume_decimal_value():
    raw = {
        "stem": [{"type": "text", "text": "选择长度"}],
        "options": [{"id": "1", "content": [{"type": "text", "text": "1.5米"}]}],
    }
    assert clean_numbering(raw)["options"][0]["content"][0]["text"] == "1.5米"
