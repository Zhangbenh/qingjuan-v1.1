from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from ...schemas import ChangePasswordRequest, LoginRequest


def apply_cookie(response, result, settings):
    if result.clear_cookie:
        response.delete_cookie(
            settings.cookie_name,
            path="/",
            secure=settings.cookie_secure,
            httponly=True,
            samesite="lax",
        )
    elif result.cookie:
        response.set_cookie(
            settings.cookie_name,
            result.cookie,
            max_age=result.max_age,
            path="/",
            secure=settings.cookie_secure,
            httponly=True,
            samesite="lax",
        )
    return response


def build_router(service, settings):
    router = APIRouter(prefix="/api/v1")

    def response(result):
        return apply_cookie(JSONResponse(result.body), result, settings)

    @router.get("/me", operation_id="A03")
    def me(request: Request):
        return response(service.me(request.cookies.get(settings.cookie_name)))

    @router.post("/auth/login", operation_id="A01")
    def login(request: Request, model: LoginRequest):
        return response(
            service.login(
                request.cookies.get(settings.cookie_name),
                request.headers.get("x-csrf-token"),
                model,
                request.client.host if request.client else "unknown",
            )
        )

    @router.post("/auth/logout", operation_id="A02")
    def logout(request: Request):
        return response(
            service.logout(
                request.cookies.get(settings.cookie_name), request.headers.get("x-csrf-token")
            )
        )

    @router.put("/me/password", operation_id="A04")
    def password(request: Request, model: ChangePasswordRequest):
        return response(
            service.change_password(
                request.cookies.get(settings.cookie_name),
                request.headers.get("x-csrf-token"),
                model,
            )
        )

    return router
