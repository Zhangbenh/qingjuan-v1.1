"""Administrator routes A77–A81."""

from uuid import UUID

from fastapi import APIRouter, Request

from ...errors import ApiError
from .schemas import (
    AuditFilters,
    TeacherCreateRequest,
    TeacherFilters,
    TeacherPasswordResetRequest,
    TeacherUpdateRequest,
)
from .service import AdminAccountService


def query_filters(request, model):
    pairs = request.query_params.multi_items()
    if len({key for key, _ in pairs}) != len(pairs):
        raise ApiError(
            "VALIDATION_ERROR",
            fields=[{"field": "query", "code": "duplicate", "message": "查询参数不能重复"}],
        )
    return model.model_validate(dict(pairs))


def build_router(auth, settings):
    router = APIRouter(prefix="/api/v1/admin")
    service = AdminAccountService(auth)

    def raw(request):
        return request.cookies.get(settings.cookie_name)

    def csrf(request):
        return request.headers.get("x-csrf-token")

    @router.get("/teachers", operation_id="A77")
    def list_teachers(request: Request):
        return service.list_teachers(raw(request), query_filters(request, TeacherFilters))

    @router.post("/teachers", operation_id="A78", status_code=201)
    def create_teacher(request: Request, model: TeacherCreateRequest):
        return service.create_teacher(raw(request), csrf(request), model)

    @router.patch("/teachers/{teacherId}", operation_id="A79")
    def update_teacher(request: Request, teacherId: UUID, model: TeacherUpdateRequest):
        return service.update_teacher(raw(request), csrf(request), teacherId, model)

    @router.post("/teachers/{teacherId}/reset-password", operation_id="A80")
    def reset_password(request: Request, teacherId: UUID, model: TeacherPasswordResetRequest):
        return service.reset_password(raw(request), csrf(request), teacherId, model)

    @router.get("/audit-log", operation_id="A81")
    def audit_log(request: Request):
        return service.audit_log(raw(request), query_filters(request, AuditFilters))

    return router
