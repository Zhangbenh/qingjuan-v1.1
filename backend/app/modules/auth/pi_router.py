"""Independent Pi authentication; the same AuthService owns limits and revocation."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from ...schemas import LoginRequest
from .credentials import resolve_credential
from .router import apply_cookie


def build_router(service, settings):
    router = APIRouter(prefix="/api/v1/pi")

    def response(result):
        return apply_cookie(
            JSONResponse(result.body), result, settings, cookie_name=settings.pi_cookie_name
        )

    @router.get("/me", operation_id="P03")
    def me(request: Request):
        return response(service.me(resolve_credential(request, settings)))

    @router.post("/auth/login", operation_id="P01")
    def login(request: Request, model: LoginRequest):
        return response(
            service.login(
                resolve_credential(request, settings),
                request.headers.get("x-csrf-token"),
                model,
                request.client.host if request.client else "unknown",
            )
        )

    @router.post("/auth/logout", operation_id="P02")
    def logout(request: Request):
        return response(
            service.logout(
                resolve_credential(request, settings), request.headers.get("x-csrf-token")
            )
        )

    return router
