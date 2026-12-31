"""Admin web endpoints and the MCP transport reuse the AI import service."""

from __future__ import annotations

import asyncio
import re
import socket
import threading
import time

import httpx2
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.modules.ai_import.admin import stem_summary
from app.modules.ai_import.guide import CONFIRM_RULE, GUIDE, GUIDE_URI

from .question_support import image_bytes, question_payload
from .support import ORIGIN
from .test_ai_import import BOOK, auth_header, issue_key, submit_body
from .test_foundation_api import API, assert_error, bootstrap, headers, login

ISO_TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$")


def assert_iso_timestamp(value):
    assert isinstance(value, str) and ISO_TIMESTAMP.match(value), value


def test_stem_summary_strips_tags_and_marks_images():
    assert (
        stem_summary(
            [
                {"type": "text", "text": "<p>观察下图中的实验装置，哪一项操作更合理？</p>"},
                {"type": "image", "media_id": "media"},
            ]
        )
        == "观察下图中的实验装置，哪一项操作更合理？\n[图]"
    )


def test_admin_lists_batches_and_manages_keys_once(client, database, records):
    login(client)
    created = client.post(
        API + "/admin/ai-import/keys",
        headers=headers(bootstrap(client)["csrfToken"]),
        json={"name": "网页密钥"},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["key"]
    assert "key" not in client.get(API + "/admin/ai-import/keys").json()["items"][0]
    listed = client.get(API + "/admin/ai-import/keys").json()["items"]
    assert listed[0]["name"] == "网页密钥"
    assert listed[0]["ownerName"]
    assert listed[0]["revoked"] is False
    assert_iso_timestamp(body["createdAt"])
    assert_iso_timestamp(listed[0]["createdAt"])
    assert listed[0]["lastUsedAt"] is None
    assert listed[0]["revokedAt"] is None
    raw = body["key"]
    client.cookies.clear()
    submitted = client.post(
        API + "/ai-import/questions",
        headers=auth_header(raw),
        json=submit_body("web-q1", stem="网页批次里的草稿题"),
    )
    assert submitted.status_code == 201, submitted.text
    login(client)
    batches = client.get(API + "/admin/ai-import/batches").json()
    assert batches["total"] == 1
    batch = batches["items"][0]
    assert batch["clientBatchId"] == "batch-01"
    assert batch["draftCount"] == 1
    assert batch["status"] == "draft"
    assert_iso_timestamp(batch["createdAt"])
    assert batch["sealedAt"] is None
    assert batch["confirmedAt"] is None
    used = client.get(API + "/admin/ai-import/keys").json()["items"][0]
    assert_iso_timestamp(used["lastUsedAt"])
    detail = client.get(API + "/admin/ai-import/batches/" + batch["id"]).json()
    assert detail["items"][0]["importKey"] == "web-q1"
    assert detail["items"][0]["questionId"]
    client.cookies.clear()
    duplicate = client.post(
        API + "/ai-import/questions",
        headers=auth_header(raw),
        json=submit_body("web-q-dup", stem="网页批次里的草稿题"),
    )
    assert duplicate.status_code == 200, duplicate.text
    assert duplicate.json()["result"] == "duplicate"
    login(client)
    detail = client.get(API + "/admin/ai-import/batches/" + batch["id"]).json()
    created = next(item for item in detail["items"] if item["importKey"] == "web-q1")
    skipped = next(item for item in detail["items"] if item["importKey"] == "web-q-dup")
    assert skipped["status"] == "skipped_duplicate"
    assert skipped["duplicateInfo"]["questionId"] == created["questionId"]
    assert skipped["stemPreview"]
    client.cookies.clear()
    html_stem = "<p>观察蚕豆种子的外形，首先应该记录什么？</p>"
    html_body = submit_body("web-q-html", stem=html_stem)
    submitted_html = client.post(
        API + "/ai-import/questions",
        headers=auth_header(raw),
        json=html_body,
    )
    assert submitted_html.status_code == 201, submitted_html.text
    duplicate_html = client.post(
        API + "/ai-import/questions",
        headers=auth_header(raw),
        json=submit_body("web-q-html-dup", stem=html_stem),
    )
    assert duplicate_html.status_code == 200, duplicate_html.text
    login(client)
    detail = client.get(API + "/admin/ai-import/batches/" + batch["id"]).json()
    html_item = next(item for item in detail["items"] if item["importKey"] == "web-q-html")
    html_dup = next(item for item in detail["items"] if item["importKey"] == "web-q-html-dup")
    assert html_item["stemPreview"] == "观察蚕豆种子的外形，首先应该记录什么？"
    assert "<" not in html_item["stemPreview"]
    assert html_dup["status"] == "skipped_duplicate"
    assert html_dup["stemPreview"] == "观察蚕豆种子的外形，首先应该记录什么？"
    assert html_dup["duplicateInfo"]["stemPreview"] == "观察蚕豆种子的外形，首先应该记录什么？"
    revoked = client.post(
        API + "/admin/ai-import/keys/" + body["id"] + "/revoke",
        headers=headers(bootstrap(client)["csrfToken"]),
    )
    assert revoked.status_code == 200, revoked.text
    revoked_key = client.get(API + "/admin/ai-import/keys").json()["items"][0]
    assert revoked_key["revoked"] is True
    assert_iso_timestamp(revoked_key["revokedAt"])
    client.cookies.clear()
    assert client.get(API + "/ai-import/me", headers=auth_header(raw)).status_code == 401
    login(client)
    denied = client.post(
        API + "/admin/ai-import/keys",
        headers={"Origin": ORIGIN},
        json={"name": "缺少校验"},
    )
    assert_error(denied, 403, "CSRF_INVALID")


def test_legacy_import_and_recognition_routes_are_gone(client):
    login(client)
    csrf = headers(bootstrap(client)["csrfToken"])
    assert_error(
        client.post(API + "/teacher/questions/import", headers=csrf),
        410,
        "QUESTION_IMPORT_DISABLED",
    )
    assert_error(
        client.get(API + "/teacher/question-import-jobs"),
        410,
        "QUESTION_IMPORT_DISABLED",
    )
    assert_error(
        client.get(API + "/teacher/question-recognitions"),
        410,
        "RECOGNITION_DISABLED",
    )


def _free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


@pytest.fixture
def live_server(app):
    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="on")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while time.time() < deadline:
        try:
            response = httpx2.get(f"http://127.0.0.1:{port}/health/live", timeout=0.5)
            if response.status_code == 200:
                break
        except httpx2.HTTPError:
            time.sleep(0.05)
    else:
        server.should_exit = True
        raise RuntimeError("mcp test server did not start")
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)


