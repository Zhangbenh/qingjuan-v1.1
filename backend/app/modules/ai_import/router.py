"""AI import HTTP routes. Authentication is a Bearer key, not a login cookie."""

from uuid import UUID

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException

from ...errors import ApiError
from ...request_body import body_model
from ..media.images import MAX_FILE_BYTES
from .schemas import (
    BatchListFilters,
    ConfirmRequest,
    DuplicateCheckRequest,
    QuestionSubmitRequest,
    QuestionUpdateRequest,
    SealRequest,
    WithdrawRequest,
)


def build_router(service):
    router = APIRouter(prefix="/api/v1/ai-import")

    def admit(request, *, media=False):
        key_id = getattr(request.state, "ai_import_limit_key", None)
        if key_id is None:
            return None
        return key_id

    @router.get("/me", operation_id="AI01")
    def me(request: Request):
        return service.me(request)

    @router.get("/books", operation_id="AI02")
    def books(request: Request):
        return service.books(request)

    @router.get("/books/{bookId}/knowledge-points", operation_id="AI03")
    def knowledge_points(request: Request, bookId: UUID):
        return service.knowledge_points(request, bookId)

    @router.post("/duplicate-checks", operation_id="AI04")
    async def duplicate_checks(request: Request):
        model = await body_model(request, DuplicateCheckRequest)
        return await run_in_threadpool(service.duplicate_check, request, model)

    @router.post("/media", operation_id="AI05", status_code=201)
    async def upload(request: Request):
        try:
            form = await request.form(max_files=1, max_fields=0)
        except (HTTPException, ValueError) as error:
            if isinstance(error, HTTPException) and error.status_code != 400:
                raise
            raise ApiError("VALIDATION_ERROR") from None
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
        finally:
            await form.close()
        return await run_in_threadpool(service.upload, request, filename, data)

    @router.get("/media/{mediaId}", operation_id="AI06")
    def media(request: Request, mediaId: UUID):
        result = service.read_media(request, mediaId)
        return Response(
            result.data,
            media_type=result.mime_type,
            headers={
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Disposition": f'inline; filename="{result.filename}"',
            },
        )

    @router.post("/questions", operation_id="AI07")
    async def submit(request: Request):
        model = await body_model(request, QuestionSubmitRequest)
        body, status = await run_in_threadpool(service.submit, request, model)
        return JSONResponse(body, status_code=status)

    @router.get("/batches", operation_id="AI08")
    def batches(request: Request):
        filters = BatchListFilters.model_validate(dict(request.query_params))
        return service.list_batches(request, filters)

    @router.get("/batches/{clientBatchId}", operation_id="AI09")
    def batch(request: Request, clientBatchId: str):
        return service.get_batch(request, clientBatchId)

    @router.get("/batches/{clientBatchId}/questions/{importKey}", operation_id="AI10")
    def question(request: Request, clientBatchId: str, importKey: str):
        return service.get_question(request, clientBatchId, importKey)

    @router.put("/batches/{clientBatchId}/questions/{importKey}", operation_id="AI11")
    async def update(request: Request, clientBatchId: str, importKey: str):
        model = await body_model(request, QuestionUpdateRequest)
        return await run_in_threadpool(
            service.update_question, request, clientBatchId, importKey, model
        )

    @router.delete("/batches/{clientBatchId}/questions/{importKey}", operation_id="AI12")
    def withdraw_question(request: Request, clientBatchId: str, importKey: str):
        return service.withdraw_question(request, clientBatchId, importKey)

    @router.post("/batches/{clientBatchId}/seal", operation_id="AI13")
    async def seal(request: Request, clientBatchId: str):
        model = await body_model(request, SealRequest)
        return await run_in_threadpool(service.seal, request, clientBatchId, model)

    @router.post("/batches/{clientBatchId}/confirm", operation_id="AI14")
    async def confirm(request: Request, clientBatchId: str):
        model = await body_model(request, ConfirmRequest)
        return await run_in_threadpool(service.confirm, request, clientBatchId, model)

    @router.post("/batches/{clientBatchId}/withdraw", operation_id="AI15")
    async def withdraw_batch(request: Request, clientBatchId: str):
        await body_model(request, WithdrawRequest)
        return await run_in_threadpool(service.withdraw_batch, request, clientBatchId)

    return router
