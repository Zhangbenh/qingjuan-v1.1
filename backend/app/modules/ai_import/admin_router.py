"""Administrator cookie routes for AI import batches and keys."""

from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import ValidationError

from ...errors import ApiError
from ...request_body import body_model
from .admin import AdminBatchFilters, AiImportAdminService, KeyCreateRequest


def build_router(service: AiImportAdminService, settings):
    router = APIRouter(prefix="/api/v1/admin/ai-import")

    def raw(request):
        return request.cookies.get(settings.cookie_name)

    def csrf(request):
        return request.headers.get("x-csrf-token")

    @router.get("/batches", operation_id="A92")
    def list_batches(request: Request):
        try:
            filters = AdminBatchFilters.model_validate(
                {
                    key: AdminBatchFilters.integer_query(value) if key in {"page", "pageSize"} else value
                    for key, value in request.query_params.items()
                }
            )
        except ValidationError:
            raise ApiError("VALIDATION_ERROR") from None
        return service.list_batches(raw(request), filters)

    @router.get("/batches/{batchId}", operation_id="A93")
    def read_batch(request: Request, batchId: UUID):
        return service.get_batch(raw(request), batchId)

    @router.get("/keys", operation_id="A94")
    def list_keys(request: Request):
        return service.list_keys(raw(request))

    @router.post("/keys", operation_id="A95", status_code=201)
    async def create_key(request: Request):
        model = await body_model(request, KeyCreateRequest)
        return service.create_key(raw(request), csrf(request), model)

    @router.post("/keys/{keyId}/revoke", operation_id="A96")
    def revoke_key(request: Request, keyId: UUID):
        return service.revoke_key(raw(request), csrf(request), keyId)

    return router
