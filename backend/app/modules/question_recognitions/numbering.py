"""Remove source-sheet labels from new recognition content, preserving original diagnostics."""

import copy
import re

_SOURCE_NUMBER = re.compile(
    r"^\s*(?:(?:[（(]\s*[＿_\s]*[)）]|[)）])\s*)?"
    r"(?:(?:第\s*\d{1,4}\s*题\s*[.．、:：]?)|(?:\d{1,4}\s*[.．、](?!\d))|(?:[（(]\s*\d{1,4}\s*[)）]))\s*"
)
_CAPTION_NUMBER = re.compile(
    r"^\s*(?:[（(]\s*)?(?:题\s*\d{1,4}\s*图|图\s*\d{1,4}(?![\d.．-]))"
    r"(?:\s*[)）])?\s*[:：.．、—-]?\s*"
)
_CAPTION_REFERENCE = re.compile(r"^(?:中|内|上|下|所示|显示|表示|可见|的|为|是|与|和|及)")


def strip_source_number(text):
    """A leading arithmetic operand must not be mistaken for a sheet label."""
    stripped = _SOURCE_NUMBER.sub("", text, count=1)
    return text if re.match(r"^[×÷+\-−*/=<>≤≥]", stripped) else stripped


def strip_caption_number(text):
    """Caption locators are separate from actual notes and in-body references."""
    stripped = _CAPTION_NUMBER.sub("", text, count=1)
    if stripped == text or _CAPTION_REFERENCE.match(stripped):
        return text
    return stripped


def option_label_pattern(identifier):
    punctuation = r"(?:[.．](?!\d)|[、:：)）])" if identifier.isdecimal() else r"[.．、:：)）]"
    return re.compile(
        r"^\s*(?:[（(]\s*"
        + re.escape(identifier)
        + r"\s*[)）]|"
        + re.escape(identifier)
        + r"\s*"
        + punctuation
        + r")\s*"
    )


def adjacent_to_image(blocks, index):
    return any(
        0 <= nearby < len(blocks)
        and isinstance(blocks[nearby], dict)
        and blocks[nearby].get("type") == "image"
        for nearby in (index - 1, index + 1)
    )


def _clean_captions(blocks):
    # Read adjacency before removing anything, so indices never drift mid-pass.
    result = []
    for index, block in enumerate(blocks):
        if block["type"] == "text" and adjacent_to_image(blocks, index):
            text = strip_caption_number(block["text"])
            if text != block["text"]:
                if not text.strip():
                    continue
                block["text"] = text
        result.append(block)
    return result


def clean_numbering(content):
    """Only strip the first text block's label; decimals, quantities and inner lists survive."""
    cleaned = copy.deepcopy(content)
    for block in cleaned["stem"]:
        if block["type"] == "text" and block["text"].strip():
            block["text"] = strip_source_number(block["text"])
            break
    cleaned["stem"] = _clean_captions(cleaned["stem"])
    for option in cleaned["options"]:
        identifier = option["id"]
        label = option_label_pattern(identifier)
        has_picture = any(block["type"] == "image" for block in option["content"])
        for index, block in enumerate(option["content"]):
            if block["type"] == "text" and block["text"].strip():
                text = label.sub("", block["text"], count=1)
                if has_picture and text.strip() == identifier:
                    text = ""
                if not text.strip():
                    option["content"].pop(index)
                else:
                    block["text"] = text
                break
        option["content"] = _clean_captions(option["content"])
    return cleaned
