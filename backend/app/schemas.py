import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class LoginRequest(StrictBody):
    loginName: str = Field(
        min_length=3, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$"
    )
    password: str = Field(min_length=1, max_length=128, repr=False)


class ChangePasswordRequest(StrictBody):
    currentPassword: str = Field(min_length=1, max_length=128, repr=False)
    newPassword: str = Field(min_length=15, max_length=128, repr=False)


class ClassFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    page: int = Field(default=1, ge=1)
    pageSize: int = Field(default=20, ge=1, le=100)
    keyword: str = Field(default="", max_length=100)
    schoolYear: str | None = None
    gradeLevel: int | None = Field(default=None, ge=1, le=12)
    status: Literal["active", "archived", "all"] = "active"
    scope: Literal["visible", "managed", "teaching"] = "visible"

    @field_validator("page", "pageSize", "gradeLevel", mode="before")
    @classmethod
    def query_integer(cls, value):
        if isinstance(value, str) and not re.fullmatch(r"[0-9]+", value):
            raise ValueError("integer query parameter required")
        return value

    @field_validator("schoolYear")
    @classmethod
    def school_year(cls, value):
        if value is not None and (
            not re.fullmatch(r"[0-9]{4}-[0-9]{4}", value) or int(value[5:]) != int(value[:4]) + 1
        ):
            raise ValueError("invalid school year")
        return value
