from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from ...request_body import body_model
from ..auth.credentials import resolve_credential
from .schemas import (
    SaveStudentAnswerRequest,
    StudentReceiptQuery,
    StudentTaskFilters,
    SubmitAnswersRequest,
)


def build_router(service, settings):
    router = APIRouter(prefix="/api/v1/student")

    def raw(request):
        return resolve_credential(request, settings)

    def csrf(request):
        return request.headers.get("x-csrf-token")

    @router.get("/tasks", operation_id="A49")
    def listing(request: Request):
        return service.list(
            raw(request), StudentTaskFilters.model_validate(dict(request.query_params))
        )

    @router.get("/tasks/{taskId}", operation_id="A50")
    def read(request: Request, taskId: UUID):
        return service.read(raw(request), taskId)

    @router.post("/tasks/{taskId}/start", operation_id="A51")
    def start(request: Request, taskId: UUID):
        return service.start(raw(request), csrf(request), taskId)

    @router.put("/tasks/{taskId}/answers/{paperItemId}", operation_id="A52")
    async def save(request: Request, taskId: UUID, paperItemId: UUID):
        model = await body_model(request, SaveStudentAnswerRequest)
        result, created = await run_in_threadpool(
            service.save, raw(request), csrf(request), taskId, paperItemId, model
        )
        return JSONResponse(result, status_code=201 if created else 200)

    @router.post("/tasks/{taskId}/submit", operation_id="A53")
    async def submit(request: Request, taskId: UUID):
        model = await body_model(request, SubmitAnswersRequest)
        return await run_in_threadpool(service.submit, raw(request), csrf(request), taskId, model)

    @router.get("/tasks/{taskId}/receipt", operation_id="A54")
    def receipt(request: Request, taskId: UUID):
        query = StudentReceiptQuery.model_validate(dict(request.query_params))
        return service.receipt(
            raw(request),
            taskId,
            include_result=query.includeResult,
            include_review=query.includeReview,
            include_review_path=query.includeReviewPath,
        )

    @router.get("/tasks/{taskId}/submission-status", operation_id="A75")
    def submission_status(request: Request, taskId: UUID):
        return service.submission_status(raw(request), taskId)

    return router
