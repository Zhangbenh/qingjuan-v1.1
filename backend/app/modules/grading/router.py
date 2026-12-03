from uuid import UUID

from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool

from ...request_body import body_model
from .schemas import (
    AnswerFilters,
    ConfirmGradeRequest,
    DiscardFilters,
    QueueFilters,
    SaveGradingDraftRequest,
)


def build_router(service, settings):
    router = APIRouter(prefix="/api/v1/teacher")

    def raw(request):
        return request.cookies.get(settings.cookie_name)

    def csrf(request):
        return request.headers.get("x-csrf-token")

    @router.get("/tasks/{taskId}/grading-queue", operation_id="A41")
    def queue(request: Request, taskId: UUID):
        return service.queue(
            raw(request), taskId, QueueFilters.model_validate(dict(request.query_params))
        )

    @router.get("/tasks/{taskId}/submissions/{taskStudentId}", operation_id="A42")
    def submission(request: Request, taskId: UUID, taskStudentId: UUID):
        return service.submission(raw(request), taskId, taskStudentId)

    @router.get("/tasks/{taskId}/answers/{answerId}", operation_id="A43")
    def answer(request: Request, taskId: UUID, answerId: UUID):
        filters = AnswerFilters.model_validate(dict(request.query_params))
        return service.answer(
            raw(request), taskId, answerId, include_explanation=filters.includeExplanation
        )

    @router.put("/tasks/{taskId}/answers/{answerId}/grading-draft", operation_id="A44")
    async def save_draft(request: Request, taskId: UUID, answerId: UUID):
        model = await body_model(request, SaveGradingDraftRequest)
        return await run_in_threadpool(
            service.save_draft, raw(request), csrf(request), taskId, answerId, model
        )

    @router.delete("/tasks/{taskId}/answers/{answerId}/grading-draft", operation_id="A45")
    def discard_draft(request: Request, taskId: UUID, answerId: UUID):
        model = DiscardFilters.model_validate(dict(request.query_params))
        return service.discard_draft(
            raw(request), csrf(request), taskId, answerId, model.expectedVersion
        )

    @router.put("/tasks/{taskId}/answers/{answerId}/grade", operation_id="A46")
    async def confirm(request: Request, taskId: UUID, answerId: UUID):
        model = await body_model(request, ConfirmGradeRequest)
        return await run_in_threadpool(
            service.confirm, raw(request), csrf(request), taskId, answerId, model
        )

    return router
