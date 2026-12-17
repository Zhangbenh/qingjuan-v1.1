"""Request models for class/roster management; public response projections stay explicit."""

import re
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ...subjects import require_subject

Identifier = Annotated[UUID, Field(strict=False)]
TimeToken = Annotated[
    str,
    Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z$"),
]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    @field_validator("name", "subject", "identityNumber", mode="before", check_fields=False)
    @classmethod
    def trim_display_values(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("expectedUpdatedAt", check_fields=False)
    @classmethod
    def valid_timestamp(cls, value):
        datetime.fromisoformat(value)
        return value


class ClassCreateRequest(Body):
    name: str = Field(min_length=1, max_length=80)
    schoolYear: str = Field(pattern=r"^[0-9]{4}-[0-9]{4}$")
    gradeLevel: int = Field(ge=1, le=12)
    classNumber: int = Field(ge=1, le=99)

    @field_validator("schoolYear")
    @classmethod
    def consecutive_years(cls, value):
        if int(value[5:]) != int(value[:4]) + 1:
            raise ValueError("school year must contain consecutive years")
        return value


class ClassUpdateRequest(Body):
    name: str = Field(min_length=1, max_length=80)
    expectedUpdatedAt: TimeToken


class ClassStatusRequest(Body):
    status: Literal["archived"]
    expectedUpdatedAt: TimeToken


class TeacherAssignmentInput(Body):
    teacherId: Identifier
    subject: str = Field(min_length=1, max_length=64)

    @field_validator("subject")
    @classmethod
    def allowed_subject(cls, value):
        return require_subject(value)


class ClassTeachersSaveRequest(Body):
    teachers: list[TeacherAssignmentInput] = Field(max_length=100)
    expectedUpdatedAt: TimeToken

    @model_validator(mode="after")
    def unique_assignments(self):
        keys = [(teacher.teacherId, teacher.subject) for teacher in self.teachers]
        if len(keys) != len(set(keys)):
            raise ValueError("teacher and subject pairs must be unique")
        return self


class StudentCreateRequest(Body):
    name: str = Field(min_length=1, max_length=80)
    loginName: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$")
    identityNumber: str = Field(min_length=1, max_length=32)
    initialPassword: str = Field(min_length=15, max_length=128, repr=False)


class StudentUpdateRequest(Body):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    loginName: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$")
    identityNumber: str | None = Field(default=None, min_length=1, max_length=32)
    status: Literal["active", "disabled"] | None = None
    expectedUpdatedAt: TimeToken

    @model_validator(mode="before")
    @classmethod
    def nonempty_patch(cls, values):
        if isinstance(values, dict):
            supplied = set(values) & {"name", "loginName", "identityNumber", "status"}
            if not supplied or any(values[key] is None for key in supplied):
                raise ValueError("provide at least one non-null account field")
        return values


class StudentJoinRequest(Body):
    studentId: Identifier
    sourceMembershipId: Identifier


class StudentTransferRequest(Body):
    sourceMembershipId: Identifier
    targetClassId: Identifier


class StudentLeaveRequest(Body):
    sourceMembershipId: Identifier


class StudentPasswordResetRequest(Body):
    newPassword: str = Field(min_length=15, max_length=128, repr=False)


class RolloverPreviewRequest(Body):
    """POST preview accepts an empty object and does not write."""


class RolloverConfirmRequest(Body):
    previewToken: str = Field(pattern=r"^[0-9a-f]{64}$")


class NoFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PageFilters(NoFilters):
    page: int = Field(default=1, ge=1)
    pageSize: int = Field(default=20, ge=1, le=100)
    keyword: str = Field(default="", max_length=100)

    @field_validator("page", "pageSize", mode="before")
    @classmethod
    def query_integer(cls, value):
        if isinstance(value, str) and not re.fullmatch(r"[0-9]+", value):
            raise ValueError("integer query parameter required")
        return value


class StudentFilters(PageFilters):
    status: Literal["active", "disabled", "all"] = "all"
