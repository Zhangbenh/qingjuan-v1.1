from typing import Annotated, Literal
from uuid import UUID

from pydantic import BeforeValidator, Field

from ..questions.schemas import StrictModel
from ..tasks.schemas import PageFilters

Identifier = Annotated[UUID, Field(strict=False)]
AnswerText = Annotated[str, Field(max_length=20000)]
AnswerValue = AnswerText | Annotated[list[AnswerText], Field(max_length=999)]


def boolean_query(value):
    if not isinstance(value, str):
        return value
    if value not in {"true", "false"}:
        raise ValueError("boolean query parameter required")
    return value == "true"


QueryBoolean = Annotated[bool, BeforeValidator(boolean_query)]


class StudentTaskFilters(PageFilters):
    taskStatus: Literal["open", "closed"] | None = None
    answerStatus: Literal["not_started", "draft", "submitted"] | None = None
    includeInstructions: QueryBoolean = False


class StudentReceiptQuery(StrictModel):
    includeResult: QueryBoolean = False
    includeReview: QueryBoolean = False
    includeReviewPath: QueryBoolean = False


class SaveStudentAnswerRequest(StrictModel):
    answerContent: AnswerValue
    expectedVersion: int = Field(ge=0, le=9223372036854775806)


class AnswerVersion(StrictModel):
    paperItemId: Identifier
    version: int = Field(ge=0, le=9223372036854775806)


class SubmitAnswersRequest(StrictModel):
    answerVersions: list[AnswerVersion] = Field(min_length=1, max_length=999)
