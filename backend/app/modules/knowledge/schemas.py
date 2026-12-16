"""Directory writes cannot change identity, type or parent."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from ...subjects import require_subject
from ..questions.schemas import StrictModel, TimeToken

NodeType = Literal["book", "unit", "lesson", "point"]
Identifier = Annotated[UUID, Field(strict=False)]


class SourceRef(StrictModel):
    title: str = Field(min_length=1, max_length=200)
    url: str = Field(min_length=1, max_length=2000, pattern=r"^https?://[^\s]+$")
    location: str = Field(max_length=200)


class MutableNode(StrictModel):
    name: str = Field(min_length=1, max_length=50)
    sortOrder: int = Field(default=1, ge=1, le=2147483647)
    status: Literal["active", "inactive"] = "active"
    description: str | None = Field(default=None, min_length=1, max_length=2000)
    boundary: str | None = Field(default=None, max_length=2000)
    sourceRefs: list[SourceRef] | None = Field(default=None, max_length=20)
    contentScope: Literal["textbook", "textbook_extension", "project_extension"] | None = None

    @field_validator("name")
    @classmethod
    def atomic_name(cls, value):
        if any(char.isspace() for char in value) or "/" in value or "\\" in value:
            raise ValueError("name must be one atomic label without whitespace")
        return value


class NodeCreate(MutableNode):
    nodeType: NodeType
    parentId: Identifier | None
    subject: str | None = Field(default=None, min_length=1, max_length=50)
    publisher: str | None = Field(default=None, min_length=1, max_length=100)
    edition: str | None = Field(default=None, min_length=1, max_length=100)
    gradeLevel: int | None = Field(default=None, ge=1, le=12)
    volume: Literal["上册", "下册", "全一册"] | None = None

    @field_validator("subject", mode="before")
    @classmethod
    def normalized_subject(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("subject")
    @classmethod
    def allowed_subject(cls, value):
        return None if value is None else require_subject(value)

    @model_validator(mode="after")
    def typed_fields(self):
        identity = [self.subject, self.publisher, self.edition, self.gradeLevel, self.volume]
        if self.nodeType == "book":
            if self.parentId is not None or any(v is None for v in identity):
                raise ValueError("book identity required")
        elif self.parentId is None or any(v is not None for v in identity):
            raise ValueError("nonbook requires parent and no book fields")
        point = [self.description, self.boundary, self.sourceRefs, self.contentScope]
        if self.nodeType == "point":
            if self.description is None or self.contentScope is None:
                raise ValueError("point scope and description required")
        elif any(v is not None for v in point):
            raise ValueError("point fields not allowed")
        return self


class NodePatch(MutableNode):
    expectedUpdatedAt: TimeToken

    @field_validator("expectedUpdatedAt")
    @classmethod
    def valid_timestamp(cls, value):
        datetime.fromisoformat(value)
        return value


class NodeFilters(StrictModel):
    parentId: Identifier | None = None
    nodeType: NodeType | None = None
    bookId: Identifier | None = None
    keyword: str = Field(default="", max_length=100)
    status: Literal["active", "inactive", "all"] = "all"
