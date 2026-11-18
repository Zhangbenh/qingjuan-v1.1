import re

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DashboardFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recentLimit: int = Field(default=5, ge=1, le=20)
    pendingLimit: int = Field(default=5, ge=1, le=20)

    @field_validator("recentLimit", "pendingLimit", mode="before")
    @classmethod
    def integer_query(cls, value):
        if isinstance(value, bool) or (
            isinstance(value, str) and not re.fullmatch(r"[0-9]+", value)
        ):
            raise ValueError("integer query required")
        return value
