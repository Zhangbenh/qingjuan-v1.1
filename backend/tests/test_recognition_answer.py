"""Answer inference is separate from source transcription and remains a suggestion."""

import json
from copy import deepcopy
from dataclasses import replace

import httpx
import pytest

from app.modules.question_recognitions.answer import validate_answer
from app.modules.question_recognitions.provider import VISION_PROMPT, QwenProvider


def content(kind="single", count=0):
    return {
        "questionType": kind,
        "options": [{"id": name, "content": []} for name in "ABCD"],
        "blankCount": count,
    }


@pytest.mark.parametrize(
    ("kind", "answer", "count"),
    [
        ("single", "C", 0),
        ("multiple", ["A", "C"], 0),
        ("judge", "true", 0),
        ("judge", "false", 0),
        ("blank", ["温度", "质量"], 2),
        ("essay", "使用平板手推车运输书本。", 0),
    ],
)
def test_five_types_validate_without_mutating_inputs(kind, answer, count):
    question = content(kind, count)
    payload = {"referenceAnswer": answer, "reason": "依据题目条件推断，待教师核对。"}
    before = deepcopy((question, payload))
    validated = validate_answer(question, payload)
    assert validated == payload
    assert (question, payload) == before
    if isinstance(answer, list):
        validated["referenceAnswer"].append("不应修改原始输入")
        assert (question, payload) == before


@pytest.mark.parametrize(
    ("kind", "answer", "count"),
    [
        ("single", "E", 0),
        ("single", "C ", 0),
        ("single", ["C"], 0),
        ("multiple", [], 0),
        ("multiple", ["A", "A"], 0),
        ("multiple", ["E"], 0),
        ("multiple", "A,C", 0),
        ("judge", True, 0),
        ("judge", "正确", 0),
        ("blank", ["一空"], 2),
        ("blank", [""], 1),
        ("blank", ["答案"], None),
        ("blank", ["答案"], True),
        ("essay", " ", 0),
        ("essay", "答" * 20001, 0),
        (None, "C", 0),
        (["single"], "C", 0),
    ],
)
def test_bad_answers_cannot_become_reference_answers(kind, answer, count):
    assert (
        validate_answer(content(kind, count), {"referenceAnswer": answer, "reason": "理由"}) is None
    )


def test_explicit_unknown_retains_explanation_and_reason_is_required():
    assert validate_answer(
        content(), {"referenceAnswer": None, "reason": "图片选项被遮挡，无法判断。"}
    ) == {"referenceAnswer": None, "reason": "图片选项被遮挡，无法判断。"}
    for payload in [
        None,
        [],
        {"referenceAnswer": "C"},
        {"referenceAnswer": "C", "reason": ""},
        {"referenceAnswer": "C", "reason": "长" * 1501},
        {"referenceAnswer": "C", "reason": "理由", "defaultScore": 5},
    ]:
        assert validate_answer(content(), payload) is None


def test_invalid_choice_context_is_rejected():
    for options in [None, [], [{"id": "A"}, {"id": "A"}], [{"id": ["A"]}, {"id": "B"}]]:
        question = content()
        question["options"] = options
        assert validate_answer(question, {"referenceAnswer": "A", "reason": "理由"}) is None


def test_solve_has_image_and_question_but_no_claimed_extracted_answer(settings):
    requests = []

    def handle(request):
        requests.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": '{"referenceAnswer":"C","reason":"平坦宽通道适合用手推车运输大量书本。"}'
                        },
                    }
                ]
            },
        )

    provider = QwenProvider(
        replace(settings, ai_api_key="synthetic-test-key"), transport=httpx.MockTransport(handle)
    )
    question = content()
    answer = provider.solve(b"mock-image", "image/png", question)
    assert answer["referenceAnswer"] == "C" and len(requests) == 1
    messages = requests[0]["messages"]
    assert messages[1]["content"][0]["image_url"]["url"].startswith("data:image/png;base64,")
    assert json.loads(messages[1]["content"][1]["text"]) == {"question": question}
    assert "不以“原图没有印刷答案”为由直接放弃" in messages[0]["content"]
    assert "referenceAnswer=null并在reason说明" in messages[0]["content"]
    assert "应尝试解题" in VISION_PROMPT
