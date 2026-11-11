"""Private local storage with exclusive creation, bounded reads and no public directory mount."""

import os
import stat
from pathlib import Path, PurePosixPath

from .images import MAX_FILE_BYTES


class InvalidStoragePath(ValueError):
    pass


class StoredSizeMismatch(OSError):
    pass


def checked_path(media_root, storage_key):
    root = Path(media_root).expanduser().resolve()
    if not isinstance(storage_key, str) or not storage_key or "\\" in storage_key:
        raise InvalidStoragePath("Invalid private media key")
    key = PurePosixPath(storage_key)
    if key.is_absolute() or ".." in key.parts or storage_key != key.as_posix() or not key.parts:
        raise InvalidStoragePath("Invalid private media key")
    path = root.joinpath(*key.parts)
    cursor = root
    for part in key.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise InvalidStoragePath("Private media links are not followed")
    if not path.resolve().is_relative_to(root):
        raise InvalidStoragePath("Private media key escaped its root")
    return path


def store_original(media_root, media_id, extension, data):
    if extension not in {"png", "jpg", "webp"} or not 0 < len(data) <= MAX_FILE_BYTES:
        raise ValueError("Unverified image storage input")
    root = Path(media_root).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    root.chmod(0o700)
    storage_key = f"{media_id.hex[:2]}/{media_id}.{extension}"
    path = checked_path(root, storage_key)
    path.parent.mkdir(mode=0o700, exist_ok=True)
    path.parent.chmod(0o700)
    created = False
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        created = True
        with os.fdopen(descriptor, "wb") as handle:
            if handle.write(data) != len(data):
                raise OSError("Incomplete private media write")
            handle.flush()
            os.fsync(handle.fileno())
    except Exception:
        if created:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass  # A read-only audit reports this orphan; never mask the original failure.
        raise
    return storage_key


def remove_original(media_root, storage_key):
    checked_path(media_root, storage_key).unlink(missing_ok=True)


def read_original(media_root, storage_key, expected_size):
    path = checked_path(media_root, storage_key)
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise InvalidStoragePath("Private media is not a regular file")
        if info.st_size != expected_size or not 0 < info.st_size <= MAX_FILE_BYTES:
            raise StoredSizeMismatch("Private media size does not match its metadata")
        data = handle.read(MAX_FILE_BYTES + 1)
    if len(data) != expected_size:
        raise StoredSizeMismatch("Private media size changed while reading")
    return data
