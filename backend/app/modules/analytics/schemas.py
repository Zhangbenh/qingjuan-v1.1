import re
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AnalysisFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    classId: UUID | None = None


class ResultsFilters(AnalysisFilters):
    page: int = Field(default=1, ge=1)
    pageSize: int = Field(default=20, ge=1, le=100)

    @field_validator("page", "pageSize", mode="before")
    @classmethod
    def integer_query(cls, value):
        if isinstance(value, str) and not re.fullmatch(r"[0-9]+", value):
            raise ValueError("integer query required")
        return value
