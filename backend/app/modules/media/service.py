"""Validated immutable files followed by transactional metadata and private reads."""

import logging
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from ...errors import ApiError
from ..auth.service import timestamp
from . import repository, storage
from .images import inspect_image, original_name

LOGGER = logging.getLogger("qingjuan.media")


@dataclass(frozen=True)
class MediaContent:
    data: bytes
    mime_type: str
    filename: str


def confirmed_abort(error):
    code = getattr(error, "sqlstate", None)
    return bool(code and code != "40003" and code[:2] in {"22", "23", "40", "42"})


class MediaService:
    def __init__(self, auth, media_root):
        self.auth, self.media_root = auth, Path(media_root)

    def store_for_actor(self, conn, actor_id, filename, data):
        name = original_name(filename)
        mime_type, extension = inspect_image(data)
        media_id = uuid4()
        storage_key = storage.store_original(self.media_root, media_id, extension, data)
        try:
            record = repository.insert_media(
                conn,
                {
                    "id": media_id,
                    "original_name": name,
                    "storage_key": storage_key,
                    "mime_type": mime_type,
                    "size_bytes": len(data),
                    "uploaded_by": actor_id,
                },
            )
        except Exception:
            storage.remove_original(self.media_root, storage_key)
            raise
        result = {
            "mediaId": str(record["id"]),
            "originalName": record["original_name"],
            "mimeType": record["mime_type"],
            "sizeBytes": record["size_bytes"],
            "contentUrl": f"{self.auth.settings.external_path_prefix}/api/v1/media/{record['id']}/content",
            "createdAt": timestamp(record["created_at"]),
        }
        result["_storage_key"] = storage_key
        return result

    def read_record(self, record):
        try:
            data = storage.read_original(
                self.media_root, record["storage_key"], record["size_bytes"]
            )
            mime_type, extension = inspect_image(data)
            if mime_type != record["mime_type"]:
                raise ApiError("DEPENDENCY_UNAVAILABLE")
        except (OSError, ValueError, ApiError):
            raise ApiError("DEPENDENCY_UNAVAILABLE") from None
        return MediaContent(data, mime_type, f"{record['id']}.{extension}")

    def upload(self, raw, csrf, filename, data):
        name = original_name(filename)
        mime_type, extension = inspect_image(data)
        media_id, storage_key, body_finished = uuid4(), None, False
        try:
            with self.auth.authorized(raw, csrf, check_write=True, teacher=True) as (conn, user, _):
                storage_key = storage.store_original(self.media_root, media_id, extension, data)
                record = repository.insert_media(
                    conn,
                    {
                        "id": media_id,
                        "original_name": name,
                        "storage_key": storage_key,
                        "mime_type": mime_type,
                        "size_bytes": len(data),
                        "uploaded_by": user["id"],
                    },
                )
                result = {
                    "mediaId": str(record["id"]),
                    "originalName": record["original_name"],
                    "mimeType": record["mime_type"],
                    "sizeBytes": record["size_bytes"],
                    "contentUrl": f"{self.auth.settings.external_path_prefix}/api/v1/media/{record['id']}/content",
                    "createdAt": timestamp(record["created_at"]),
                }
                # No body-side operation follows this marker: the context now commits.
                body_finished = True
        except Exception as failure:
            known_rollback = not body_finished or confirmed_abort(failure)
            if storage_key and known_rollback:
                try:
                    storage.remove_original(self.media_root, storage_key)
                except (OSError, ValueError) as cleanup_error:
                    LOGGER.warning(
                        "media_compensation_failed id=%s kind=%s",
                        media_id,
                        type(cleanup_error).__name__,
                    )
            if body_finished and not known_rollback:
                # A lost COMMIT acknowledgement is not proof of rollback. Keep bytes intact.
                raise ApiError("DEPENDENCY_UNAVAILABLE") from None
            if isinstance(failure, (OSError, storage.InvalidStoragePath)):
                raise ApiError("DEPENDENCY_UNAVAILABLE") from None
            raise
        return result

    def read(self, raw, media_id):
        with self.auth.authorized(raw) as (conn, user, _):
            record = repository.find_media(conn, media_id)
            if record is None or not repository.can_read(conn, record, user):
                raise ApiError("RESOURCE_NOT_FOUND")
            return self.read_record(record)
