"""Immutable task originals and normalized image coordinates in a private directory."""

import hashlib
import os
import stat
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps

from ...errors import ApiError
from ..media.images import inspect_image, original_name
from ..media.storage import checked_path

MAX_SOURCE = 10 * 1024 * 1024


def write_private(root, key, data):
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    root.chmod(0o700)
    path = checked_path(root, key)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.parent.chmod(0o700)
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        if read_private(root, key, len(data)) != data:
            raise ApiError("DEPENDENCY_UNAVAILABLE") from None
        return key
    try:
        with os.fdopen(descriptor, "wb") as target:
            if target.write(data) != len(data):
                raise OSError("incomplete recognition source write")
            target.flush()
            os.fsync(target.fileno())
    except OSError:
        path.unlink(missing_ok=True)
        raise
    return key


def read_private(root, key, expected_size):
    path = checked_path(root, key)
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as source:
        metadata = os.fstat(source.fileno())
        if (
            not stat.S_ISREG(metadata.st_mode)
            or metadata.st_size != expected_size
            or not 0 < expected_size <= MAX_SOURCE
        ):
            raise ApiError("DEPENDENCY_UNAVAILABLE")
        data = source.read(MAX_SOURCE + 1)
    if len(data) != expected_size:
        raise ApiError("DEPENDENCY_UNAVAILABLE")
    return data


def prepare_source(data, name):
    mime, extension = inspect_image(data, max_bytes=MAX_SOURCE)
    filename = original_name(name)
    with Image.open(BytesIO(data)) as original:
        normalized = ImageOps.exif_transpose(original)
        normalized.load()
        width, height = normalized.size
        # The actual bytes given to the model also supply the crop coordinate system.
        if original.getexif().get(274, 1) == 1:
            normalized_bytes, normalized_mime, normalized_ext = data, mime, extension
        else:
            out = BytesIO()
            normalized.save(out, format="PNG")
            normalized_bytes, normalized_mime, normalized_ext = out.getvalue(), "image/png", "png"
            if len(normalized_bytes) > MAX_SOURCE:
                out = BytesIO()
                normalized.convert("RGB").save(out, format="JPEG", quality=95)
                normalized_bytes, normalized_mime, normalized_ext = (
                    out.getvalue(),
                    "image/jpeg",
                    "jpg",
                )
            if len(normalized_bytes) > MAX_SOURCE:
                raise ApiError("PAYLOAD_TOO_LARGE")
    return {
        "fileName": filename,
        "mimeType": mime,
        "extension": extension,
        "sizeBytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "width": width,
        "height": height,
        "normalizedMime": normalized_mime,
        "normalizedExt": normalized_ext,
        "normalizedSize": len(normalized_bytes),
    }, normalized_bytes


def crop_bytes(normalized, bbox):
    if len(bbox) != 4 or not (0 <= bbox[0] < bbox[2] <= 1 and 0 <= bbox[1] < bbox[3] <= 1):
        raise ApiError("RECOGNITION_INVALID_RESULT")
    with Image.open(BytesIO(normalized)) as image:
        width, height = image.size
        rectangle = (
            round(bbox[0] * width),
            round(bbox[1] * height),
            round(bbox[2] * width),
            round(bbox[3] * height),
        )
        if rectangle[0] >= rectangle[2] or rectangle[1] >= rectangle[3]:
            raise ApiError("RECOGNITION_INVALID_RESULT")
        output = BytesIO()
        image.crop(rectangle).save(output, format="PNG")
    data = output.getvalue()
    inspect_image(data)
    return data
