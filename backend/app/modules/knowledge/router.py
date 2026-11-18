from uuid import UUID

from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool

from ...errors import ApiError
from ...request_body import body_model
from .schemas import NodeCreate, NodeFilters, NodePatch


def build_router(service, settings):
    router = APIRouter(prefix="/api/v1/teacher/knowledge-nodes")

    @router.get("", operation_id="A56")
    def listing(request: Request):
        pairs = request.query_params.multi_items()
        if len(pairs) != len({key for key, _ in pairs}):
            raise ApiError("VALIDATION_ERROR")
        return service.list(
            request.cookies.get(settings.cookie_name),
            NodeFilters.model_validate(dict(request.query_params)),
        )

    @router.get("/{nodeId}", operation_id="A57")
    def read(request: Request, nodeId: UUID):
        return service.read(request.cookies.get(settings.cookie_name), nodeId)

    @router.get("/{nodeId}/usage", operation_id="A60")
    def usage(request: Request, nodeId: UUID):
        if request.query_params:
            raise ApiError("VALIDATION_ERROR")
        return service.usage(request.cookies.get(settings.cookie_name), nodeId)

    @router.post("", operation_id="A58", status_code=201)
    async def create(request: Request):
        model = await body_model(request, NodeCreate)
        return await run_in_threadpool(
            service.write,
            request.cookies.get(settings.cookie_name),
            request.headers.get("x-csrf-token"),
            model,
        )

    @router.patch("/{nodeId}", operation_id="A59")
    async def update(request: Request, nodeId: UUID):
        model = await body_model(request, NodePatch)
        return await run_in_threadpool(
            service.write,
            request.cookies.get(settings.cookie_name),
            request.headers.get("x-csrf-token"),
            model,
            nodeId,
        )

    return router
