import re
from typing import Literal
from uuid import UUID

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

from ...subjects import SUBJECTS


class DaysLimit(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    days: int = 90
    limit: int = Field(default=10, ge=1, le=50)
    subject: str | None = Field(
        default=None,
        max_length=64,
        validation_alias=AliasChoices("subject", "subjectId", "subject_id"),
    )

    @field_validator("days", mode="before")
    @classmethod
    def parse_days(cls, value):
        if value is None or value == "":
            return 90
        if isinstance(value, str) and value.strip().lower() == "all":
            return 0
        if isinstance(value, bool) or (
            isinstance(value, str) and not re.fullmatch(r"[0-9]+", value.strip())
        ):
            raise ValueError("days must be all, 0, or a non-negative integer")
        days = int(value)
        if days < 0 or days > 3650:
            raise ValueError("days out of range")
        return days

    @field_validator("limit", mode="before")
    @classmethod
    def parse_limit(cls, value):
        if value is None or value == "":
            return 10
        if isinstance(value, bool) or (
            isinstance(value, str) and not re.fullmatch(r"[0-9]+", value.strip())
        ):
            raise ValueError("integer query parameter required")
        return int(value)

    @field_validator("subject", mode="before")
    @classmethod
    def normalized_subject(cls, value):
        if value is None:
            return None
        if isinstance(value, str):
            text = value.strip()
            return text or None
        return value

    @field_validator("subject")
    @classmethod
    def known_subject(cls, value):
        if value is not None and value not in SUBJECTS:
            raise ValueError("unknown subject")
        return value


class TeacherLeaderboardFilters(DaysLimit):
    scope: Literal["class", "grade"] = "class"
    classId: UUID | None = Field(
        default=None, validation_alias=AliasChoices("classId", "class_id")
    )
    gradeLevel: int | None = Field(
        default=None,
        ge=1,
        le=12,
        validation_alias=AliasChoices("gradeLevel", "gradeId", "grade_id"),
    )

    @field_validator("gradeLevel", mode="before")
    @classmethod
    def parse_grade(cls, value):
        if value is None or value == "":
            return None
        if isinstance(value, bool) or (
            isinstance(value, str) and not re.fullmatch(r"[0-9]+", value.strip())
        ):
            raise ValueError("integer query parameter required")
        return int(value)

class StudentLeaderboardFilters(DaysLimit):
    limit: int = Field(default=5, ge=1, le=10)

    @field_validator("limit", mode="before")
    @classmethod
    def parse_limit(cls, value):
        if value is None or value == "":
            return 5
        if isinstance(value, bool) or (
            isinstance(value, str) and not re.fullmatch(r"[0-9]+", value.strip())
        ):
            raise ValueError("integer query parameter required")
        return int(value)
