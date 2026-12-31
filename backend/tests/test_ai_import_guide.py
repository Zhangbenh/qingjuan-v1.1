"""MCP guide stays aligned with the real question validators."""

from __future__ import annotations

import json
import re
from decimal import Decimal

from pydantic import TypeAdapter

from app.modules.ai_import.guide import CONFIRM_RULE, GUIDE, GUIDE_URI, INSTRUCTIONS
from app.modules.ai_import.schemas import ClientBatchId, ImportKey, QuestionSubmitRequest
from app.modules.questions.content import validate_content
from app.modules.questions.schemas import Content, QuestionCreateRequest

from .test_ai_import import BOOK

CONTENT = TypeAdapter(Content)
BATCH_ID = TypeAdapter(ClientBatchId)
IMPORT_KEY = TypeAdapter(ImportKey)
JSON_BLOCK = re.compile(r"```json\n(.*?)```", re.DOTALL)


def _guide_json_blocks():
    return [json.loads(block, parse_float=Decimal) for block in JSON_BLOCK.findall(GUIDE)]


def test_guide_examples_pass_real_validators():
    blocks = _guide_json_blocks()
    examples = [block for block in blocks if isinstance(block, dict) and "content" in block]
    images = [block for block in blocks if isinstance(block, list)]
    assert {item["content"]["questionType"] for item in examples} == {
        "single",
        "multiple",
        "judge",
        "blank",
        "essay",
    }
    assert len(examples) == 5
    assert len(images) == 1
    for item in examples:
        parsed = QuestionCreateRequest.model_validate(item)
        content = parsed.content.model_dump(mode="json")
        validate_content(content)
        QuestionSubmitRequest.model_validate(
            {
                "clientBatchId": "2026-12-31-五上第三单元-01",
                "bookId": str(BOOK),
                "importKey": "q01",
                "sourceNote": "五年级科学练习第1题",
                "defaultScore": item["defaultScore"],
                "content": item["content"],
            }
        )
    image_content = {**examples[0]["content"], "stem": images[0]}
    parsed = CONTENT.validate_python(image_content).model_dump(mode="json")
    validate_content(parsed)
    BATCH_ID.validate_python("2026-12-31-五上第三单元-01")
    IMPORT_KEY.validate_python("q01")
    assert CONFIRM_RULE in INSTRUCTIONS
    assert GUIDE_URI in INSTRUCTIONS
    assert CONFIRM_RULE in GUIDE
    assert "待重新封批" in INSTRUCTIONS
    assert "needs_reseal" in GUIDE
    assert "重新 `seal_batch`" in GUIDE
