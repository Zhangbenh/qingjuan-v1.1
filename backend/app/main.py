"""Local identity, roster, question and paper services. Future APIs remain 404s."""

import logging
from contextlib import asynccontextmanager
from time import monotonic
from uuid import uuid4

import psycopg
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg_pool import PoolTimeout
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.requests import Request as StarletteRequest

from .config import Settings
from .db import Database
from .errors import ApiError
from .modules.auth.router import build_router as auth_router
from .modules.auth.service import AuthService
from .modules.classes.router import build_router as classes_router
from .modules.classes.service import ClassService
from .modules.media.router import build_router as media_router
from .modules.media.service import MediaService
from .modules.papers.router import build_router as papers_router
from .modules.papers.service import PaperService
from .modules.questions.router import build_router as questions_router
from .modules.questions.service import QuestionService
from .request_policy import find_policy
from .security import check_origin

LOGGER = logging.getLogger("qingjuan.requests")
DEPENDENCY_ERRORS = (
    psycopg.OperationalError,
    psycopg.InterfaceError,
    psycopg.errors.QueryCanceled,
    PoolTimeout,
)


def error_response(request, error, settings, headers=None):
    trace = getattr(request.state, "trace_id", str(uuid4()))
    response_headers = {"X-Trace-Id": trace, "Cache-Control": "no-store", **(headers or {})}
    if error.retry_after:
        response_headers["Retry-After"] = str(error.retry_after)
    response = JSONResponse(error.body(trace), status_code=error.status, headers=response_headers)
    if error.clear_cookie:
        response.delete_cookie(
            settings.cookie_name,
            path="/",
            secure=settings.cookie_secure,
            httponly=True,
            samesite="lax",
        )
    return response


def validation_error(errors):
    if any(item["type"] == "json_invalid" for item in errors):
        return ApiError("INVALID_JSON")
    return ApiError(
        "VALIDATION_ERROR",
        fields=[
            {
                "field": ".".join(str(part) for part in item["loc"])[:200] or "body",
                "code": item["type"][:80],
                "message": "缺少必填字段" if item["type"] == "missing" else "字段格式或取值不正确",
            }
            for item in errors[:100]
        ],
    )


class RequestBoundary:
    def __init__(self, app, settings, auth):
        self.app, self.settings, self.auth = app, settings, auth

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        trace = str(uuid4())
        scope.setdefault("state", {})["trace_id"] = trace
        request = StarletteRequest(scope)
        headers = Headers(scope=scope)
        method, path = scope["method"], scope["path"]
        operation = find_policy(method, path)
        status = 500
        started = monotonic()
        sent = False

        async def traced_send(message):
            nonlocal status, sent
            if message["type"] == "http.response.start":
                sent = True
                status = message["status"]
                original = [
                    (k, v)
                    for k, v in message.get("headers", [])
                    if k.lower() not in {b"x-trace-id", b"cache-control"}
                ]
                message["headers"] = original + [
                    (b"x-trace-id", trace.encode()),
                    (
                        b"cache-control",
                        b"private, no-store"
                        if operation is not None
                        and operation.operation_id == "A12"
                        and status == 200
                        else b"no-store",
                    ),
                ]
            await send(message)

        try:
            if method in {"POST", "PUT", "PATCH", "DELETE"}:
                if len(headers.getlist("origin")) > 1:
                    raise ApiError("ORIGIN_NOT_ALLOWED")
                check_origin(headers, self.settings.allowed_origins)
            if operation is not None:
                if len(headers.getlist("x-csrf-token")) > 1:
                    raise ApiError("CSRF_INVALID")
                raw = request.cookies.get(self.settings.cookie_name)
                if operation.authenticated:
                    await run_in_threadpool(
                        self.auth.precheck,
                        raw,
                        headers.get("x-csrf-token"),
                        check_write=method in {"POST", "PUT", "PATCH", "DELETE"},
                        teacher=operation.teacher,
                    )
                pairs = request.query_params.multi_items()
                if len({key for key, _ in pairs}) != len(pairs) or any(
                    key not in operation.query_fields for key, _ in pairs
                ):
                    raise ApiError(
                        "VALIDATION_ERROR",
                        fields=[
                            {
                                "field": "query",
                                "code": "invalid_query",
                                "message": "查询参数不能重复，且只能包含该接口支持的字段",
                            }
                        ],
                    )
                if operation.body_kind != "none":
                    media_type = headers.get("content-type", "").split(";", 1)[0].strip().lower()
                    expected = (
                        "application/json"
                        if operation.body_kind == "json"
                        else "multipart/form-data"
                    )
                    if media_type != expected:
                        raise ApiError("UNSUPPORTED_MEDIA_TYPE")
            # Count actual bytes, including chunked requests and multipart framing.
            limit = (
                self.settings.upload_max_body_bytes
                if operation is not None and operation.body_kind == "multipart"
                else self.settings.max_body_bytes
            )
            chunks, size = [], 0
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                chunk = message.get("body", b"")
                size += len(chunk)
                if size > limit:
                    raise ApiError("PAYLOAD_TOO_LARGE")
                chunks.append(chunk)
                if not message.get("more_body", False):
                    break
            payload = b"".join(chunks)
            if operation is not None and operation.body_kind == "none" and payload:
                raise ApiError(
                    "VALIDATION_ERROR",
                    fields=[
                        {
                            "field": "body",
                            "code": "extra_forbidden",
                            "message": "此接口不接收请求体",
                        }
                    ],
                )
            delivered = False

            async def body_receive():
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {"type": "http.request", "body": payload, "more_body": False}
                return await receive()

            await self.app(scope, body_receive, traced_send)
        except ApiError as error:
            if not sent:
                await error_response(request, error, self.settings)(scope, receive, traced_send)
        except DEPENDENCY_ERRORS:
            if not sent:
                await error_response(request, ApiError("DEPENDENCY_UNAVAILABLE"), self.settings)(
                    scope, receive, traced_send
                )
        except Exception as error:  # noqa: BLE001 -- final HTTP boundary must redact unknown failures
            LOGGER.error("request_failure trace=%s kind=%s", trace, type(error).__name__)
            if not sent:
                await error_response(request, ApiError("INTERNAL_ERROR"), self.settings)(
                    scope, receive, traced_send
                )
        finally:
            # Never include query strings, body values, Cookie, or database exceptions.
            LOGGER.info(
                "request trace=%s method=%s status=%s duration_ms=%.1f",
                trace,
                method,
                status,
                (monotonic() - started) * 1000,
            )


