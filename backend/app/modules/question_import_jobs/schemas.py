"""V3 retains all complete-question rules except the as-yet-unselected knowledge IDs."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..questions.schemas import (
    BlankContent,
    EssayContent,
    JudgeContent,
    MultipleContent,
    QuestionCreateRequest,
    SingleContent,
    StrictModel,
)


class V3Single(SingleContent):
    knowledgePointIds: list[UUID] = Field(default_factory=list, max_length=0)


class V3Multiple(MultipleContent):
    knowledgePointIds: list[UUID] = Field(default_factory=list, max_length=0)


class V3Judge(JudgeContent):
    knowledgePointIds: list[UUID] = Field(default_factory=list, max_length=0)


class V3Blank(BlankContent):
    knowledgePointIds: list[UUID] = Field(default_factory=list, max_length=0)


class V3Essay(EssayContent):
    knowledgePointIds: list[UUID] = Field(default_factory=list, max_length=0)


class V3QuestionRequest(QuestionCreateRequest):
    content: Annotated[
        V3Single | V3Multiple | V3Judge | V3Blank | V3Essay, Field(discriminator="questionType")
    ]


class JobFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    page: int = Field(default=1, ge=1)
    pageSize: int = Field(default=20, ge=1, le=100)
    bookId: UUID | None = None
    status: Literal["queued", "running", "completed", "partially_failed", "failed"] | None = None

    @field_validator("page", "pageSize", mode="before")
    @classmethod
    def numeric_query(cls, value):
        if isinstance(value, str) and (not value.isascii() or not value.isdecimal()):
            raise ValueError("integer query required")
        return value


class JobRunRequest(StrictModel):
    requestId: UUID = Field(strict=False)
    action: Literal["retry_failed", "rematch"]
    importKeys: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(
        default_factory=list, max_length=100
    )

    @field_validator("importKeys")
    @classmethod
    def unique_keys(cls, values):
        if len(set(values)) != len(values):
            raise ValueError("duplicate import keys")
        return values
