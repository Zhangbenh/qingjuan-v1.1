"""A11 multipart upload and A12 authenticated binary image response."""

from uuid import UUID

from fastapi import APIRouter, Request, Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException

from ...errors import ApiError
from ..auth.credentials import resolve_credential
from .images import MAX_FILE_BYTES


def build_router(service, settings):
    router = APIRouter(prefix="/api/v1")

    @router.post("/teacher/media", operation_id="A11", status_code=201)
    async def upload(request: Request):
        try:
            form = await request.form(max_files=1, max_fields=0)
        except (HTTPException, ValueError) as error:
            if isinstance(error, HTTPException) and error.status_code != 400:
                raise
            raise ApiError("VALIDATION_ERROR") from None
        except OSError:
            raise ApiError("DEPENDENCY_UNAVAILABLE") from None
        try:
            entries = form.multi_items()
            if (
                len(entries) != 1
                or entries[0][0] != "file"
                or not isinstance(entries[0][1], UploadFile)
            ):
                raise ApiError("VALIDATION_ERROR")
            file = entries[0][1]
            data = await file.read(MAX_FILE_BYTES + 1)
            filename = file.filename
        except OSError:
            raise ApiError("DEPENDENCY_UNAVAILABLE") from None
        finally:
            try:
                await form.close()
            except OSError:
                raise ApiError("DEPENDENCY_UNAVAILABLE") from None
        # Release request-spooled temporary files before any persistent transaction commits.
        return await run_in_threadpool(
            service.upload,
            request.cookies.get(settings.cookie_name),
            request.headers.get("x-csrf-token"),
            filename,
            data,
        )

    @router.get("/media/{mediaId}/content", operation_id="A12")
    def content(request: Request, mediaId: UUID):
        result = service.read(resolve_credential(request, settings), mediaId)
        return Response(
            result.data,
            media_type=result.mime_type,
            headers={
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Disposition": f'inline; filename="{result.filename}"',
            },
        )

    return router