async def _mcp_session(base, raw):
    client = httpx2.AsyncClient(
        headers={"Authorization": "Bearer " + raw, "Host": "127.0.0.1"},
        timeout=30,
    )
    return client


def test_mcp_lists_tools_and_rejects_missing_key(live_server):
    denied = httpx2.post(
        live_server + API + "/ai-import/mcp",
        headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream"},
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        timeout=10,
    )
    assert denied.status_code == 401
    assert denied.json()["error"]["code"] == "KEY_REQUIRED"


def test_mcp_initialize_returns_guide_and_confirm_rule(live_server, database, records):
    _key_id, raw = issue_key(database, records, "说明密钥")

    async def run():
        async with (
            httpx2.AsyncClient(headers={"Authorization": "Bearer " + raw}, timeout=30) as http,
            streamable_http_client(
                live_server + API + "/ai-import/mcp", http_client=http
            ) as streams,
        ):
            read, write = streams[0], streams[1]
            async with ClientSession(read, write) as session:
                initialized = await session.initialize()
                assert initialized.instructions
                assert CONFIRM_RULE in initialized.instructions
                assert GUIDE_URI in initialized.instructions
                resources = await session.list_resources()
                uris = {str(item.uri) for item in resources.resources}
                assert GUIDE_URI in uris
                body = await session.read_resource(GUIDE_URI)
                text = body.contents[0].text
                assert text == GUIDE
                assert "whoami" in text and "confirm_batch" in text
                tools = {tool.name: tool for tool in (await session.list_tools()).tools}
                assert CONFIRM_RULE in (tools["confirm_batch"].description or "")
                assert "展示给用户" in (tools["seal_batch"].description or "")
                prompts = await session.list_prompts()
                assert "import_questions" in {item.name for item in prompts.prompts}
                prompt = await session.get_prompt("import_questions")
                assert prompt.messages[0].content.text == GUIDE

    asyncio.run(run())


