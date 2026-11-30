from uuid import UUID

from fastapi import APIRouter, Request

from .schemas import AnalysisFilters, RespondentFilters, ResultsFilters


def build_router(service, settings):
    router = APIRouter(prefix="/api/v1/teacher/tasks")

    @router.get("/{taskId}/analysis", operation_id="A47")
    def analysis(request: Request, taskId: UUID):
        return service.analysis(
            request.cookies.get(settings.cookie_name),
            taskId,
            AnalysisFilters.model_validate(dict(request.query_params)),
        )

    @router.get("/{taskId}/results", operation_id="A48")
    def results(request: Request, taskId: UUID):
        return service.results(
            request.cookies.get(settings.cookie_name),
            taskId,
            ResultsFilters.model_validate(dict(request.query_params)),
        )

    @router.get("/{taskId}/analysis/questions/{paperItemId}/respondents", operation_id="A74")
    def respondents(request: Request, taskId: UUID, paperItemId: UUID):
        return service.respondents(
            request.cookies.get(settings.cookie_name),
            taskId,
            paperItemId,
            RespondentFilters.model_validate(dict(request.query_params)),
        )

    return router
