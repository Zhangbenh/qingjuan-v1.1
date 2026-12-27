"""A13-A19 paper routes; complete body writes preserve exact Decimal input."""

from uuid import UUID

from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool

from ...errors import ApiError
from ...request_body import body_model
from .assembly import AssemblyService
from .mastery import MasteryService
from .schemas import (
    AutoAssemblyDrawRequest,
    AutoAssemblyMasteryRequest,
    AutoAssemblyScopeRequest,
    PaperCopyRequest,
    PaperCreateRequest,
    PaperFilters,
    PaperSaveRequest,
    PaperStatusRequest,
    TokenModel,
)


def query_values(request):
    pairs = request.query_params.multi_items()
    if len(pairs) != len({key for key, _ in pairs}):
        raise ApiError("VALIDATION_ERROR")
    return dict(pairs)


def build_router(service, settings):
    router = APIRouter(prefix="/api/v1/teacher")
    assembly = AssemblyService(service.auth)
    mastery = MasteryService(service.auth)

    def raw(request):
        return request.cookies.get(settings.cookie_name)

    def csrf(request):
        return request.headers.get("x-csrf-token")

    @router.get("/papers", operation_id="A13")
    def list_papers(request: Request):
        return service.list(raw(request), PaperFilters.model_validate(query_values(request)))

    @router.post("/papers/auto-assembly/scope", operation_id="A89")
    async def auto_assembly_scope(request: Request):
        model = await body_model(request, AutoAssemblyScopeRequest)
        return await run_in_threadpool(assembly.scope, raw(request), csrf(request), model)

    @router.post("/papers/auto-assembly/draw", operation_id="A90")
    async def auto_assembly_draw(request: Request):
        model = await body_model(request, AutoAssemblyDrawRequest)
        return await run_in_threadpool(assembly.draw, raw(request), csrf(request), model)

    @router.post("/papers/auto-assembly/mastery", operation_id="A91")
    async def auto_assembly_mastery(request: Request):
        model = await body_model(request, AutoAssemblyMasteryRequest)
        return await run_in_threadpool(mastery.mastery, raw(request), csrf(request), model)

    @router.get("/papers/{paperId}", operation_id="A14")
    def read_paper(request: Request, paperId: UUID):
        return service.read(raw(request), paperId)

    @router.post("/papers", operation_id="A15", status_code=201)
    async def create_paper(request: Request):
        model = await body_model(request, PaperCreateRequest)
        return await run_in_threadpool(service.create, raw(request), csrf(request), model)

    @router.put("/papers/{paperId}", operation_id="A16")
    async def save_paper(request: Request, paperId: UUID):
        model = await body_model(request, PaperSaveRequest)
        return await run_in_threadpool(service.save, raw(request), csrf(request), paperId, model)

    @router.post("/papers/{paperId}/copy", operation_id="A17", status_code=201)
    async def copy_paper(request: Request, paperId: UUID):
        model = await body_model(request, PaperCopyRequest)
        return await run_in_threadpool(service.copy, raw(request), csrf(request), paperId, model)

    @router.patch("/papers/{paperId}/status", operation_id="A18")
    async def archive_paper(request: Request, paperId: UUID):
        model = await body_model(request, PaperStatusRequest)
        return await run_in_threadpool(service.archive, raw(request), csrf(request), paperId, model)

    @router.delete("/papers/{paperId}", operation_id="A19")
    def delete_paper(request: Request, paperId: UUID):
        query = TokenModel.model_validate(query_values(request))
        return service.delete(raw(request), csrf(request), paperId, query.expectedUpdatedAt)

    return router
