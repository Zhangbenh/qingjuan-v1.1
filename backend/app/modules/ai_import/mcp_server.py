"""MCP tools for AI import. Every tool calls the same service methods as the Bearer API."""

import base64
from contextvars import ContextVar
from io import BytesIO
from decimal import Decimal
from uuid import UUID

from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from PIL import Image
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request

from ...errors import ApiError
from .guide import CONFIRM_RULE, GUIDE, GUIDE_URI, INSTRUCTIONS
from .remote_image import fetch_https_image
from .schemas import (
    BatchListFilters,
    ConfirmRequest,
    DuplicateCheckRequest,
    QuestionSubmitRequest,
    QuestionUpdateRequest,
    SealRequest,
    WithdrawRequest,
)

current_request: ContextVar[Request] = ContextVar("ai_import_mcp_request")

MCP_BODY_LIMIT = 8 * 1024 * 1024


def _request():
    return current_request.get()


def _fail(error):
    if isinstance(error, ApiError):
        raise RuntimeError(error.body("mcp")["error"]["message"]) from None
    if isinstance(error, ValidationError):
        raise RuntimeError("请求字段不合法") from None
    raise error


def build_mcp(service):
    server = MCPServer("青卷 AI 导题", instructions=INSTRUCTIONS)

    @server.resource(
        GUIDE_URI,
        name="ai-import-guide",
        title="青卷 AI 导题说明",
        description="导题流程、题型格式、限额和确认规则。",
        mime_type="text/markdown",
    )
    async def ai_import_guide() -> str:
        return GUIDE

    @server.prompt(
        name="import_questions",
        title="导入题目",
        description="返回与导题说明资源相同的流程和规则。",
    )
    async def import_questions() -> str:
        return GUIDE

    @server.tool(name="whoami", description="查看当前导题密钥的名称、绑定管理员和权限。")
    async def whoami() -> dict:
        try:
            return await run_in_threadpool(service.me, _request())
        except Exception as error:
            _fail(error)

    @server.tool(name="list_books", description="列出可用于导题的教材册书。")
    async def list_books() -> dict:
        try:
            return await run_in_threadpool(service.books, _request())
        except Exception as error:
            _fail(error)

    @server.tool(
        name="list_knowledge_points",
        description="列出指定册书下可选用的知识点。bookId 必须是册书编号。",
    )
    async def list_knowledge_points(bookId: str) -> dict:
        try:
            return await run_in_threadpool(service.knowledge_points, _request(), UUID(bookId))
        except Exception as error:
            _fail(error)

    @server.tool(
        name="check_duplicate",
        description="检查一道题是否与题库中已有题目完全重复或相似。content 使用与提交题目相同的题目结构。",
    )
    async def check_duplicate(content: dict, defaultScore: float | int | None = None) -> dict:
        try:
            model = DuplicateCheckRequest.model_validate(
                {"content": content, "defaultScore": _score(defaultScore)}
            )
            return await run_in_threadpool(service.duplicate_check, _request(), model)
        except Exception as error:
            _fail(error)

    @server.tool(
        name="upload_image",
        description=(
            "上传一张题目图片。可提供 base64 数据，或提供 https 图片地址。"
            "filename 为文件名，mimeType 为 image/png、image/jpeg 或 image/webp。"
            "图片不超过 5 MiB。返回 mediaId，供题干或选项引用。"
        ),
    )
    async def upload_image(
        filename: str,
        mimeType: str | None = None,
        dataBase64: str | None = None,
        httpsUrl: str | None = None,
    ) -> dict:
        limiter = service.limiter
        key = getattr(_request().state, "ai_import_limit_key", None)
        admitted = False
        try:
            if bool(dataBase64) == bool(httpsUrl):
                raise ApiError("VALIDATION_ERROR")
            if key:
                limiter.admit_media(key)
                admitted = True
            if dataBase64:
                try:
                    data = base64.b64decode(dataBase64, validate=True)
                except (ValueError, TypeError):
                    raise ApiError("VALIDATION_ERROR") from None
            else:
                fetched_name, data = await run_in_threadpool(fetch_https_image, httpsUrl)
                filename = filename or fetched_name
            if mimeType and mimeType not in {"image/png", "image/jpeg", "image/webp"}:
                raise ApiError("UNSUPPORTED_MEDIA_TYPE")
            return await run_in_threadpool(service.upload, _request(), filename, data)
        except Exception as error:
            _fail(error)
        finally:
            if admitted:
                limiter.release_media(key)

    @server.tool(
        name="get_image",
        description="读取已上传图片的元数据和一张小预览。mediaId 为上传接口返回的图片编号。",
    )
    async def get_image(mediaId: str) -> dict:
        try:
            media = await run_in_threadpool(service.read_media, _request(), UUID(mediaId))
            preview = await run_in_threadpool(_preview, media.data)
            return {
                "mediaId": mediaId,
                "mimeType": media.mime_type,
                "filename": media.filename,
                "sizeBytes": len(media.data),
                "previewMimeType": "image/png",
                "previewBase64": preview,
            }
        except Exception as error:
            _fail(error)

    @server.tool(
        name="submit_question",
        description=(
            "向指定批次提交一道草稿题。同一密钥、批次和 importKey 重复提交相同内容会返回原结果。"
            "与题库完全重复时结果为 duplicate，不会写入草稿。"
        ),
    )
    async def submit_question(
        clientBatchId: str,
        bookId: str,
        importKey: str,
        defaultScore: float | int,
        content: dict,
        batchSourceNote: str | None = None,
        sourceNote: str | None = None,
    ) -> dict:
        try:
            model = QuestionSubmitRequest.model_validate(
                {
                    "clientBatchId": clientBatchId,
                    "bookId": bookId,
                    "importKey": importKey,
                    "defaultScore": _score(defaultScore),
                    "content": content,
                    "batchSourceNote": batchSourceNote,
                    "sourceNote": sourceNote,
                }
            )
            body, status = await run_in_threadpool(service.submit, _request(), model)
            return {**body, "httpStatus": status}
        except Exception as error:
            _fail(error)

    @server.tool(name="list_batches", description="列出当前密钥创建的导题批次。")
    async def list_batches(page: int = 1, pageSize: int = 20) -> dict:
        try:
            filters = BatchListFilters.model_validate({"page": page, "pageSize": pageSize})
            return await run_in_threadpool(service.list_batches, _request(), filters)
        except Exception as error:
            _fail(error)

    @server.tool(name="get_batch", description="查看一个导题批次及其题目清单。")
    async def get_batch(clientBatchId: str) -> dict:
        try:
            return await run_in_threadpool(service.get_batch, _request(), clientBatchId)
        except Exception as error:
            _fail(error)

    @server.tool(name="get_question", description="查看批次中一道题的当前内容和状态。")
    async def get_question(clientBatchId: str, importKey: str) -> dict:
        try:
            return await run_in_threadpool(
                service.get_question, _request(), clientBatchId, importKey
            )
        except Exception as error:
            _fail(error)

    @server.tool(
        name="update_question",
        description=(
            "修改批次中仍为草稿的题目。expectedUpdatedAt 必须与当前题目更新时间一致。"
            "封批后修改会使批次变为待重新封批，原清单失效，须重新 seal_batch 并把新清单展示给用户。"
        ),
    )
    async def update_question(
        clientBatchId: str,
        importKey: str,
        expectedUpdatedAt: str,
        defaultScore: float | int,
        content: dict,
        sourceNote: str | None = None,
    ) -> dict:
        try:
            model = QuestionUpdateRequest.model_validate(
                {
                    "expectedUpdatedAt": expectedUpdatedAt,
                    "defaultScore": _score(defaultScore),
                    "content": content,
                    "sourceNote": sourceNote,
                }
            )
            return await run_in_threadpool(
                service.update_question, _request(), clientBatchId, importKey, model
            )
        except Exception as error:
            _fail(error)

    @server.tool(
        name="withdraw_question",
        description=(
            "撤回批次中一道尚未确认的草稿题。"
            "封批后撤回会使批次变为待重新封批，原清单失效，须重新 seal_batch 并把新清单展示给用户。"
        ),
    )
    async def withdraw_question(clientBatchId: str, importKey: str) -> dict:
        try:
            return await run_in_threadpool(
                service.withdraw_question, _request(), clientBatchId, importKey
            )
        except Exception as error:
            _fail(error)

    @server.tool(
        name="seal_batch",
        description=(
            "封存批次并生成校对清单。expectedImportKeys 必须覆盖本批已经处理过的全部题目编号，包括跳过的重复题。"
            "待重新封批的批次也用本工具重新封批；成功后回到已封批并生成新清单。"
            "下一步是把这份清单展示给用户核对，不要直接确认入库。"
        ),
    )
    async def seal_batch(
        clientBatchId: str, expectedImportKeys: list[str], refreshReviewToken: bool = False
    ) -> dict:
        try:
            model = SealRequest.model_validate(
                {
                    "expectedImportKeys": expectedImportKeys,
                    "refreshReviewToken": refreshReviewToken,
                }
            )
            return await run_in_threadpool(service.seal, _request(), clientBatchId, model)
        except Exception as error:
            _fail(error)

    @server.tool(
        name="confirm_batch",
        description=(
            "使用封批返回的 reviewToken 确认入库。确认后草稿变为可用题目。"
            "待重新封批的批次会拒绝确认，须先重新 seal_batch，把新清单展示给用户并得到明确同意。"
            + CONFIRM_RULE
            + "。"
        ),
    )
    async def confirm_batch(clientBatchId: str, reviewToken: str) -> dict:
        try:
            model = ConfirmRequest.model_validate({"reviewToken": reviewToken})
            return await run_in_threadpool(service.confirm, _request(), clientBatchId, model)
        except Exception as error:
            _fail(error)

    @server.tool(name="withdraw_batch", description="撤回尚未确认的整个批次。")
    async def withdraw_batch(clientBatchId: str) -> dict:
        try:
            WithdrawRequest.model_validate({})
            return await run_in_threadpool(service.withdraw_batch, _request(), clientBatchId)
        except Exception as error:
            _fail(error)

    return server


def _score(value):
    if value is None or isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    return Decimal(str(value))


def _preview(data):
    image = Image.open(BytesIO(data))
    image.thumbnail((320, 320))
    if image.mode not in {"RGB", "RGBA"}:
        image = image.convert("RGB")
    output = BytesIO()
    image.save(output, format="PNG")
    return base64.b64encode(output.getvalue()).decode()


def transport_security():
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[
            "127.0.0.1",
            "127.0.0.1:*",
            "localhost",
            "localhost:*",
            "testserver",
            "zhangbenchley.cn",
            "zhangbenchley.cn:*",
        ],
        allowed_origins=[
            "http://127.0.0.1:5173",
            "http://localhost:5173",
            "https://zhangbenchley.cn",
        ],
    )
