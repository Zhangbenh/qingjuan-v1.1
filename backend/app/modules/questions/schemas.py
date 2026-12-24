"""Strict public question payloads; JSON numbers arrive as Decimal before validation."""

import re
from datetime import datetime
from decimal import Decimal, DecimalException
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator

from ...subjects import require_subject

QuestionType = Literal["single", "multiple", "judge", "blank", "essay"]
OptionId = Annotated[str, Field(min_length=1, max_length=16, pattern=r"^[A-Za-z0-9_-]+$")]
Zero = Annotated[int, Field(ge=0, le=0)]
TimeToken = Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z$")]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class TextBlock(StrictModel):
    type: Literal["text"]
    text: str = Field(max_length=50000)


class ImageBlock(StrictModel):
    type: Literal["image"]
    mediaId: UUID = Field(strict=False)
    alt: str = Field(default="", max_length=300)


Block = Annotated[TextBlock | ImageBlock, Field(discriminator="type")]
Blocks = Annotated[list[Block], Field(min_length=1, max_length=200)]


class Option(StrictModel):
    id: OptionId
    content: Blocks


class CommonContent(StrictModel):
    subject: str = Field(min_length=1, max_length=64)
    stem: Blocks
    rubric: str = Field(max_length=10000)
    explanation: str = Field(default="", max_length=10000)
    knowledgePointIds: list[Annotated[UUID, Field(strict=False)]] = Field(
        min_length=1, max_length=20
    )

    @field_validator("subject", mode="before")
    @classmethod
    def normalized_subject(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("subject")
    @classmethod
    def allowed_subject(cls, value):
        return require_subject(value)

    @field_validator("knowledgePointIds")
    @classmethod
    def unique_points(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("duplicate knowledge point")
        return value


class SingleContent(CommonContent):
    questionType: Literal["single"]
    options: list[Option] = Field(min_length=2, max_length=20)
    blankCount: Zero
    referenceAnswer: str = Field(min_length=1, max_length=16)


class MultipleContent(CommonContent):
    questionType: Literal["multiple"]
    options: list[Option] = Field(min_length=2, max_length=20)
    blankCount: Zero
    referenceAnswer: list[OptionId] = Field(min_length=1, max_length=20)


class JudgeContent(CommonContent):
    questionType: Literal["judge"]
    options: list[Option] = Field(max_length=0)
    blankCount: Zero
    referenceAnswer: Literal["true", "false"]


class BlankContent(CommonContent):
    questionType: Literal["blank"]
    options: list[Option] = Field(max_length=0)
    blankCount: int = Field(ge=1, le=999)
    referenceAnswer: list[Annotated[str, Field(max_length=20000)]] = Field(
        min_length=1, max_length=999
    )


class EssayContent(CommonContent):
    questionType: Literal["essay"]
    options: list[Option] = Field(max_length=0)
    blankCount: Zero
    referenceAnswer: str = Field(max_length=20000)


Content = Annotated[
    SingleContent | MultipleContent | JudgeContent | BlankContent | EssayContent,
    Field(discriminator="questionType"),
]


class QuestionCreateRequest(StrictModel):
    content: Content
    defaultScore: Decimal

    @field_validator("defaultScore", mode="before")
    @classmethod
    def exact_score(cls, value):
        if isinstance(value, bool) or not isinstance(value, (int, Decimal)):
            raise ValueError("score must be an exact JSON number")  # noqa: TRY004 -- Pydantic field rejection
        try:
            value = Decimal(value)
            valid = (
                value.is_finite()
                and 0 < value <= Decimal("999999.99")
                and value == value.quantize(Decimal("0.01"))
            )
        except DecimalException:
            raise ValueError("score decimal cannot be represented") from None
        if not valid:
            raise ValueError("score must be positive and have at most two decimal places")
        return value


class QuestionUpdateRequest(QuestionCreateRequest):
    expectedUpdatedAt: TimeToken

    @field_validator("expectedUpdatedAt")
    @classmethod
    def valid_timestamp(cls, value):
        datetime.fromisoformat(value)
        return value


class QuestionStatusRequest(StrictModel):
    status: Literal["active", "archived"]
    expectedUpdatedAt: TimeToken

    @field_validator("expectedUpdatedAt")
    @classmethod
    def valid_timestamp(cls, value):
        datetime.fromisoformat(value)
        return value


def strip_subject(value):
    return value.strip() if isinstance(value, str) else value


QuestionSubjectFilter = Annotated[
    str, Field(min_length=1, max_length=64), BeforeValidator(strip_subject)
]
QuestionStatusFilter = Literal["draft", "active", "archived", "all"]


class QuestionCatalogFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject: QuestionSubjectFilter | None = None
    status: QuestionStatusFilter = "all"


class QuestionFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    page: int = Field(default=1, ge=1)
    pageSize: int = Field(default=20, ge=1, le=100)
    keyword: str = Field(default="", max_length=100)
    questionType: QuestionType | None = None
    subject: QuestionSubjectFilter | None = None
    status: QuestionStatusFilter = "active"
    order: Literal["updated", "created"] = "updated"
    includeFace: bool = False
    includeRecentlyUsed: bool = False
    hideRecentlyUsed: bool = False
    exceptPaperId: UUID | None = None
    gradeLevel: int | None = Field(default=None, ge=1, le=12)
    knowledgeNodeIds: list[UUID] = Field(default_factory=list, max_length=100)
    knowledgeMatch: Literal["any", "all"] = "any"

    @field_validator("page", "pageSize", mode="before")
    @classmethod
    def integer_query(cls, value):
        if isinstance(value, str) and not re.fullmatch(r"[0-9]+", value):
            raise ValueError("integer query parameter required")
        return value

    @field_validator("includeFace", "includeRecentlyUsed", "hideRecentlyUsed", mode="before")
    @classmethod
    def boolean_query(cls, value):
        if isinstance(value, str) and value not in {"true", "false"}:
            raise ValueError("boolean query parameter required")
        return value

    @field_validator("exceptPaperId", mode="before")
    @classmethod
    def empty_paper(cls, value):
        return None if value in {None, ""} else value

    @field_validator("gradeLevel", mode="before")
    @classmethod
    def integer_grade(cls, value):
        if value is None or value == "":
            return None
        if isinstance(value, str) and not re.fullmatch(r"[0-9]+", value):
            raise ValueError("integer query parameter required")
        return value

    @field_validator("knowledgeNodeIds", mode="before")
    @classmethod
    def node_query(cls, value):
        if isinstance(value, str):
            return value.split(",") if value else []
        return value
