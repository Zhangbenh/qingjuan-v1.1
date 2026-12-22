from fastapi import APIRouter, Request

from .schemas import StudentLeaderboardFilters, TeacherLeaderboardFilters


def build_teacher_router(service, settings):
    router = APIRouter(prefix="/api/v1/teacher/learning")

    @router.get("/leaderboards", operation_id="R04")
    def teacher_leaderboards(request: Request):
        return service.teacher_leaderboards(
            request.cookies.get(settings.cookie_name),
            TeacherLeaderboardFilters.model_validate(dict(request.query_params)),
        )

    return router


def build_student_router(service, settings):
    router = APIRouter(prefix="/api/v1/student")

    @router.get("/leaderboards", operation_id="R05")
    def student_leaderboards(request: Request):
        return service.student_leaderboards(
            request.cookies.get(settings.cookie_name),
            StudentLeaderboardFilters.model_validate(dict(request.query_params)),
        )

    return router
