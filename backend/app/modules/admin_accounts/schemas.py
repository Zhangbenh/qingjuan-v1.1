"""Request models for administrator account management."""

import re
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Identifier = Annotated[UUID, Field(strict=False)]
TimeToken = Annotated[
    str,
    Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z$"),
]
LOGIN_NAME = r"^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$"


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    @field_validator("name", mode="before", check_fields=False)
    @classmethod
    def trim_name(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("expectedUpdatedAt", check_fields=False)
    @classmethod
    def valid_timestamp(cls, value):
        datetime.fromisoformat(value)
        return value


class TeacherFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    page: int = Field(default=1, ge=1)
    pageSize: int = Field(default=20, ge=1, le=100)
    keyword: str = Field(default="", max_length=100)
    status: Literal["active", "disabled", "all"] = "active"

    @field_validator("page", "pageSize", mode="before")
    @classmethod
    def query_integer(cls, value):
        if isinstance(value, str) and not re.fullmatch(r"[0-9]+", value):
            raise ValueError("integer query parameter required")
        return value


class AuditFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    page: int = Field(default=1, ge=1)
    pageSize: int = Field(default=20, ge=1, le=100)

    @field_validator("page", "pageSize", mode="before")
    @classmethod
    def query_integer(cls, value):
        if isinstance(value, str) and not re.fullmatch(r"[0-9]+", value):
            raise ValueError("integer query parameter required")
        return value


class TeacherCreateRequest(Body):
    name: str = Field(min_length=1, max_length=80)
    loginName: str = Field(pattern=LOGIN_NAME)
    initialPassword: str = Field(min_length=15, max_length=128, repr=False)
    isAdmin: bool = False


class TeacherUpdateRequest(Body):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    status: Literal["active", "disabled"] | None = None
    isAdmin: bool | None = None
    expectedUpdatedAt: TimeToken

    @model_validator(mode="after")
    def changes_something(self):
        if not ({"name", "status", "isAdmin"} & self.model_fields_set):
            raise ValueError("at least one field is required")
        return self


class TeacherPasswordResetRequest(Body):
    newPassword: str = Field(min_length=15, max_length=128, repr=False)
