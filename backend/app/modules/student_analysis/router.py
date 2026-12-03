from uuid import UUID

from fastapi import APIRouter, Request

from .schemas import KnowledgeAnswerFilters, PerformanceFilters, StudentFilters


def build_router(service, settings):
    router = APIRouter(prefix="/api/v1/teacher/learning/students")

    @router.get("", operation_id="A67")
    def students(request: Request):
        return service.students(
            request.cookies.get(settings.cookie_name),
            StudentFilters.model_validate(dict(request.query_params)),
        )

    @router.get("/{studentId}", operation_id="A68")
    def performance(request: Request, studentId: UUID):
        return service.performance(
            request.cookies.get(settings.cookie_name),
            studentId,
            PerformanceFilters.model_validate(dict(request.query_params)),
        )

    @router.get("/{studentId}/knowledge/{pointId}/answers", operation_id="A76")
    def knowledge_answers(request: Request, studentId: UUID, pointId: UUID):
        return service.knowledge_answers(
            request.cookies.get(settings.cookie_name),
            studentId,
            pointId,
            KnowledgeAnswerFilters.model_validate(dict(request.query_params)),
        )

    return router
