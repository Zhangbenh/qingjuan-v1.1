"""Complete-paper request contracts; source IDs are traceability, not item identity."""

import re
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ...subjects import require_subject
from ..questions.schemas import (
    BlankContent,
    EssayContent,
    JudgeContent,
    MultipleContent,
    QuestionCreateRequest,
    SingleContent,
    StrictModel,
    TimeToken,
)

Identifier = Annotated[UUID, Field(strict=False)]


# Only persisted legacy paper items may retain an empty ID selection; service validation
# checks this against that exact item's trusted server snapshot.
class PaperSingleContent(SingleContent):
    knowledgePointIds: list[Identifier] = Field(max_length=20)


class PaperMultipleContent(MultipleContent):
    knowledgePointIds: list[Identifier] = Field(max_length=20)


class PaperJudgeContent(JudgeContent):
    knowledgePointIds: list[Identifier] = Field(max_length=20)


class PaperBlankContent(BlankContent):
    knowledgePointIds: list[Identifier] = Field(max_length=20)


class PaperEssayContent(EssayContent):
    knowledgePointIds: list[Identifier] = Field(max_length=20)


PaperContent = Annotated[
    PaperSingleContent
    | PaperMultipleContent
    | PaperJudgeContent
    | PaperBlankContent
    | PaperEssayContent,
    Field(discriminator="questionType"),
]


class Metadata(StrictModel):
    title: str = Field(min_length=1, max_length=200)
    subject: str = Field(min_length=1, max_length=64)
    description: str = Field(max_length=10000)
    gradeLevel: int | None = Field(default=None, ge=1, le=12)

    @field_validator("title", "subject", mode="before")
    @classmethod
    def normalized_names(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("subject")
    @classmethod
    def allowed_subject(cls, value):
        return require_subject(value)


class ItemFields(StrictModel):
    sourceQuestionId: Identifier | None
    order: int = Field(ge=1, le=999)
    score: Decimal
    content: PaperContent
    explanation: str = Field(default="", max_length=10000)

    @field_validator("score", mode="before")
    @classmethod
    def exact_score(cls, value):
        return QuestionCreateRequest.exact_score(value)


class ExistingItem(ItemFields):
    paperItemId: Identifier


class NewItem(ItemFields):
    paperItemId: None
    clientItemKey: str = Field(min_length=1, max_length=80)


class PaperCreateRequest(Metadata):
    description: str = Field(default="", max_length=10000)
    items: list[NewItem] = Field(default_factory=list, max_length=999)


class TokenModel(StrictModel):
    expectedUpdatedAt: TimeToken

    @field_validator("expectedUpdatedAt")
    @classmethod
    def valid_timestamp(cls, value):
        datetime.fromisoformat(value)
        return value


class PaperSaveRequest(Metadata, TokenModel):
    items: list[ExistingItem | NewItem] = Field(max_length=999)


class PaperCopyRequest(TokenModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)

    @model_validator(mode="before")
    @classmethod
    def no_explicit_null(cls, values):
        if isinstance(values, dict) and "title" in values and values["title"] is None:
            raise ValueError("copy title may be omitted but cannot be null")
        return values

    @field_validator("title", mode="before")
    @classmethod
    def normalized_title(cls, value):
        return value.strip() if isinstance(value, str) else value


class PaperStatusRequest(TokenModel):
    status: Literal["archived"]


class PointCount(StrictModel):
    pointId: Identifier
    count: int = Field(ge=0, le=999)


class KeptQuestion(StrictModel):
    questionId: Identifier
    pointId: Identifier


class AutoAssemblyScopeRequest(StrictModel):
    subject: str = Field(min_length=1, max_length=64)
    pointIds: list[Identifier] = Field(min_length=1, max_length=500)
    excludeQuestionIds: list[Identifier] = Field(default_factory=list, max_length=999)
    exceptPaperId: Identifier | None = None
    totalCount: int | None = Field(default=None, ge=1, le=999)
    pointCounts: list[PointCount] | None = None
    lockedQuestions: list[KeptQuestion] = Field(default_factory=list, max_length=999)
    gradeLevel: int | None = Field(default=None, ge=1, le=12)

    @field_validator("subject", mode="before")
    @classmethod
    def normalized_subject(cls, value):
        return require_subject(value.strip()) if isinstance(value, str) else value


class AutoAssemblyMasteryRequest(StrictModel):
    subject: str = Field(min_length=1, max_length=64)
    pointIds: list[Identifier] = Field(min_length=1, max_length=500)
    excludeQuestionIds: list[Identifier] = Field(default_factory=list, max_length=999)
    exceptPaperId: Identifier | None = None
    gradeLevel: int = Field(ge=1, le=12)
    scope: Literal["grade", "class"]
    classId: Identifier | None = None

    @field_validator("subject", mode="before")
    @classmethod
    def normalized_subject(cls, value):
        return require_subject(value.strip()) if isinstance(value, str) else value

    @model_validator(mode="after")
    def class_scope_needs_class(self):
        if self.scope == "class" and self.classId is None:
            raise ValueError("class scope requires classId")
        if self.scope == "grade" and self.classId is not None:
            raise ValueError("grade scope does not take classId")
        return self


class AutoAssemblyDrawRequest(StrictModel):
    subject: str = Field(min_length=1, max_length=64)
    pointCounts: list[PointCount] = Field(min_length=1, max_length=500)
    excludeQuestionIds: list[Identifier] = Field(default_factory=list, max_length=999)
    lockedQuestions: list[KeptQuestion] = Field(default_factory=list, max_length=999)
    keepQuestions: list[KeptQuestion] = Field(default_factory=list, max_length=999)
    replaceQuestionId: Identifier | None = None
    replacePointId: Identifier | None = None
    exceptPaperId: Identifier | None = None
    gradeLevel: int | None = Field(default=None, ge=1, le=12)

    @field_validator("subject", mode="before")
    @classmethod
    def normalized_subject(cls, value):
        return require_subject(value.strip()) if isinstance(value, str) else value


class PaperFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    page: int = Field(default=1, ge=1)
    pageSize: int = Field(default=20, ge=1, le=100)
    keyword: str = Field(default="", max_length=100)
    subject: str | None = Field(default=None, min_length=1, max_length=64)
    status: Literal["draft", "locked", "archived", "all"] = "all"
    owner: Literal["all", "mine"] = "all"
    gradeLevel: int | None = Field(default=None, ge=1, le=12)
    gradeScope: Literal["teaching", "all"] | None = None

    @field_validator("page", "pageSize", mode="before")
    @classmethod
    def integer_query(cls, value):
        if isinstance(value, str) and not re.fullmatch(r"[0-9]+", value):
            raise ValueError("integer query parameter required")
        return value

    @field_validator("subject", mode="before")
    @classmethod
    def normalized_subject(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("gradeLevel", mode="before")
    @classmethod
    def integer_grade(cls, value):
        if value is None or value == "":
            return None
        if isinstance(value, str) and not re.fullmatch(r"[0-9]+", value):
            raise ValueError("integer query parameter required")
        return value
