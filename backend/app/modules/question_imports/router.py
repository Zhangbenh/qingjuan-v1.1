"""Replay an existing V1 receipt from its original ZIP."""

import tempfile

from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException

from ...errors import ApiError
from .package import CHUNK_BYTES, MAX_ZIP_BYTES


def build_router(service, settings):
    router = APIRouter(prefix="/api/v1")

    @router.post("/teacher/questions/import", operation_id="A55")
    async def import_questions(request: Request):
        try:
            form = await request.form(max_files=1, max_fields=0)
        except (HTTPException, ValueError):
            raise ApiError("VALIDATION_ERROR") from None
        except OSError:
            raise ApiError("DEPENDENCY_UNAVAILABLE") from None
        owned = None
        try:
            try:
                entries = form.multi_items()
                if (
                    len(entries) != 1
                    or entries[0][0] != "file"
                    or not isinstance(entries[0][1], UploadFile)
                ):
                    raise ApiError("VALIDATION_ERROR")
                upload = entries[0][1]
                if not upload.filename or not upload.filename.lower().endswith(".zip"):
                    raise ApiError("UNSUPPORTED_MEDIA_TYPE")
                owned = tempfile.TemporaryFile(mode="w+b", prefix="qingjuan-import-upload-")  # noqa: SIM115 -- closed in finally after multipart is closed before commit
                size = 0
                while chunk := await upload.read(CHUNK_BYTES):
                    size += len(chunk)
                    if size > getattr(settings, "import_max_file_bytes", MAX_ZIP_BYTES):
                        raise ApiError("PAYLOAD_TOO_LARGE")
                    await run_in_threadpool(owned.write, chunk)
                await run_in_threadpool(owned.seek, 0)
            finally:
                # No request-owned multipart file survives into the business transaction.
                await form.close()
            return await run_in_threadpool(
                service.import_file,
                request.cookies.get(settings.cookie_name),
                request.headers.get("x-csrf-token"),
                owned,
            )
        except OSError:
            raise ApiError("DEPENDENCY_UNAVAILABLE") from None
        finally:
            if owned is not None:
                owned.close()

    return router
