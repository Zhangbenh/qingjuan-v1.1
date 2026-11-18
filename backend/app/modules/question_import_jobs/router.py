"""Four authenticated operations; no preflight, polling side effects or auto writes."""

import tempfile
from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException

from ...errors import ApiError
from ...request_body import body_model
from ..question_imports.package import CHUNK_BYTES
from .schemas import JobFilters, JobRunRequest


def build_router(service, settings):
    router = APIRouter(prefix="/api/v1/teacher/question-import-jobs")

    @router.post("", operation_id="A69", status_code=202)
    async def create(request: Request):
        try:
            form = await request.form(max_files=1, max_fields=1)
        except (HTTPException, ValueError):
            raise ApiError("VALIDATION_ERROR") from None
        owned = None
        try:
            try:
                entries = form.multi_items()
                if len(entries) != 2 or {k for k, _ in entries} != {"file", "bookId"}:
                    raise ApiError("VALIDATION_ERROR")
                upload = form["file"]
                if not isinstance(upload, UploadFile) or not isinstance(form["bookId"], str):
                    raise ApiError("VALIDATION_ERROR")
                try:
                    book_id = UUID(form["bookId"])
                except ValueError:
                    raise ApiError("VALIDATION_ERROR") from None
                if not upload.filename or not upload.filename.lower().endswith(".zip"):
                    raise ApiError("UNSUPPORTED_MEDIA_TYPE")
                owned = tempfile.TemporaryFile(mode="w+b", prefix="qingjuan-import-match-")  # noqa: SIM115
                size = 0
                while chunk := await upload.read(CHUNK_BYTES):
                    size += len(chunk)
                    if size > settings.import_max_file_bytes:
                        raise ApiError("PAYLOAD_TOO_LARGE")
                    await run_in_threadpool(owned.write, chunk)
                await run_in_threadpool(owned.seek, 0)
            finally:
                await form.close()
            result = await run_in_threadpool(
                service.create,
                request.cookies.get(settings.cookie_name),
                request.headers.get("x-csrf-token"),
                owned,
                book_id,
            )
            return JSONResponse(result, status_code=200 if result["replayed"] else 202)
        except OSError:
            raise ApiError("DEPENDENCY_UNAVAILABLE") from None
        finally:
            if owned is not None:
                owned.close()

    @router.get("", operation_id="A70")
    def list_jobs(request: Request):
        return service.list(
            request.cookies.get(settings.cookie_name),
            JobFilters.model_validate(dict(request.query_params)),
        )

    @router.get("/{jobId}", operation_id="A71")
    def read(request: Request, jobId: UUID):
        return service.read(request.cookies.get(settings.cookie_name), jobId)

    @router.post("/{jobId}/runs", operation_id="A72", status_code=202)
    async def rerun(request: Request, jobId: UUID):
        model = await body_model(request, JobRunRequest)
        result = await run_in_threadpool(
            service.rerun,
            request.cookies.get(settings.cookie_name),
            request.headers.get("x-csrf-token"),
            jobId,
            model,
        )
        return JSONResponse(result, status_code=200 if result["replayed"] else 202)

    return router
