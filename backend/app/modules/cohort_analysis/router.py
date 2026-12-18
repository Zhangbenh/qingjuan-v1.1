from uuid import UUID

from fastapi import APIRouter, Request

from .schemas import ClassAnalysisFilters, GradeAnalysisFilters


def build_router(service, settings):
    router = APIRouter(prefix="/api/v1/teacher/learning")

    @router.get("/classes/{classId}", operation_id="R02")
    def class_performance(request: Request, classId: UUID):
        return service.class_performance(
            request.cookies.get(settings.cookie_name),
            classId,
            ClassAnalysisFilters.model_validate(dict(request.query_params)),
        )

    @router.get("/grades/{gradeLevel}", operation_id="R03")
    def grade_performance(request: Request, gradeLevel: int):
        return service.grade_performance(
            request.cookies.get(settings.cookie_name),
            gradeLevel,
            GradeAnalysisFilters.model_validate(dict(request.query_params)),
        )

    return router
