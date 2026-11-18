from fastapi import APIRouter, Request

from .schemas import DashboardFilters


def build_router(service, settings):
    router = APIRouter(prefix="/api/v1/teacher")

    @router.get("/dashboard", operation_id="A05")
    def dashboard(request: Request):
        return service.read(
            request.cookies.get(settings.cookie_name),
            DashboardFilters.model_validate(dict(request.query_params)),
        )

    return router
