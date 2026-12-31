"""Local identity, roster, question, paper and task services. Future APIs remain 404s."""

import logging
from contextlib import asynccontextmanager
from tempfile import SpooledTemporaryFile
from threading import Lock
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
from .modules.admin_accounts.router import build_router as admin_router
from .modules.ai_import.limiter import AiImportLimiter
from .legacy_routes import (
    DISABLED_IMPORT_OPERATIONS,
    DISABLED_RECOGNITION_OPERATIONS,
    LEGACY_IMPORT_HTTP_ENABLED,
    LEGACY_RECOGNITION_HTTP_ENABLED,
)
from .modules.ai_import.admin import AiImportAdminService
from .modules.ai_import.admin_router import build_router as ai_import_admin_router
from .modules.ai_import.mcp_server import MCP_BODY_LIMIT, build_mcp, current_request, transport_security
from .modules.ai_import.router import build_router as ai_import_router
from .modules.ai_import.service import AiImportService
from .modules.analytics.router import build_router as analytics_router
from .modules.analytics.service import AnalyticsService
from .modules.auth.credentials import resolve_credential
from .modules.auth.pi_router import build_router as pi_auth_router
from .modules.auth.router import build_router as auth_router
from .modules.auth.service import AuthService
from .modules.classes.router import build_router as classes_router
from .modules.classes.service import ClassService
from .modules.cohort_analysis.router import build_router as cohort_analysis_router
from .modules.cohort_analysis.service import CohortAnalysisService
from .modules.dashboard.router import build_router as dashboard_router
from .modules.dashboard.service import DashboardService
from .modules.grading.router import build_router as grading_router
from .modules.grading.service import GradingService
from .modules.knowledge.router import build_router as knowledge_router
from .modules.knowledge.service import KnowledgeService
from .modules.leaderboards.router import build_student_router as student_leaderboards_router
from .modules.leaderboards.router import build_teacher_router as teacher_leaderboards_router
from .modules.leaderboards.service import LeaderboardService
from .modules.media.router import build_router as media_router
from .modules.media.service import MediaService
from .modules.papers.router import build_router as papers_router
from .modules.papers.service import PaperService
from .modules.question_import_jobs.router import build_router as import_jobs_router
from .modules.question_import_jobs.service import QuestionImportJobService
from .modules.question_import_jobs.worker import MatchingWorker
from .modules.question_imports.router import build_router as question_imports_router
from .modules.question_imports.service import QuestionImportService
from .modules.question_recognitions.router import build_router as recognitions_router
from .modules.question_recognitions.service import RecognitionService
from .modules.question_recognitions.worker import RecognitionWorker
from .modules.questions.router import build_router as questions_router
from .modules.questions.service import QuestionService
from .modules.student_analysis.router import build_router as student_analysis_router
from .modules.student_analysis.service import StudentAnalysisService
from .modules.student_tasks.router import build_router as student_tasks_router
from .modules.student_tasks.service import StudentTaskService
from .modules.student_tasks.worker import AutoSubmitWorker
from .modules.subjects.router import build_router as subjects_router
from .modules.tasks.router import build_router as tasks_router
from .modules.tasks.service import TaskService
from .request_policy import find_policy
from .security import check_origin
from .subjects import public_field_message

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
            getattr(request.state, "auth_cookie_name", settings.cookie_name),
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
                "message": public_field_message(item),
            }
            for item in errors[:100]
        ],
    )


