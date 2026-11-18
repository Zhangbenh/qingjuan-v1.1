"""Bounded static-image verification; successful uploads retain the original bytes."""

import re
import unicodedata
import warnings
from io import BytesIO
from pathlib import PurePosixPath

from PIL import Image, UnidentifiedImageError

from ...errors import ApiError

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 25_000_000
FORMATS = {
    "PNG": ("image/png", "png"),
    "JPEG": ("image/jpeg", "jpg"),
    "WEBP": ("image/webp", "webp"),
}
Image.MAX_IMAGE_PIXELS = MAX_PIXELS


def original_name(filename):
    if not isinstance(filename, str):
        raise ApiError("VALIDATION_ERROR")
    name = PurePosixPath(filename.replace("\\", "/")).name.strip()
    if (
        not name
        or name in {".", ".."}
        or len(name) > 255
        or any(unicodedata.category(char).startswith("C") for char in name)
    ):
        raise ApiError("VALIDATION_ERROR")
    return name


def inspect_image(data, *, max_bytes=MAX_FILE_BYTES):
    if not data:
        raise ApiError("INVALID_IMAGE")
    if len(data) > max_bytes:
        raise ApiError("FILE_TOO_LARGE")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as image:
                actual_format = image.format
                if actual_format not in FORMATS:
                    raise ApiError("UNSUPPORTED_MEDIA_TYPE")
                width, height = image.size
                if width <= 0 or height <= 0 or width * height > MAX_PIXELS:
                    raise ApiError("INVALID_IMAGE")
                if getattr(image, "n_frames", 1) != 1 or getattr(image, "is_animated", False):
                    raise ApiError("INVALID_IMAGE")
                image.verify()
            # verify() alone does not force every codec to decode its pixel stream.
            with Image.open(BytesIO(data)) as image:
                image.load()
        return FORMATS[actual_format]
    except UnidentifiedImageError:
        if re.search(rb"<svg(?:\s|>)", data[:4096], re.IGNORECASE):
            raise ApiError("UNSUPPORTED_MEDIA_TYPE") from None
        raise ApiError("INVALID_IMAGE") from None
    except (
        OSError,
        ValueError,
        SyntaxError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ):
        raise ApiError("INVALID_IMAGE") from None
