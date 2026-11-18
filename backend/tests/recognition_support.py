"""Synthetic provider and explicitly disposable browser factory; never enabled in production."""

from __future__ import annotations

import copy
import os
from dataclasses import replace
from decimal import Decimal

import pytest
from psycopg.conninfo import conninfo_to_dict

from app.config import Settings
from app.main import create_app as production_app

from .knowledge_support import POINT_A, kid

BOOK_ID = kid("sciencebook")


@pytest.fixture(name="settings")
def recognition_settings(settings):
    """Only archived feature tests explicitly opt into its preserved implementation."""
    return replace(settings, recognition_archived=False)


def vision_result(kind="single", *, images=True, score=Decimal("2.5")):
    blocks = [{"type": "text", "text": "观察实验，记录物体的变化。"}]
    if images:
        blocks.append({"type": "image", "regionId": "figure-1", "alt": "原图配图"})
    options = (
        [
            {"id": "A", "content": [{"type": "text", "text": "观察结果甲"}]},
            {"id": "B", "content": [{"type": "text", "text": "观察结果乙"}]},
        ]
        if kind in {"single", "multiple"}
        else []
    )
    return {
        "singleQuestion": True,
        "unsupportedReason": None,
        "question": {
            "questionType": kind,
            "stem": blocks,
            "options": options,
            "blankCount": 2 if kind == "blank" else 0,
            "referenceAnswer": {
                "single": "A",
                "multiple": ["A", "B"],
                "judge": "true",
                "blank": ["温度", "质量"],
                "essay": "观察并记录变化。",
            }[kind],
            "rubric": "按观察记录评分。",
            "defaultScore": score,
        },
        "regions": [{"id": "figure-1", "bbox": [0, 0, 1, 1], "alt": "原图配图"}] if images else [],
        "answerSource": "ai_suggested",
        "warnings": ["本结果仅用于隔离测试，需教师核对。"],
    }


def inline_vision_result(kind="single", *, score=Decimal("2.5")):
    """Current internal format keeps coordinates at each image's actual position."""
    result = vision_result(kind, score=score)
    regions = {region["id"]: region for region in result.pop("regions")}
    groups = [result["question"]["stem"], *(o["content"] for o in result["question"]["options"])]
    for group in groups:
        for block in group:
            if block["type"] == "image":
                block["bbox"] = regions[block.pop("regionId")]["bbox"]
    return result


class FakeProvider:
    configured = True

    def __init__(self, results=None):
        self.results = list(results or [vision_result()])
        self.calls = 0
        self.match_calls = 0
        self.solve_calls = 0
        self.solve_hook = None
        self.review_calls = 0
        self.correct_calls = 0
        self.review_hook = None
        self.correct_hook = None
        self.recognize_hook = None
        self.match_hook = None
        self.failure = None

    def recognize(self, data, mime):
        self.calls += 1
        if self.recognize_hook:
            self.recognize_hook()
        if self.failure:
            raise self.failure
        result = self.results[min(self.calls - 1, len(self.results) - 1)]
        if isinstance(result, Exception):
            raise result
        return copy.deepcopy(result)

    def match(self, text, candidates, *, visual_observations=None, evidence_anchors=None):
        self.match_calls += 1
        self.visual_observations = visual_observations
        self.evidence_anchors = evidence_anchors
        if self.match_hook:
            return self.match_hook(text, candidates)
        candidate = next((c for c in candidates if c["pointId"] == str(POINT_A)), None)
        return {
            "suggestions": [
                {
                    "pointId": candidate["pointId"],
                    "reason": "题干要求观察和记录。",
                    "evidence": "观察实验",
                }
            ]
            if candidate
            else []
        }

    def solve(self, data, mime, content):
        self.solve_calls += 1
        if self.solve_hook:
            return self.solve_hook(data, mime, content)
        return {"referenceAnswer": None, "reason": "隔离样例未提供可确认的解答，请教师校对。"}

    def review(self, data, mime, content, regions, observations=None, suggestions=None, **kwargs):
        self.review_calls += 1
        if self.review_hook:
            return self.review_hook(data, mime, content, regions)
        return {"issues": []}

    def correct(self, data, mime, content, issues, regions, **kwargs):
        self.correct_calls += 1
        if self.correct_hook:
            return self.correct_hook(data, mime, content, issues, regions)
        return {"edits": []}


def create_app():
    if os.getenv("QINGJUAN_E2E_DISPOSABLE") != "1":
        raise RuntimeError("Recognition fixture requires a disposable browser environment")
    settings = replace(Settings.from_env(), recognition_archived=False, recognition_enabled=True)
    if not conninfo_to_dict(settings.db_dsn).get("dbname", "").startswith("qingjuan_verify_"):
        raise RuntimeError("Recognition fixture refuses a non-verification database")
    app = production_app(settings)
    app.state.recognitions.provider = FakeProvider()
    return app
