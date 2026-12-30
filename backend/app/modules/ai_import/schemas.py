"""Strict AI import payloads."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import Field, field_validator

from ..questions.schemas import Content, QuestionCreateRequest, StrictModel, TimeToken

ClientBatchId = Annotated[
    str, Field(min_length=1, max_length=64, pattern=r"^[-_A-Za-z0-9\u4e00-\u9fff]+$")
]
ImportKey = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")]
Note = Annotated[str, Field(max_length=500)]


class DuplicateCheckRequest(StrictModel):
    content: Content
    defaultScore: object | None = None


class QuestionSubmitRequest(StrictModel):
    clientBatchId: ClientBatchId
    bookId: UUID = Field(strict=False)
    batchSourceNote: Note | None = None
    importKey: ImportKey
    sourceNote: Note | None = None
    defaultScore: object
    content: Content

    @field_validator("defaultScore", mode="before")
    @classmethod
    def exact_score(cls, value):
        return QuestionCreateRequest.exact_score(value)

    @field_validator("batchSourceNote", "sourceNote")
    @classmethod
    def empty_note(cls, value):
        if value is None:
            return None
        text = value.strip()
        return text or None


class QuestionUpdateRequest(StrictModel):
    expectedUpdatedAt: TimeToken
    defaultScore: object
    content: Content
    sourceNote: Note | None = None

    @field_validator("expectedUpdatedAt")
    @classmethod
    def timestamp(cls, value):
        datetime.fromisoformat(value)
        return value

    @field_validator("defaultScore", mode="before")
    @classmethod
    def exact_score(cls, value):
        return QuestionCreateRequest.exact_score(value)


class SealRequest(StrictModel):
    expectedImportKeys: list[ImportKey] = Field(max_length=100)
    refreshReviewToken: bool = False

    @field_validator("expectedImportKeys")
    @classmethod
    def unique_keys(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("duplicate import keys")
        return value


class ConfirmRequest(StrictModel):
    reviewToken: str = Field(min_length=1, max_length=200)


class WithdrawRequest(StrictModel):
    pass


class BatchListFilters(StrictModel):
    page: int = Field(default=1, ge=1)
    pageSize: int = Field(default=20, ge=1, le=100)

    @field_validator("page", "pageSize", mode="before")
    @classmethod
    def integer_query(cls, value):
        if isinstance(value, str) and value.isdigit():
            return int(value)
        return value
