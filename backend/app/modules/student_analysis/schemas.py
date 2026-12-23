import re
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..questions.schemas import TimeToken
from ..student_tasks.schemas import QueryBoolean


class Pagination(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    page: int = Field(default=1, ge=1)
    pageSize: int = Field(default=20, ge=1, le=100)

    @field_validator("page", "pageSize", mode="before")
    @classmethod
    def integer_query(cls, value):
        if isinstance(value, bool) or (
            isinstance(value, str) and not re.fullmatch(r"[0-9]+", value)
        ):
            raise ValueError("integer query parameter required")
        return value


class StudentFilters(Pagination):
    keyword: str = Field(default="", max_length=100)
    classId: UUID | None = None
    view: Literal["classes"] | None = None
    subject: str | None = Field(default=None, min_length=1, max_length=64)
    gradeLevel: int | None = Field(default=None, ge=1, le=12)
    gradeScope: Literal["teaching", "all"] | None = None

    @field_validator("subject", mode="before")
    @classmethod
    def normalized_subject(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("gradeLevel", mode="before")
    @classmethod
    def integer_grade(cls, value):
        if value is None or value == "":
            return None
        if isinstance(value, bool) or (
            isinstance(value, str) and not re.fullmatch(r"[0-9]+", value)
        ):
            raise ValueError("integer query parameter required")
        return value


class AnalysisScope(Pagination):
    subject: str = Field(min_length=1, max_length=64)
    from_: TimeToken | None = Field(default=None, alias="from")
    to: TimeToken | None = None

    @field_validator("subject", mode="before")
    @classmethod
    def normalized_subject(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("from_", "to")
    @classmethod
    def valid_timestamp(cls, value):
        if value is not None:
            datetime.fromisoformat(value)
        return value

    @model_validator(mode="after")
    def ordered_range(self):
        if (self.from_ is None) != (self.to is None):
            raise ValueError("from and to must be supplied together")
        if (
            self.from_
            and self.to
            and datetime.fromisoformat(self.from_) >= datetime.fromisoformat(self.to)
        ):
            raise ValueError("to must follow from")
        return self


class PerformanceFilters(AnalysisScope):
    from_: TimeToken = Field(alias="from")
    to: TimeToken
    includeRecent: QueryBoolean = False
    includeRecentLossPoints: QueryBoolean = False


class KnowledgeAnswerFilters(AnalysisScope):
    mode: Literal["recent-losses", "all"]

    @model_validator(mode="after")
    def require_recent_range(self):
        if self.mode == "recent-losses" and self.from_ is None:
            raise ValueError("recent losses require a date range")
        return self
