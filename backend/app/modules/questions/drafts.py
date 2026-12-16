"""Incomplete question payloads; the existing complete model remains strict for papers/imports."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, field_validator

from ...errors import ApiError
from ...subjects import require_subject
from .schemas import Block, OptionId, QuestionCreateRequest, QuestionType, StrictModel, TimeToken


class DraftOption(StrictModel):
    id: OptionId
    content: list[Block] = Field(default_factory=list, max_length=200)


class DraftContent(StrictModel):
    subject: str = Field(min_length=1, max_length=64)
    questionType: QuestionType | None = None
    stem: list[Block] = Field(default_factory=list, max_length=200)
    options: list[DraftOption] = Field(default_factory=list, max_length=20)
    blankCount: int | None = Field(default=None, ge=0, le=999)
    referenceAnswer: str | list[Annotated[str, Field(max_length=20000)]] | None = None
    rubric: str = Field(default="", max_length=10000)
    explanation: str = Field(default="", max_length=10000)
    knowledgePointIds: list[Annotated[UUID, Field(strict=False)]] = Field(
        default_factory=list, max_length=20
    )

    @field_validator("subject", mode="before")
    @classmethod
    def normalized_subject(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("subject")
    @classmethod
    def allowed_subject(cls, value):
        return require_subject(value)

    @field_validator("referenceAnswer")
    @classmethod
    def bounded_answer(cls, value):
        if (
            isinstance(value, str)
            and len(value) > 20000
            or isinstance(value, list)
            and len(value) > 999
        ):
            raise ValueError("Answer exceeds draft limits")
        return value

    @field_validator("knowledgePointIds")
    @classmethod
    def unique_points(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("Duplicate knowledge points")
        return value


class DraftQuestionCreateRequest(StrictModel):
    content: DraftContent
    defaultScore: Decimal | None = None

    @field_validator("defaultScore", mode="before")
    @classmethod
    def exact_score(cls, value):
        return None if value is None else QuestionCreateRequest.exact_score(value)


class QuestionCreateCommand(DraftQuestionCreateRequest):
    status: Literal["draft", "active"] = "active"


class QualityReviewRequest(StrictModel):
    expectedRevision: Annotated[UUID, Field(strict=False)]
    issueIds: list[Annotated[UUID, Field(strict=False)]] = Field(
        default_factory=list, max_length=60
    )
    confirmSource: bool = False
    note: str = Field(default="", max_length=1000)

    @field_validator("issueIds")
    @classmethod
    def unique_issues(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("Duplicate issue IDs")
        return value


class KnowledgeMatchingReview(StrictModel):
    runId: UUID = Field(strict=False)
    basedOnUpdatedAt: TimeToken

    @field_validator("basedOnUpdatedAt")
    @classmethod
    def valid_timestamp(cls, value):
        datetime.fromisoformat(value)
        return value


class DraftQuestionUpdateRequest(DraftQuestionCreateRequest):
    expectedUpdatedAt: TimeToken
    qualityReview: QualityReviewRequest | None = None
    knowledgeMatchingReview: KnowledgeMatchingReview | None = None

    @field_validator("expectedUpdatedAt")
    @classmethod
    def timestamp(cls, value):
        datetime.fromisoformat(value)
        return value


def validate_draft_content(content):
    from .content import media_ids

    ids = [option["id"] for option in content["options"]]
    if len(ids) != len(set(ids)) or len(media_ids(content)) > 4:
        raise ApiError(
            "INVALID_QUESTION",
            fields=[
                {
                    "field": "content",
                    "code": "invalid_draft",
                    "message": "选项编号不可重复，每题最多四张不同图片",
                }
            ],
        )
