"""A06-A10 routing with exact JSON decimals rather than FastAPI's float decoding."""

from uuid import UUID

from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool

from ...errors import ApiError
from ...request_body import body_model
from .drafts import DraftQuestionUpdateRequest, QuestionCreateCommand
from .schemas import (
    QuestionCatalogFilters,
    QuestionFilters,
    QuestionStatusRequest,
)


def question_query(request):
    pairs = request.query_params.multi_items()
    if len(pairs) != len({key for key, _ in pairs}):
        raise ApiError("VALIDATION_ERROR")
    return dict(pairs)


def build_router(service, settings):
    router = APIRouter(prefix="/api/v1/teacher")

    @router.get("/questions", operation_id="A06")
    def list_questions(request: Request):
        filters = QuestionFilters.model_validate(question_query(request))
        return service.list(request.cookies.get(settings.cookie_name), filters)

    @router.get("/questions/catalog", operation_id="A73")
    def question_catalog(request: Request):
        filters = QuestionCatalogFilters.model_validate(question_query(request))
        return service.catalog(request.cookies.get(settings.cookie_name), filters)

    @router.get("/questions/{questionId}", operation_id="A07")
    def read_question(request: Request, questionId: UUID):
        return service.read(request.cookies.get(settings.cookie_name), questionId)

    @router.post("/questions", operation_id="A08", status_code=201)
    async def create_question(request: Request):
        model = await body_model(request, QuestionCreateCommand)
        return await run_in_threadpool(
            service.create,
            request.cookies.get(settings.cookie_name),
            request.headers.get("x-csrf-token"),
            model,
        )

    @router.put("/questions/{questionId}", operation_id="A09")
    async def update_question(request: Request, questionId: UUID):
        model = await body_model(request, DraftQuestionUpdateRequest)
        return await run_in_threadpool(
            service.update,
            request.cookies.get(settings.cookie_name),
            request.headers.get("x-csrf-token"),
            questionId,
            model,
        )

    @router.patch("/questions/{questionId}/status", operation_id="A10")
    async def question_status(request: Request, questionId: UUID):
        model = await body_model(request, QuestionStatusRequest)
        return await run_in_threadpool(
            service.change_status,
            request.cookies.get(settings.cookie_name),
            request.headers.get("x-csrf-token"),
            questionId,
            model,
        )

    @router.delete("/questions/{questionId}", operation_id="A61")
    def delete_question(request: Request, questionId: UUID):
        model = QuestionStatusRequest.model_validate(
            {"status": "active", "expectedUpdatedAt": request.query_params.get("expectedUpdatedAt")}
        )
        return service.delete(
            request.cookies.get(settings.cookie_name),
            request.headers.get("x-csrf-token"),
            questionId,
            model.expectedUpdatedAt,
        )

    return router
