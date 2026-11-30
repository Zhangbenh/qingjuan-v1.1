import re
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..questions.schemas import OptionId


class AnalysisFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    classId: UUID | None = None


class PageFilters(AnalysisFilters):
    page: int = Field(default=1, ge=1)
    pageSize: int = Field(default=20, ge=1, le=100)

    @field_validator("page", "pageSize", mode="before")
    @classmethod
    def integer_query(cls, value):
        if isinstance(value, str) and not re.fullmatch(r"[0-9]+", value):
            raise ValueError("integer query required")
        return value


class ResultsFilters(PageFilters):
    sort: Literal["number", "score_asc", "score_desc"] = "number"


class RespondentFilters(PageFilters):
    group: Literal["option", "answered", "unanswered"]
    optionId: OptionId | None = None

    @model_validator(mode="after")
    def require_option_for_option_group(self) -> Self:
        if (self.group == "option") != (self.optionId is not None):
            raise ValueError("optionId is required only for the option group")
        return self
