from uuid import UUID

from fastapi import APIRouter, Request

from ...errors import ApiError
from ...schemas import ClassFilters
from .rollover import RolloverService
from .schemas import (
    ClassCreateRequest,
    ClassStatusRequest,
    ClassTeachersSaveRequest,
    ClassUpdateRequest,
    NoFilters,
    PageFilters,
    RolloverConfirmRequest,
    RolloverPreviewRequest,
    StudentCreateRequest,
    StudentFilters,
    StudentJoinRequest,
    StudentLeaveRequest,
    StudentPasswordResetRequest,
    StudentTransferRequest,
    StudentUpdateRequest,
)
from .student_service import StudentService


def query_filters(request, model):
    pairs = request.query_params.multi_items()
    if len({key for key, _ in pairs}) != len(pairs):
        raise ApiError(
            "VALIDATION_ERROR",
            fields=[{"field": "query", "code": "duplicate", "message": "查询参数不能重复"}],
        )
    return model.model_validate(dict(pairs))


def build_router(service, settings):
    router = APIRouter(prefix="/api/v1/teacher")
    students = StudentService(service.auth)
    rollover = RolloverService(service.auth)

    def raw(request):
        return request.cookies.get(settings.cookie_name)

    def csrf(request):
        return request.headers.get("x-csrf-token")

    @router.get("/classes/rollover/reminder", operation_id="A88")
    def rollover_reminder(request: Request):
        query_filters(request, NoFilters)
        return rollover.reminder(raw(request))

    @router.get("/classes/rollover/preview", operation_id="A83")
    def preview_rollover(request: Request):
        query_filters(request, NoFilters)
        return rollover.preview(raw(request))

    @router.post("/classes/rollover/preview", operation_id="A84")
    def preview_rollover_post(request: Request, model: RolloverPreviewRequest):
        del model
        return rollover.preview(raw(request), csrf(request), write=True)

    @router.post("/classes/rollover", operation_id="A85")
    def confirm_rollover(request: Request, model: RolloverConfirmRequest):
        return rollover.confirm(raw(request), csrf(request), model)

    @router.get("/classes/rollover/operations", operation_id="A86")
    def list_rollovers(request: Request):
        return rollover.operations(raw(request), query_filters(request, PageFilters))

    @router.post("/classes/rollover/operations/{operationId}/undo", operation_id="A87")
    def undo_rollover(request: Request, operationId: UUID):
        query_filters(request, NoFilters)
        return rollover.undo(raw(request), csrf(request), operationId)

    @router.get("/classes", operation_id="A20")
    def list_classes(request: Request):
        return service.list(raw(request), query_filters(request, ClassFilters))

    @router.post("/classes", operation_id="A22", status_code=201)
    def create_class(request: Request, model: ClassCreateRequest):
        return service.create(raw(request), csrf(request), model)

    @router.get("/classes/{classId}", operation_id="A21")
    def read_class(request: Request, classId: UUID):
        query_filters(request, NoFilters)
        return service.read(raw(request), classId)

    @router.patch("/classes/{classId}", operation_id="A23")
    def rename_class(request: Request, classId: UUID, model: ClassUpdateRequest):
        return service.rename(raw(request), csrf(request), classId, model)

    @router.patch("/classes/{classId}/status", operation_id="A24")
    def archive_class(request: Request, classId: UUID, model: ClassStatusRequest):
        return service.archive(raw(request), csrf(request), classId, model)

    @router.get("/classes/{classId}/teachers", operation_id="A25")
    def read_teachers(request: Request, classId: UUID):
        query_filters(request, NoFilters)
        return service.teachers(raw(request), classId)

    @router.get("/classes/{classId}/teacher-candidates", operation_id="A26")
    def teacher_candidates(request: Request, classId: UUID):
        return service.candidates(raw(request), classId, query_filters(request, PageFilters))

    @router.put("/classes/{classId}/teachers", operation_id="A27")
    def save_teachers(request: Request, classId: UUID, model: ClassTeachersSaveRequest):
        return service.save_teachers(raw(request), csrf(request), classId, model)

    @router.get("/classes/{classId}/students", operation_id="A28")
    def list_students(request: Request, classId: UUID):
        return students.list(raw(request), classId, query_filters(request, StudentFilters))

    @router.post("/classes/{classId}/students", operation_id="A30", status_code=201)
    def create_student(request: Request, classId: UUID, model: StudentCreateRequest):
        return students.create(raw(request), csrf(request), classId, model)

    @router.post("/classes/{classId}/students/join", operation_id="A31")
    def join_student(request: Request, classId: UUID, model: StudentJoinRequest):
        return students.join(raw(request), csrf(request), classId, model)

    @router.get("/classes/{classId}/students/{studentId}", operation_id="A29")
    def read_student(request: Request, classId: UUID, studentId: UUID):
        query_filters(request, NoFilters)
        return students.read(raw(request), classId, studentId)

    @router.patch("/classes/{classId}/students/{studentId}", operation_id="A32")
    def update_student(
        request: Request, classId: UUID, studentId: UUID, model: StudentUpdateRequest
    ):
        return students.update(raw(request), csrf(request), classId, studentId, model)

    @router.post("/classes/{classId}/students/{studentId}/transfer", operation_id="A33")
    def transfer_student(
        request: Request, classId: UUID, studentId: UUID, model: StudentTransferRequest
    ):
        return students.transfer(raw(request), csrf(request), classId, studentId, model)

    @router.post("/classes/{classId}/students/{studentId}/leave", operation_id="A34")
    def leave_student(request: Request, classId: UUID, studentId: UUID, model: StudentLeaveRequest):
        return students.leave(raw(request), csrf(request), classId, studentId, model)

    @router.post("/classes/{classId}/students/{studentId}/reset-password", operation_id="A35")
    def reset_password(
        request: Request, classId: UUID, studentId: UUID, model: StudentPasswordResetRequest
    ):
        return students.reset_password(raw(request), csrf(request), classId, studentId, model)

    return router