class RequestBoundary:
    def __init__(self, app, settings, auth, ai_limiter):
        self.app, self.settings, self.auth = app, settings, auth
        self.ai_limiter = ai_limiter
        self.import_gate = Lock()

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
        importing = operation is not None and operation.operation_id in {"A55", "A69"}
        recognizing = operation is not None and operation.operation_id == "A62"
        admitted = False
        admitted_ai = None
        spool = None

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
                        and operation.operation_id in {"A12", "A66"}
                        and status == 200
                        else b"no-store",
                    ),
                ]
            await send(message)

        try:
            ai_import = operation is not None and operation.ai_import
            credential = (
                resolve_credential(request, self.settings)
                if operation is not None and not ai_import
                else None
            )
            is_write = method in {"POST", "PUT", "PATCH", "DELETE"}
            if is_write and not ai_import:
                if len(headers.getlist("origin")) > 1:
                    raise ApiError("ORIGIN_NOT_ALLOWED")
                check_origin(headers, self.settings.allowed_origins)
            if ai_import:
                if request.cookies.get(self.settings.cookie_name) or request.cookies.get(
                    self.settings.pi_cookie_name
                ):
                    raise ApiError("COOKIE_NOT_ALLOWED")
                header = headers.get("authorization") or ""
                scheme, _, token = header.partition(" ")
                if scheme.lower() == "bearer" and token.strip():
                    from hashlib import sha256

                    limit_key = sha256(token.strip().encode()).hexdigest()
                    request.state.ai_import_limit_key = limit_key
                    # Session stream maintenance is not a tool call, so it does not occupy a write slot.
                    if operation.operation_id not in {"AI17", "AI18"}:
                        self.ai_limiter.admit(limit_key, media=operation.operation_id == "AI05")
                        admitted_ai = (limit_key, operation.operation_id == "AI05")
            if operation is not None:
                if len(headers.getlist("x-csrf-token")) > 1:
                    raise ApiError("CSRF_INVALID")
                raw = credential
                if operation.authenticated:
                    csrf = headers.get("x-csrf-token")
                    await run_in_threadpool(
                        self.auth.precheck,
                        raw,
                        csrf,
                        # Web reads can bind the tab's session to the current browser cookie.
                        check_write=is_write or (method == "GET" and csrf is not None),
                        teacher=operation.teacher,
                        student=operation.student,
                        admin=operation.admin,
                    )
                if (
                    not LEGACY_IMPORT_HTTP_ENABLED
                    and operation.operation_id in DISABLED_IMPORT_OPERATIONS
                ):
                    raise ApiError("QUESTION_IMPORT_DISABLED")
                if operation.operation_id in DISABLED_RECOGNITION_OPERATIONS and (
                    not LEGACY_RECOGNITION_HTTP_ENABLED or self.settings.recognition_archived
                ):
                    # Refuse before reading uploads, validating archived request DTOs or touching jobs.
                    raise ApiError(
                        "RECOGNITION_DISABLED"
                        if not LEGACY_RECOGNITION_HTTP_ENABLED
                        else "RECOGNITION_ARCHIVED"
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
            # Admission happens before accepting the large body; this lock is process-local.
            if importing:
                admitted = self.import_gate.acquire(blocking=False)
                if not admitted:
                    raise ApiError("RATE_LIMITED", retry_after=1)
                # Finally owns cleanup across disconnects, validation failures and ASGI responses.
            if importing or recognizing:
                spool = SpooledTemporaryFile(max_size=1024 * 1024, mode="w+b")  # noqa: SIM115 -- finally owns cleanup
            # Count actual bytes, including chunked requests and multipart framing.
            limit = (
                self.settings.recognition_max_body_bytes
                if recognizing
                else self.settings.import_max_body_bytes
                if importing
                else MCP_BODY_LIMIT
                if operation is not None and operation.operation_id == "AI16"
                else self.settings.upload_max_body_bytes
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
                if spool is not None:
                    await run_in_threadpool(spool.write, chunk)
                else:
                    chunks.append(chunk)
                if not message.get("more_body", False):
                    break
            payload = b"".join(chunks)
            if spool is not None:
                await run_in_threadpool(spool.seek, 0)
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
                    if spool is not None:
                        chunk = await run_in_threadpool(spool.read, 64 * 1024)
                        more = spool.tell() < size
                        delivered = not more
                        return {"type": "http.request", "body": chunk, "more_body": more}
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
            if spool is not None:
                try:
                    spool.close()
                except OSError:
                    LOGGER.warning("import_spool_cleanup_failed trace=%s", trace)
            if admitted:
                self.import_gate.release()
            if admitted_ai:
                self.ai_limiter.release(admitted_ai[0], media=admitted_ai[1])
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
    auto_submit_logger = logging.getLogger("qingjuan.auto_submit")
    auto_submit_logger.setLevel(logging.INFO)
    if not auto_submit_logger.handlers:
        auto_submit_logger.addHandler(LOGGER.handlers[0])
    db = Database(settings)
    auth = AuthService(db, settings)

    @asynccontextmanager
    async def lifespan(app):
        # Keep liveness available during DB outages; business calls fail explicitly with 503.
        logging.getLogger("psycopg.pool").setLevel(logging.CRITICAL)
        db.pool.open(wait=False)
        try:
            if settings.auto_submit_enabled:
                await app.state.auto_submit.start()
            if app.state.recognitions.configured:
                await app.state.recognition_worker.start()
            # Old ZIP matching stays in the codebase, but nothing can enqueue while its HTTP routes are closed.
            if LEGACY_IMPORT_HTTP_ENABLED and app.state.question_import_jobs.configured:
                await app.state.matching_worker.start()
            # Nested test clients re-enter lifespan. The MCP session manager can run only once,
            # so overlapping lifespans share one manager and a later restart gets a new one.
            if app.state.mcp_lifespan_depth == 0:
                if app.state.mcp_manager_started:
                    rebuild_mcp(app)
                app.state.mcp_lifespan = app.state.ai_import_mcp.session_manager.run()
                await app.state.mcp_lifespan.__aenter__()
                app.state.mcp_manager_started = True
            app.state.mcp_lifespan_depth += 1
            try:
                yield
            finally:
                app.state.mcp_lifespan_depth -= 1
                if app.state.mcp_lifespan_depth == 0:
                    await app.state.mcp_lifespan.__aexit__(None, None, None)
        finally:
            await app.state.recognition_worker.stop()
            await app.state.matching_worker.stop()
            if settings.auto_submit_enabled:
                await app.state.auto_submit.stop()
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
    app.state.recognitions = RecognitionService(auth, settings)
    app.state.recognition_worker = RecognitionWorker(app.state.recognitions)
    question_imports = QuestionImportService(auth, settings.media_root)
    app.state.question_imports = question_imports
    app.state.question_import_jobs = QuestionImportJobService(auth, settings)
    app.state.matching_worker = MatchingWorker(app.state.question_import_jobs)
    papers = PaperService(auth)
    app.state.papers = papers
    tasks = TaskService(auth)
    app.state.tasks = tasks
    app.state.knowledge = KnowledgeService(auth, settings.knowledge_maintainer_ids)
    ai_limiter = AiImportLimiter()
    app.state.ai_import = AiImportService(auth, media, ai_limiter)
    app.state.ai_import_admin = AiImportAdminService(auth)
    app.state.mcp_lifespan_depth = 0
    app.state.mcp_manager_started = False

    def rebuild_mcp(target):
        target.state.ai_import_mcp = build_mcp(target.state.ai_import)
        target.state.ai_import_mcp_app = target.state.ai_import_mcp.streamable_http_app(
            streamable_http_path="/mcp",
            max_request_body_size=MCP_BODY_LIMIT,
            transport_security=transport_security(),
        )

    rebuild_mcp(app)
    app.state.student_tasks = StudentTaskService(auth)
    app.state.grading = GradingService(auth)
    app.state.analytics = AnalyticsService(auth)
    app.state.student_analysis = StudentAnalysisService(auth)
    app.state.cohort_analysis = CohortAnalysisService(auth)
    app.state.leaderboards = LeaderboardService(auth)
    app.state.dashboard = DashboardService(auth)
    app.state.auto_submit = AutoSubmitWorker(
        db,
        interval_seconds=settings.auto_submit_interval_seconds,
        batch_size=settings.auto_submit_batch_size,
    )
    app.include_router(student_tasks_router(app.state.student_tasks, settings))
    app.include_router(grading_router(app.state.grading, settings))
    app.include_router(analytics_router(app.state.analytics, settings))
    app.include_router(student_analysis_router(app.state.student_analysis, settings))
    app.include_router(cohort_analysis_router(app.state.cohort_analysis, settings))
    app.include_router(teacher_leaderboards_router(app.state.leaderboards, settings))
    app.include_router(student_leaderboards_router(app.state.leaderboards, settings))
    app.include_router(dashboard_router(app.state.dashboard, settings))
    app.include_router(subjects_router())
    app.include_router(knowledge_router(app.state.knowledge, settings))
    app.include_router(auth_router(auth, settings))
    app.include_router(pi_auth_router(auth, settings))
    app.include_router(classes_router(ClassService(auth), settings))
    app.include_router(admin_router(auth, settings))
    app.include_router(question_imports_router(question_imports, settings))
    app.include_router(import_jobs_router(app.state.question_import_jobs, settings))
    app.include_router(recognitions_router(app.state.recognitions, settings))
    app.include_router(questions_router(questions, settings))
    app.include_router(media_router(media, settings))
    app.include_router(ai_import_router(app.state.ai_import))
    app.include_router(ai_import_admin_router(app.state.ai_import_admin, settings))

    async def mcp_gateway(scope, receive, send):
        if scope["type"] != "http":
            await app.state.ai_import_mcp_app(scope, receive, send)
            return
        request = StarletteRequest(scope, receive)
        token = current_request.set(request)
        try:
            def authenticate():
                with app.state.auth.db.transaction() as conn:
                    app.state.ai_import.authenticate(request, conn)

            await run_in_threadpool(authenticate)
            await app.state.ai_import_mcp_app(scope, receive, send)
        except ApiError as error:
            await error_response(request, error, settings)(scope, receive, send)
        finally:
            current_request.reset(token)

    app.mount("/api/v1/ai-import", mcp_gateway)
    app.include_router(papers_router(papers, settings))
    app.include_router(tasks_router(tasks, settings))
    app.add_middleware(RequestBoundary, settings=settings, auth=auth, ai_limiter=ai_limiter)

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
