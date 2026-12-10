"""Explicit public/database mapping; answer text and stable option IDs are preserved."""

from uuid import UUID

from ...errors import ApiError


def media_ids(content):
    result = set()
    for blocks in [content["stem"], *(option["content"] for option in content["options"])]:
        for block in blocks:
            if block["type"] == "image":
                result.add(UUID(str(block.get("mediaId", block.get("media_id")))))
    return result


def validate_content(content):
    block_groups = [content["stem"], *(option["content"] for option in content["options"])]
    if any(
        not any(block["type"] == "image" or block["text"].strip() for block in blocks)
        for blocks in block_groups
    ):
        raise ApiError("INVALID_QUESTION")
    option_ids = [option["id"] for option in content["options"]]
    tags = content.get("knowledgePointIds", [])
    if len(option_ids) != len(set(option_ids)) or len(tags) != len(set(tags)):
        raise ApiError("INVALID_QUESTION")
    kind, answer = content["questionType"], content["referenceAnswer"]
    if kind == "single" and answer not in option_ids:
        raise ApiError("INVALID_QUESTION")
    if kind == "multiple" and (
        len(answer) != len(set(answer)) or not set(answer) <= set(option_ids)
    ):
        raise ApiError("INVALID_QUESTION")
    if kind == "blank" and len(answer) != content["blankCount"]:
        raise ApiError("INVALID_QUESTION")
    if len(media_ids(content)) > 4:
        raise ApiError("INVALID_QUESTION")


def _db_blocks(blocks):
    return [
        {"type": "text", "text": block["text"]}
        if block["type"] == "text"
        else {"type": "image", "media_id": str(block["mediaId"]), "alt": block.get("alt", "")}
        for block in blocks
    ]


def to_database(content):
    result = {
        "question_type": content["questionType"],
        "subject": content["subject"],
        "stem": _db_blocks(content["stem"]),
        "options": [
            {"id": option["id"], "content": _db_blocks(option["content"])}
            for option in content["options"]
        ],
        "blank_count": content["blankCount"],
        "reference_answer": content["referenceAnswer"],
        "rubric": content["rubric"],
        "knowledge_tags": content.get("knowledgeTags", []),
    }
    if "explanation" in content:
        result["explanation"] = content["explanation"]
    return result


def _api_blocks(blocks):
    return [
        {"type": "text", "text": block["text"]}
        if block["type"] == "text"
        else {"type": "image", "mediaId": str(UUID(block["media_id"])), "alt": block.get("alt", "")}
        for block in blocks
    ]


_FACE_MAX_TEXT = 2000
_FACE_MAX_OPTIONS = 8
_FACE_MAX_IMAGES = 4
_FACE_MAX_ALT = 120
_FACE_MAX_STEM_TEXT_BLOCKS = 12
_FACE_MAX_OPTION_TEXT_BLOCKS = 4
_FACE_OPTION_RESERVE = 160


def compact_face(record):
    options = record["options"][:_FACE_MAX_OPTIONS]
    truncated = len(options) < len(record["options"])
    remaining_text = _FACE_MAX_TEXT
    remaining_images = _FACE_MAX_IMAGES

    # Keep some option text available even when the preceding stem is very long.
    reserves = [
        min(
            _FACE_OPTION_RESERVE,
            sum(len(block["text"]) for block in option["content"] if block["type"] == "text"),
        )
        for option in options
    ]
    reserved_text = sum(reserves)

    def limit_blocks(blocks, remaining_text_blocks):
        nonlocal remaining_text, remaining_images, truncated
        selected = []
        for block in blocks:
            if block["type"] == "image":
                # Images after long text still fit within their separate budget.
                if not remaining_images:
                    truncated = True
                    continue
                remaining_images -= 1
                alt = block.get("alt", "")
                truncated |= len(alt) > _FACE_MAX_ALT
                selected.append({**block, "alt": alt[:_FACE_MAX_ALT]})
                continue
            text = block["text"]
            allowance = remaining_text - reserved_text
            if not remaining_text_blocks or (text and not allowance):
                truncated = True
                continue
            excerpt = text[:allowance]
            remaining_text -= len(excerpt)
            remaining_text_blocks -= 1
            truncated |= len(excerpt) < len(text)
            selected.append({"type": "text", "text": excerpt})
        return _api_blocks(selected)

    stem = limit_blocks(record["stem"], _FACE_MAX_STEM_TEXT_BLOCKS)
    visible_options = []
    for option, reserve in zip(options, reserves, strict=True):
        reserved_text -= reserve
        visible_options.append(
            {
                "id": option["id"],
                "content": limit_blocks(option["content"], _FACE_MAX_OPTION_TEXT_BLOCKS),
            }
        )
    return {
        "stem": stem,
        "options": visible_options,
        "blankCount": record["blank_count"],
        "truncated": truncated,
    }


def to_public(record):
    result = {
        "questionType": record["question_type"],
        "subject": record["subject"],
        "stem": _api_blocks(record["stem"]),
        "options": [
            {"id": option["id"], "content": _api_blocks(option["content"])}
            for option in record["options"]
        ],
        "blankCount": record["blank_count"],
        "referenceAnswer": record["reference_answer"],
        "rubric": record["rubric"],
        "knowledgeTags": record["knowledge_tags"],
    }

    knowledge = record.get("knowledge_projection") or record.get("knowledge_snapshot")
    if knowledge is not None:
        result.update(
            {
                key: knowledge[key]
                for key in ["knowledgePointIds", "knowledgeGroups", "knowledgeTags"]
            }
        )
    else:
        result.update(
            knowledgePointIds=[],
            knowledgeGroups={"books": [], "units": [], "lessons": [], "points": []},
        )
    return result


def writable(content):
    return {
        key: value
        for key, value in content.items()
        if key not in {"knowledgeTags", "knowledgeGroups"}
    }
