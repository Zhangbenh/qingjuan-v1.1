"""Opaque positions bind their full query scope; they never authorize access."""

import base64
import binascii
import json
import re
from uuid import UUID

from ...errors import ApiError


def scope(actor_id, task_id, filters):
    return {
        "actor": str(actor_id),
        "task": str(task_id),
        "mode": filters.mode,
        "class": None if filters.classId is None else str(filters.classId),
        "item": None if filters.paperItemId is None else str(filters.paperItemId),
        "status": filters.reviewStatus,
    }


def encode(binding, number, entry_id):
    data = {"v": 1, "scope": binding, "number": number, "id": str(entry_id)}
    return (
        base64.urlsafe_b64encode(
            json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
        )
        .decode()
        .rstrip("=")
    )


def decode(token, binding):
    if token is None:
        return None
    try:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,4096}", token):
            raise ValueError("invalid encoding")
        payload = base64.b64decode(token + "=" * (-len(token) % 4), altchars=b"-_", validate=True)

        def unique_pairs(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("duplicate key")
                result[key] = value
            return result

        data = json.loads(payload, object_pairs_hook=unique_pairs)
        if (
            not isinstance(data, dict)
            or set(data) != {"v", "scope", "number", "id"}
            or type(data["v"]) is not int
            or data["v"] != 1
            or data["scope"] != binding
        ):
            raise ValueError("invalid binding")
        if (
            not isinstance(data["number"], str)
            or not data["number"]
            or len(data["number"]) > 1000
            or "\x00" in data["number"]
        ):
            raise ValueError("invalid number")
        if not isinstance(data["id"], str):
            raise TypeError("invalid identifier")
        entry_id = UUID(data["id"])
        if str(entry_id) != data["id"] or encode(binding, data["number"], entry_id) != token:
            raise ValueError("noncanonical cursor")
        return data["number"], entry_id
    except (ValueError, TypeError, UnicodeError, binascii.Error, RecursionError):
        raise ApiError("INVALID_CURSOR") from None
