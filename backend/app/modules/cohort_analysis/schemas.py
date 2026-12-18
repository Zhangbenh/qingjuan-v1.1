import re
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..questions.schemas import TimeToken
from ..student_tasks.schemas import QueryBoolean


class ClassAnalysisFilters(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    subject: str = Field(min_length=1, max_length=64)
    from_: TimeToken = Field(alias="from")
    to: TimeToken
    pointId: UUID | None = None

    @field_validator("subject", mode="before")
    @classmethod
    def normalized_subject(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("from_", "to")
    @classmethod
    def valid_timestamp(cls, value):
        datetime.fromisoformat(value)
        return value

    @model_validator(mode="after")
    def ordered_range(self):
        if datetime.fromisoformat(self.from_) >= datetime.fromisoformat(self.to):
            raise ValueError("to must follow from")
        return self


class GradeAnalysisFilters(BaseModel):
    """schoolYear is the academic year, matching classes and the reserved R03 contract."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    schoolYear: str
    subject: str = Field(min_length=1, max_length=64)
    from_: TimeToken = Field(alias="from")
    to: TimeToken
    commonPapersOnly: QueryBoolean = False

    @field_validator("subject", mode="before")
    @classmethod
    def normalized_subject(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("schoolYear")
    @classmethod
    def school_year(cls, value):
        if not re.fullmatch(r"[0-9]{4}-[0-9]{4}", value) or int(value[5:]) != int(value[:4]) + 1:
            raise ValueError("invalid school year")
        return value

    @field_validator("from_", "to")
    @classmethod
    def valid_timestamp(cls, value):
        datetime.fromisoformat(value)
        return value

    @model_validator(mode="after")
    def ordered_range(self):
        if datetime.fromisoformat(self.from_) >= datetime.fromisoformat(self.to):
            raise ValueError("to must follow from")
        return self
