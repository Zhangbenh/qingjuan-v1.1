"""A62–A66: task upload and reads; the final questions are ordinary teacher drafts."""

from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException

from ...errors import ApiError
from ...request_body import body_model
from .schemas import CreateRequest, JobFilters, RunRequest


def build_router(service, settings):
    router = APIRouter(prefix="/api/v1/teacher/question-recognitions")

    @router.get("", operation_id="A63")
    def listing(request: Request):
        pairs = request.query_params.multi_items()
        if len(pairs) != len({key for key, _ in pairs}):
            raise ApiError("VALIDATION_ERROR")
        return service.list(
            request.cookies.get(settings.cookie_name), JobFilters.model_validate(dict(pairs))
        )

    @router.get("/{jobId}", operation_id="A64")
    def read(request: Request, jobId: UUID):
        return service.read(request.cookies.get(settings.cookie_name), jobId)

    @router.post("", operation_id="A62", status_code=201)
    async def create(request: Request):
        service.require_available()
        if not service.configured:
            raise ApiError("RECOGNITION_NOT_CONFIGURED")
        try:
            form = await request.form(max_files=10, max_fields=3)
        except (HTTPException, ValueError):
            raise ApiError("VALIDATION_ERROR") from None
        try:
            entries = form.multi_items()
            metadata = {}
            files = []
            for key, value in entries:
                if key == "files" and isinstance(value, UploadFile):
                    files.append(value)
                elif (
                    key in {"requestId", "subject", "bookId"}
                    and isinstance(value, str)
                    and key not in metadata
                ):
                    metadata[key] = value
                else:
                    raise ApiError("VALIDATION_ERROR")
            if not 1 <= len(files) <= 10 or set(metadata) != {"requestId", "subject", "bookId"}:
                raise ApiError("VALIDATION_ERROR")
            model = CreateRequest.model_validate(metadata)
            uploads = []
            total = 0
            for file in files:
                chunks = []
                size = 0
                while chunk := await file.read(256 * 1024):
                    size += len(chunk)
                    total += len(chunk)
                    if size > settings.recognition_max_file_bytes or total > 50 * 1024 * 1024:
                        raise ApiError("PAYLOAD_TOO_LARGE")
                    chunks.append(chunk)
                uploads.append((file.filename or "", b"".join(chunks)))
        finally:
            await form.close()
        result, replayed = await run_in_threadpool(
            service.create,
            request.cookies.get(settings.cookie_name),
            request.headers.get("x-csrf-token"),
            model,
            uploads,
        )
        return JSONResponse(result, status_code=200 if replayed else 201)

    @router.post("/{jobId}/runs", operation_id="A65", status_code=202)
    async def run(request: Request, jobId: UUID):
        service.require_available()
        model = await body_model(request, RunRequest)
        return await run_in_threadpool(
            service.run,
            request.cookies.get(settings.cookie_name),
            request.headers.get("x-csrf-token"),
            jobId,
            model,
        )

    @router.get("/{jobId}/files/{fileId}", operation_id="A66")
    def file(request: Request, jobId: UUID, fileId: UUID):
        data, mime, name = service.file(request.cookies.get(settings.cookie_name), jobId, fileId)
        return Response(
            data,
            media_type=mime,
            headers={
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Disposition": "inline; filename*=UTF-8''" + quote(name, safe=""),
            },
        )

    return router
