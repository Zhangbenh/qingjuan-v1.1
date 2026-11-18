"""Validate inferred answers without weakening the complete-question contract."""

import copy


def validate_answer(content, payload):
    """Return a bounded suggestion, including explicit unknown; None means invalid.

    This verifies representation and references, not scientific correctness.
    An accepted non-null answer must still be labelled as an AI suggestion.
    """
    if (
        not isinstance(content, dict)
        or not isinstance(payload, dict)
        or set(payload) != {"referenceAnswer", "reason"}
    ):
        return None
    reason = payload["reason"]
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 1500:
        return None
    answer = payload["referenceAnswer"]
    if answer is None:
        return {"referenceAnswer": None, "reason": reason.strip()}
    kind = content.get("questionType")
    if not isinstance(kind, str):
        return None
    if kind in {"single", "multiple"}:
        options = content.get("options")
        if not isinstance(options, list) or not 2 <= len(options) <= 20:
            return None
        ids = [option.get("id") if isinstance(option, dict) else None for option in options]
        if any(not isinstance(value, str) or not value for value in ids) or len(set(ids)) != len(
            ids
        ):
            return None
        if kind == "single":
            valid = isinstance(answer, str) and answer in ids
        else:
            valid = (
                isinstance(answer, list)
                and 1 <= len(answer) <= len(ids)
                and all(isinstance(value, str) and value in ids for value in answer)
                and len(set(answer)) == len(answer)
            )
    elif kind == "judge":
        valid = isinstance(answer, str) and answer in {"true", "false"}
    elif kind == "blank":
        count = content.get("blankCount")
        valid = (
            type(count) is int
            and 1 <= count <= 999
            and isinstance(answer, list)
            and len(answer) == count
            and all(
                isinstance(value, str) and value.strip() and len(value) <= 20000 for value in answer
            )
        )
    elif kind == "essay":
        valid = isinstance(answer, str) and bool(answer.strip()) and len(answer) <= 20000
    else:
        valid = False
    if not valid:
        return None
    return {"referenceAnswer": copy.deepcopy(answer), "reason": reason.strip()}


# A descriptive alias for maintenance callers; both paths enforce the same rules.
valid_answer = validate_answer
