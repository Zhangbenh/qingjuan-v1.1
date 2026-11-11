"""Read-only metadata/file reconciliation. This command never removes or repairs data."""

import os
from pathlib import Path

from ...errors import ApiError
from . import repository, storage
from .images import inspect_image


def audit_storage(db, media_root):
    with db.transaction() as conn:
        records = repository.audit_rows(conn)
    root = Path(media_root).expanduser().resolve()
    result = {
        "ok": True,
        "metadataCount": len(records),
        "fileCount": 0,
        "missingFiles": [],
        "mismatchedFiles": [],
        "unreadableFiles": [],
        "invalidPaths": [],
        "orphanFiles": [],
        "unsafeEntries": [],
        "unreferencedMediaIds": [str(row["id"]) for row in records if not row["referenced"]],
    }
    referenced_keys = set()
    for row in records:
        media_id = str(row["id"])
        try:
            storage.checked_path(root, row["storage_key"])
            referenced_keys.add(row["storage_key"])
            data = storage.read_original(root, row["storage_key"], row["size_bytes"])
            mime_type, _ = inspect_image(data)
            if mime_type != row["mime_type"]:
                result["mismatchedFiles"].append(media_id)
        except FileNotFoundError:
            result["missingFiles"].append(media_id)
        except storage.InvalidStoragePath:
            result["invalidPaths"].append(media_id)
        except (storage.StoredSizeMismatch, ApiError):
            result["mismatchedFiles"].append(media_id)
        except OSError:
            result["unreadableFiles"].append(media_id)
    if root.exists():
        if not root.is_dir():
            raise OSError("Private media root is not a directory")

        def scan_error(error):
            raise error

        for directory, directories, filenames in os.walk(
            root, followlinks=False, onerror=scan_error
        ):
            for name in list(directories):
                path = Path(directory) / name
                if path.is_symlink():
                    result["unsafeEntries"].append(path.relative_to(root).as_posix())
                    directories.remove(name)
            for name in filenames:
                path = Path(directory) / name
                key = path.relative_to(root).as_posix()
                if path.is_symlink() or not path.is_file():
                    result["unsafeEntries"].append(key)
                    continue
                result["fileCount"] += 1
                if key not in referenced_keys:
                    result["orphanFiles"].append(key)
    for key, values in result.items():
        if isinstance(values, list):
            values.sort()
    result["ok"] = not any(
        result[key]
        for key in (
            "missingFiles",
            "mismatchedFiles",
            "unreadableFiles",
            "invalidPaths",
            "unsafeEntries",
        )
    )
    return result
