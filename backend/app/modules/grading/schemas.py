import re
from decimal import Decimal, DecimalException
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..questions.schemas import StrictModel
from ..student_tasks.schemas import QueryBoolean

Identifier = Annotated[UUID, Field(strict=False)]


class AnswerFilters(StrictModel):
    includeExplanation: QueryBoolean = False


class QueueFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["student", "question"] = "student"
    classId: Identifier | None = None
    paperItemId: Identifier | None = None
    reviewStatus: Literal["pending", "graded", "all"] = "pending"
    pageSize: int = Field(default=20, ge=1, le=100)
    cursor: str | None = Field(default=None, min_length=1, max_length=4096)
    after: Identifier | None = None

    @field_validator("pageSize", mode="before")
    @classmethod
    def integer_query(cls, value):
        if isinstance(value, str) and not re.fullmatch(r"[0-9]+", value):
            raise ValueError("integer query required")
        return value

    @model_validator(mode="after")
    def correct_scope(self):
        if (self.mode == "question") != (self.paperItemId is not None):
            raise ValueError("question mode requires paperItemId; student mode rejects it")
        if self.cursor is not None and self.after is not None:
            raise ValueError("cursor and after are mutually exclusive")
        return self


def exact_score(value):
    if isinstance(value, bool) or not isinstance(value, (int, Decimal)):
        raise ValueError("score must be an exact JSON number")  # noqa: TRY004 -- request validation
    try:
        score = Decimal(value)
        if (
            not score.is_finite()
            or not 0 <= score <= Decimal("999999.99")
            or score != score.quantize(Decimal("0.01"))
        ):
            raise ValueError("score range or precision is invalid")
    except DecimalException:
        raise ValueError("score cannot be represented") from None
    return score


class ConfirmGradeRequest(StrictModel):
    score: Decimal
    comment: str = Field(max_length=10000)
    expectedVersion: int = Field(ge=1, le=9223372036854775806)

    @field_validator("score", mode="before")
    @classmethod
    def valid_score(cls, value):
        return exact_score(value)


class SaveGradingDraftRequest(StrictModel):
    score: Decimal | None
    comment: str = Field(max_length=10000)
    expectedVersion: int = Field(ge=1, le=9223372036854775806)

    @field_validator("score", mode="before")
    @classmethod
    def valid_score(cls, value):
        return None if value is None else exact_score(value)


class DiscardFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expectedVersion: int = Field(ge=1, le=9223372036854775806)

    @field_validator("expectedVersion", mode="before")
    @classmethod
    def integer_query(cls, value):
        if isinstance(value, str) and not re.fullmatch(r"[0-9]+", value):
            raise ValueError("integer query required")
        return value
