"""Timing configuration is immutable; availability is derived at one response instant."""

from datetime import datetime


def nullable_time(value):
    return None if value is None else datetime.fromisoformat(value)


def input_timing(model):
    return nullable_time(model.opensAt), nullable_time(model.closesAt), model.timeLimitMinutes


def availability(record, now):
    if record["status"] == "closed":
        return "closed"
    if record["closes_at"] is not None and now >= record["closes_at"]:
        return "expired"
    if record["opens_at"] is not None and now < record["opens_at"]:
        return "scheduled"
    return "active"