def test_mcp_submit_seal_and_confirm(live_server, database, records, app):
    _key_id, raw = issue_key(database, records, "MCP密钥")

    async def run():
        async with httpx2.AsyncClient(
            headers={"Authorization": "Bearer " + raw}, timeout=30
        ) as http:
            async with streamable_http_client(
                live_server + API + "/ai-import/mcp", http_client=http
            ) as streams:
                read, write = streams[0], streams[1]
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tools = await session.list_tools()
                    names = {tool.name for tool in tools.tools}
                    assert names == {
                        "whoami",
                        "list_books",
                        "list_knowledge_points",
                        "check_duplicate",
                        "upload_image",
                        "get_image",
                        "submit_question",
                        "list_batches",
                        "get_batch",
                        "get_question",
                        "update_question",
                        "withdraw_question",
                        "seal_batch",
                        "confirm_batch",
                        "withdraw_batch",
                    }
                    assert "confire_batch" not in names
                    who = await session.call_tool("whoami", {})
                    assert who.is_error is False
                    payload = question_payload()
                    submitted = await session.call_tool(
                        "submit_question",
                        {
                            "clientBatchId": "mcp-batch",
                            "bookId": str(BOOK),
                            "importKey": "mcp-q1",
                            "defaultScore": payload["defaultScore"],
                            "content": payload["content"],
                        },
                    )
                    assert submitted.is_error is False, submitted
                    sealed = await session.call_tool(
                        "seal_batch",
                        {"clientBatchId": "mcp-batch", "expectedImportKeys": ["mcp-q1"]},
                    )
                    assert sealed.is_error is False, sealed
                    token = sealed.structured_content or {}
                    if not token and sealed.content:
                        import json

                        token = json.loads(sealed.content[0].text)
                    confirmed = await session.call_tool(
                        "confirm_batch",
                        {"clientBatchId": "mcp-batch", "reviewToken": token["reviewToken"]},
                    )
                    assert confirmed.is_error is False, confirmed

    asyncio.run(run())
    with database.connect() as connection:
        status = connection.execute(
            "SELECT status FROM public.ai_import_batches WHERE client_batch_id='mcp-batch'"
        ).fetchone()["status"]
    assert status == "confirmed"


def test_mcp_update_marks_needs_reseal_and_blocks_confirm(live_server, database, records):
    _key_id, raw = issue_key(database, records, "MCP重封密钥")

    async def run():
        async with httpx2.AsyncClient(
            headers={"Authorization": "Bearer " + raw}, timeout=30
        ) as http:
            async with streamable_http_client(
                live_server + API + "/ai-import/mcp", http_client=http
            ) as streams:
                read, write = streams[0], streams[1]
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    payload = question_payload()
                    payload["content"]["stem"] = [{"type": "text", "text": "MCP待重新封批题"}]
                    submitted = await session.call_tool(
                        "submit_question",
                        {
                            "clientBatchId": "mcp-reseal",
                            "bookId": str(BOOK),
                            "importKey": "mcp-q1",
                            "defaultScore": payload["defaultScore"],
                            "content": payload["content"],
                        },
                    )
                    assert submitted.is_error is False, submitted
                    sealed = await session.call_tool(
                        "seal_batch",
                        {"clientBatchId": "mcp-reseal", "expectedImportKeys": ["mcp-q1"]},
                    )
                    assert sealed.is_error is False, sealed
                    token = sealed.structured_content or {}
                    if not token and sealed.content:
                        import json

                        token = json.loads(sealed.content[0].text)
                    current = await session.call_tool(
                        "get_question",
                        {"clientBatchId": "mcp-reseal", "importKey": "mcp-q1"},
                    )
                    question = current.structured_content or {}
                    if not question and current.content:
                        import json

                        question = json.loads(current.content[0].text)
                    edited = dict(question["content"])
                    edited["stem"] = [{"type": "text", "text": "MCP待重新封批题已改"}]
                    updated = await session.call_tool(
                        "update_question",
                        {
                            "clientBatchId": "mcp-reseal",
                            "importKey": "mcp-q1",
                            "expectedUpdatedAt": question["updatedAt"],
                            "defaultScore": question["defaultScore"],
                            "content": edited,
                        },
                    )
                    assert updated.is_error is False, updated
                    listed = await session.call_tool("get_batch", {"clientBatchId": "mcp-reseal"})
                    batch = listed.structured_content or {}
                    if not batch and listed.content:
                        import json

                        batch = json.loads(listed.content[0].text)
                    assert batch["status"] == "needs_reseal"
                    refused = await session.call_tool(
                        "confirm_batch",
                        {
                            "clientBatchId": "mcp-reseal",
                            "reviewToken": token["reviewToken"],
                        },
                    )
                    assert refused.is_error is True
                    resealed = await session.call_tool(
                        "seal_batch",
                        {"clientBatchId": "mcp-reseal", "expectedImportKeys": ["mcp-q1"]},
                    )
                    assert resealed.is_error is False, resealed
                    fresh = resealed.structured_content or {}
                    if not fresh and resealed.content:
                        import json

                        fresh = json.loads(resealed.content[0].text)
                    assert fresh["status"] == "sealed"
                    old = await session.call_tool(
                        "confirm_batch",
                        {
                            "clientBatchId": "mcp-reseal",
                            "reviewToken": token["reviewToken"],
                        },
                    )
                    assert old.is_error is True
                    confirmed = await session.call_tool(
                        "confirm_batch",
                        {
                            "clientBatchId": "mcp-reseal",
                            "reviewToken": fresh["reviewToken"],
                        },
                    )
                    assert confirmed.is_error is False, confirmed

    asyncio.run(run())
