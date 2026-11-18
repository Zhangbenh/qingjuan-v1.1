from uuid import UUID

from fastapi import APIRouter, Request

from .schemas import PerformanceFilters, StudentFilters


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

    return router
