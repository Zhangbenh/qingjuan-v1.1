"""Strict task requests and bounded model output, distinct from publishable questions."""

import copy
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from ...subjects import require_subject
from ..questions.schemas import StrictModel, TimeToken

Identifier = Annotated[UUID, Field(strict=False)]
JobStatus = Literal["queued", "running", "completed", "partially_failed", "failed"]


class CreateRequest(StrictModel):
    requestId: Identifier
    subject: str = Field(min_length=1, max_length=64)
    bookId: Identifier

    @field_validator("subject")
    @classmethod
    def nonempty_subject(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("subject cannot be empty")
        return require_subject(value)


class JobFilters(StrictModel):
    page: int = Field(default=1, ge=1)
    pageSize: int = Field(default=20, ge=1, le=100)
    status: JobStatus | None = None
    requestId: Identifier | None = None

    @field_validator("page", "pageSize", mode="before")
    @classmethod
    def query_integer(cls, value):
        if isinstance(value, str) and value.isascii() and value.isdecimal():
            return int(value)
        return value


class RunRequest(StrictModel):
    requestId: Identifier
    mode: Literal["retry_failed", "recognize", "knowledge", "quality"]
    itemKeys: list[str] | None = Field(default=None, min_length=1, max_length=10)
    expectedUpdatedAt: TimeToken

    @field_validator("expectedUpdatedAt")
    @classmethod
    def valid_timestamp(cls, value):
        datetime.fromisoformat(value)
        return value


class TextBlock(StrictModel):
    type: Literal["text"]
    text: str = Field(max_length=50000)


def _coordinate_values(value):
    if isinstance(value, list):
        return [
            float(v) if isinstance(v, (int, Decimal)) and not isinstance(v, bool) else v
            for v in value
        ]
    return value


def _valid_box(value):
    if not (0 <= value[0] < value[2] <= 1 and 0 <= value[1] < value[3] <= 1):
        raise ValueError("Region must be a normalized nonempty rectangle")
    return value


class VisionImageBlock(StrictModel):
    type: Literal["image"]
    bbox: list[float] | None = Field(default=None, min_length=4, max_length=4)
    regionId: str | None = Field(default=None, min_length=1, max_length=64)
    alt: str = Field(default="", max_length=300)

    @field_validator("bbox", mode="before")
    @classmethod
    def exact_json_coordinates(cls, value):
        return _coordinate_values(value)

    @field_validator("bbox")
    @classmethod
    def valid_box(cls, value):
        return None if value is None else _valid_box(value)

    @model_validator(mode="after")
    def has_location(self):
        if self.bbox is None and self.regionId is None:
            raise ValueError("An image needs inline coordinates or a legacy region reference")
        return self


Block = Annotated[TextBlock | VisionImageBlock, Field(discriminator="type")]


class Option(StrictModel):
    id: str = Field(min_length=1, max_length=16, pattern=r"^[A-Za-z0-9_-]+$")
    content: list[Block] = Field(default_factory=list, max_length=200)


class VisionQuestion(StrictModel):
    questionType: Literal["single", "multiple", "judge", "blank", "essay"] | None = None
    stem: list[Block] = Field(default_factory=list, max_length=200)
    options: list[Option] = Field(default_factory=list, max_length=20)
    blankCount: int | None = Field(default=None, ge=0, le=999)
    referenceAnswer: str | list[str] | None = None
    rubric: str = Field(default="", max_length=10000)
    defaultScore: Decimal | None = None

    @field_validator("defaultScore", mode="before")
    @classmethod
    def decimal_score(cls, value):
        if value is None or isinstance(value, Decimal):
            return value
        if isinstance(value, int) and not isinstance(value, bool):
            return Decimal(value)
        raise ValueError("score must be a JSON number or null")


class Region(StrictModel):
    id: str = Field(min_length=1, max_length=64)
    bbox: list[float] = Field(min_length=4, max_length=4)
    alt: str = Field(default="", max_length=300)

    @field_validator("bbox", mode="before")
    @classmethod
    def exact_json_coordinates(cls, value):
        return _coordinate_values(value)

    @field_validator("bbox")
    @classmethod
    def valid_box(cls, value):
        return _valid_box(value)


class VisualObservation(StrictModel):
    id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    location: str = Field(pattern=r"^(stem|option:[A-Za-z0-9_-]{1,16})$")
    text: str = Field(min_length=1, max_length=2000)


class VisionResult(StrictModel):
    singleQuestion: bool
    coordinateSystem: Literal["normalized_1", "normalized_1000"] = "normalized_1"
    unsupportedReason: str | None = Field(default=None, max_length=500)
    question: VisionQuestion | None = None
    regions: list[Region] = Field(default_factory=list, max_length=4)
    answerSource: Literal["extracted", "ai_suggested", "unknown"] = "unknown"
    answerEvidence: str | None = Field(default=None, max_length=1000)
    visualObservations: list[VisualObservation] = Field(default_factory=list, max_length=20)
    providerMetadata: dict | None = None
    warnings: list[str] = Field(default_factory=list, max_length=30)

    @model_validator(mode="before")
    @classmethod
    def declared_coordinate_adapter(cls, value):
        if not isinstance(value, dict) or value.get("coordinateSystem") != "normalized_1000":
            return value
        # Preserve the provider's original result as evidence. Conversion is
        # permitted only by the explicit declaration, never guessed from values.
        result = copy.deepcopy(value)
        boxes = []
        regions = result.get("regions")
        if isinstance(regions, list):
            boxes.extend(region for region in regions if isinstance(region, dict))
        question = result.get("question")
        if isinstance(question, dict):
            groups = [question.get("stem")]
            options = question.get("options")
            if isinstance(options, list):
                groups.extend(o.get("content") for o in options if isinstance(o, dict))
            for group in groups:
                if isinstance(group, list):
                    boxes.extend(
                        block
                        for block in group
                        if isinstance(block, dict) and block.get("type") == "image"
                    )
        for block in boxes:
            box = block.get("bbox")
            if box is None:
                continue  # A legacy reference may obtain its coordinates from regions.
            if (
                not isinstance(box, list)
                or len(box) != 4
                or any(type(number) is not int or not 0 <= number <= 1000 for number in box)
                or not (box[0] < box[2] and box[1] < box[3])
            ):
                raise ValueError("normalized_1000 requires four ordered integers in 0..1000")
            block["bbox"] = [number / 1000 for number in box]
        return result


def json_ready(value):
    """Keep original model decimals as text in diagnostic records, never round input scores."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, dict):
        return {key: json_ready(item) for key, item in value.items()}
    if isinstance(value, list):
        return [json_ready(item) for item in value]
    return value
