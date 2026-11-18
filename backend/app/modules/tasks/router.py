"""A36-A40 task routes. Only publication accepts a JSON request body."""

from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from ...request_body import body_model
from .schemas import CollectionFilters, PublishTaskRequest, TaskFilters


def build_router(service, settings):
    router = APIRouter(prefix="/api/v1/teacher")

    def raw(request):
        return request.cookies.get(settings.cookie_name)

    def csrf(request):
        return request.headers.get("x-csrf-token")

    @router.get("/tasks", operation_id="A36")
    def list_tasks(request: Request):
        return service.list(raw(request), TaskFilters.model_validate(dict(request.query_params)))

    @router.get("/tasks/{taskId}", operation_id="A37")
    def read_task(request: Request, taskId: UUID):
        return service.read(raw(request), taskId)

    @router.post("/tasks", operation_id="A38")
    async def publish_task(request: Request):
        model = await body_model(request, PublishTaskRequest)
        result = await run_in_threadpool(service.publish, raw(request), csrf(request), model)
        return JSONResponse(result, status_code=200 if result["replayed"] else 201)

    @router.post("/tasks/{taskId}/close", operation_id="A39")
    def close_task(request: Request, taskId: UUID):
        return service.close(raw(request), csrf(request), taskId)

    @router.get("/tasks/{taskId}/collection", operation_id="A40")
    def collection(request: Request, taskId: UUID):
        return service.collection(
            raw(request), taskId, CollectionFilters.model_validate(dict(request.query_params))
        )

    return router
