from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from ..questions.schemas import StrictModel
from ..tasks.schemas import PageFilters

Identifier = Annotated[UUID, Field(strict=False)]
AnswerText = Annotated[str, Field(max_length=20000)]
AnswerValue = AnswerText | Annotated[list[AnswerText], Field(max_length=999)]


class StudentTaskFilters(PageFilters):
    taskStatus: Literal["open", "closed"] | None = None
    answerStatus: Literal["not_started", "draft", "submitted"] | None = None


class SaveStudentAnswerRequest(StrictModel):
    answerContent: AnswerValue
    expectedVersion: int = Field(ge=0, le=9223372036854775806)


class AnswerVersion(StrictModel):
    paperItemId: Identifier
    version: int = Field(ge=0, le=9223372036854775806)


class SubmitAnswersRequest(StrictModel):
    answerVersions: list[AnswerVersion] = Field(min_length=1, max_length=999)
