"""Task request models; public field names follow the agreed OpenAPI contract."""

import re
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..questions.schemas import StrictModel, TimeToken

Identifier = Annotated[UUID, Field(strict=False)]


class StudentClassSelection(StrictModel):
    studentId: Identifier
    classId: Identifier


class PublishTaskRequest(StrictModel):
    requestId: Identifier
    paperId: Identifier
    classIds: list[Identifier] = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=200)
    instructions: str = Field(default="", max_length=10000)
    expectedPaperUpdatedAt: TimeToken
    opensAt: TimeToken | None = None
    closesAt: TimeToken | None = None
    timeLimitMinutes: int | None = Field(default=None, ge=1, le=2147483647)
    studentIds: list[Identifier] | None = Field(default=None, min_length=1, max_length=500)
    studentClasses: list[StudentClassSelection] | None = Field(
        default=None, min_length=1, max_length=500
    )

    @field_validator("title", mode="before")
    @classmethod
    def normalized_title(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("expectedPaperUpdatedAt", "opensAt", "closesAt")
    @classmethod
    def valid_timestamp(cls, value):
        if value is not None:
            datetime.fromisoformat(value)
        return value

    @model_validator(mode="after")
    def ordered_window(self):
        # Only fixed relations belong here: successful replays may be past closesAt.
        if (
            self.opensAt is not None
            and self.closesAt is not None
            and datetime.fromisoformat(self.closesAt) <= datetime.fromisoformat(self.opensAt)
        ):
            raise ValueError("closesAt must follow opensAt")
        if self.studentIds is None and self.studentClasses is not None:
            raise ValueError("studentClasses require studentIds")
        if self.studentIds is not None and self.studentClasses is None:
            raise ValueError("studentIds require studentClasses")
        if self.studentClasses is not None:
            chosen = [item.studentId for item in self.studentClasses]
            if len(chosen) != len(set(chosen)) or set(chosen) != set(self.studentIds or []):
                raise ValueError("studentClasses must match studentIds")
            allowed = set(self.classIds)
            if any(item.classId not in allowed for item in self.studentClasses):
                raise ValueError("student class must be one of classIds")
        return self


class PageFilters(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    page: int = Field(default=1, ge=1)
    pageSize: int = Field(default=20, ge=1, le=100)
    keyword: str = Field(default="", max_length=100)

    @field_validator("page", "pageSize", mode="before")
    @classmethod
    def integer_query(cls, value):
        if isinstance(value, str) and not re.fullmatch(r"[0-9]+", value):
            raise ValueError("integer query parameter required")
        return value


class TaskFilters(PageFilters):
    status: Literal["open", "closed", "active"] | None = None
    subject: str | None = Field(default=None, min_length=1, max_length=64)
    schoolYear: str | None = Field(default=None, pattern=r"^[0-9]{4}-[0-9]{4}$")
    gradeLevel: int | None = Field(default=None, ge=1, le=12)
    gradeScope: Literal["teaching", "all"] | None = None
    classId: Identifier | None = None
    from_: TimeToken | None = Field(default=None, alias="from")
    to: TimeToken | None = None
    owner: Literal["all", "mine"] = "all"

    @field_validator("subject", mode="before")
    @classmethod
    def normalized_subject(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("gradeLevel", mode="before")
    @classmethod
    def integer_grade(cls, value):
        if isinstance(value, str) and not re.fullmatch(r"[0-9]+", value):
            raise ValueError("integer query parameter required")
        return value

    @field_validator("schoolYear")
    @classmethod
    def consecutive_year(cls, value):
        if value is not None and int(value[5:]) != int(value[:4]) + 1:
            raise ValueError("consecutive school year required")
        return value

    @field_validator("from_", "to")
    @classmethod
    def valid_timestamp(cls, value):
        if value is not None:
            datetime.fromisoformat(value)
        return value

    @model_validator(mode="after")
    def ordered_time_range(self):
        if (
            self.from_ is not None
            and self.to is not None
            and datetime.fromisoformat(self.from_) >= datetime.fromisoformat(self.to)
        ):
            raise ValueError("from must precede to")
        return self


class CollectionFilters(PageFilters):
    classId: Identifier | None = None
    answerStatus: Literal["not_started", "draft", "submitted"] | None = None
    gradingStatus: Literal["not_submitted", "pending", "graded"] | None = None