def create_app(settings: Settings | None = None):
    settings = settings or Settings.from_env()
    LOGGER.setLevel(logging.INFO)
    if not LOGGER.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
        LOGGER.addHandler(handler)
    db = Database(settings)
    auth = AuthService(db, settings)

    @asynccontextmanager
    async def lifespan(app):
        # Keep liveness available during DB outages; business calls fail explicitly with 503.
        logging.getLogger("psycopg.pool").setLevel(logging.CRITICAL)
        db.pool.open(wait=False)
        yield
        db.pool.close()

    app = FastAPI(
        title="青卷本地服务",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
        redirect_slashes=False,
    )
    app.state.settings, app.state.db, app.state.auth = settings, db, auth
    questions = QuestionService(auth)
    media = MediaService(auth, settings.media_root)
    app.state.questions, app.state.media = questions, media
    papers = PaperService(auth)
    app.state.papers = papers
    app.include_router(auth_router(auth, settings))
    app.include_router(classes_router(ClassService(auth), settings))
    app.include_router(questions_router(questions, settings))
    app.include_router(media_router(media, settings))
    app.include_router(papers_router(papers, settings))
    app.add_middleware(RequestBoundary, settings=settings, auth=auth)

    @app.exception_handler(ApiError)
    async def api_error(request: Request, error: ApiError):
        return error_response(request, error, settings)

    @app.exception_handler(RequestValidationError)
    @app.exception_handler(ValidationError)
    async def invalid(request: Request, error):
        return error_response(request, validation_error(error.errors()), settings)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException):
        code = {
            400: "INVALID_JSON",
            401: "SESSION_REQUIRED",
            403: "FORBIDDEN",
            404: "RESOURCE_NOT_FOUND",
            405: "METHOD_NOT_ALLOWED",
            413: "PAYLOAD_TOO_LARGE",
            415: "UNSUPPORTED_MEDIA_TYPE",
            422: "VALIDATION_ERROR",
        }.get(error.status_code, "INTERNAL_ERROR")
        return error_response(request, ApiError(code), settings, error.headers)

    @app.get("/health/live")
    def live():
        return {"status": "alive"}

    @app.get("/health/ready")
    def ready():
        try:
            db.ready()
        except (psycopg.Error, PoolTimeout):
            raise ApiError("DEPENDENCY_UNAVAILABLE") from None
        return {"status": "ready"}

    return app
