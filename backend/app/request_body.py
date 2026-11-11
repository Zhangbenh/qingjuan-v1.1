"""Decode exact JSON numbers before validating a business request model."""

import json
from decimal import Decimal, DecimalException

from .errors import ApiError


def reject_constant(_value):
    raise ValueError("JSON constants must be standard")


async def body_model(request, model):
    try:
        values = json.loads(
            await request.body(), parse_float=Decimal, parse_constant=reject_constant
        )
    except (ValueError, UnicodeError, RecursionError, DecimalException):
        raise ApiError("INVALID_JSON") from None
    return model.model_validate(values)
