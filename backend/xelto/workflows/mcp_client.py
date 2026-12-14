"""Talk to a user's MCP server from a workflow run (fork G2.3).

Only the streamable HTTP transport: a stdio server would mean starting
processes on the server for a user. Every connection goes through the outbound
gate of :mod:`xelto.workflows.outbound`: the URL must be on the operator's host
list, public hosts are pinned to checked addresses, redirects are refused. The
MCP SDK's HTTP client is built by our factory, so the SDK never opens a
connection of its own.

Header values may name the owner's secrets (``{{secret.NAME}}``); they are
filled in here, in memory, and never written to a run or a log.
"""
from __future__ import annotations

import asyncio
import json
import re
from contextlib import AsyncExitStack
from dataclasses import dataclass, field

import httpx

from xelto.workflows import outbound
from xelto.workflows.outbound import OutboundRefused

CALL_TIMEOUT = 30.0
MAX_RESULT = 64 * 1024
TOOL_NAME = re.compile(r"^[A-Za-z0-9_.\-/]{1,128}$")


class McpError(Exception):
    """``code``: unreachable, timeout, tool_error, arguments, server_missing, tool_missing."""

    def __init__(self, code: str):
        super().__init__(f"workflowRun.mcp_{code}")
        self.code = code


@dataclass(frozen=True)
class McpServer:
    id: str
    name: str
    url: str
    headers: list = field(default_factory=list)

    def public(self) -> dict:
        return {"id": self.id, "name": self.name, "url": self.url, "headers": self.headers}


def valid_server(name: object, url: object, headers: object) -> bool:
    return (isinstance(name, str) and 0 < len(name.strip()) <= 80
            and isinstance(url, str) and 0 < len(url) <= 4096
            and outbound.valid_headers(headers))


def _text(result) -> str:
    parts = [c.text for c in getattr(result, "content", None) or []
             if getattr(c, "type", None) == "text" and isinstance(getattr(c, "text", None), str)]
    if not parts and getattr(result, "structuredContent", None) is not None:
        parts = [json.dumps(result.structuredContent, ensure_ascii=False)]
    return "\n".join(parts)[:MAX_RESULT]


class McpConnection:
    def __init__(self, server: McpServer, secrets: dict[str, str]):
        self._server = server
        self._secrets = secrets
        self._stack = AsyncExitStack()
        self._session = None

    async def __aenter__(self) -> McpConnection:
        from mcp.client.session import ClientSession
        from mcp.client.streamable_http import streamablehttp_client

        private = outbound.Outbound().policy.check(self._server.url)
        headers = {h["name"]: outbound.render(h["value"], value="", item_name="",
                                              secrets=self._secrets)
                   for h in self._server.headers}

        def factory(headers=None, timeout=None, auth=None) -> httpx.AsyncClient:
            return httpx.AsyncClient(transport=outbound.make_transport(private),
                                     headers=headers, timeout=timeout or CALL_TIMEOUT,
                                     auth=auth, follow_redirects=False, trust_env=False)

        try:
            read, write, _ = await self._stack.enter_async_context(streamablehttp_client(
                self._server.url, headers=headers, timeout=CALL_TIMEOUT,
                httpx_client_factory=factory))
            self._session = await self._stack.enter_async_context(ClientSession(read, write))
            await asyncio.wait_for(self._session.initialize(), CALL_TIMEOUT)
        except BaseException as exc:
            await self._close_quietly()
            raise _translate(exc) from None
        return self

    async def __aexit__(self, *exc) -> None:
        await self._close_quietly()

    async def _close_quietly(self) -> None:
        try:
            await self._stack.aclose()
        except BaseException:  # noqa: BLE001 - a broken transport must not mask the result
            pass

    async def list_tools(self) -> list[dict]:
        try:
            listed = await asyncio.wait_for(self._session.list_tools(), CALL_TIMEOUT)
        except BaseException as exc:
            raise _translate(exc) from None
        return [{"name": t.name, "description": t.description or "",
                 "input_schema": t.inputSchema or {"type": "object"}} for t in listed.tools]

    async def call_tool(self, name: str, arguments: dict) -> str:
        try:
            result = await asyncio.wait_for(self._session.call_tool(name, arguments),
                                            CALL_TIMEOUT)
        except BaseException as exc:
            raise _translate(exc) from None
        if getattr(result, "isError", False):
            raise McpError("tool_error")
        return _text(result)


def _cancelled_from_outside() -> bool:
    """Is this task itself being cancelled (the run was), rather than the SDK
    cancelling its own scope after a transport failure?"""
    task = asyncio.current_task()
    return task is not None and task.cancelling() > 0


def _translate(exc: BaseException) -> Exception:
    if isinstance(exc, asyncio.CancelledError):
        if _cancelled_from_outside():
            raise exc
        return McpError("unreachable")
    if isinstance(exc, (OutboundRefused, McpError)):
        return exc
    if isinstance(exc, BaseExceptionGroup):
        for inner in exc.exceptions:
            if isinstance(inner, (OutboundRefused, McpError)):
                return inner
    if isinstance(exc, (asyncio.TimeoutError, httpx.TimeoutException)):
        return McpError("timeout")
    return McpError("unreachable")


def connect(server: McpServer, secrets: dict[str, str]) -> McpConnection:
    """The seam tests replace."""
    return McpConnection(server, secrets)


def tool_arguments(template: str, *, value: str, item_name: str,
                   secrets: dict[str, str]) -> dict:
    """Fill an MCP step's argument template; it must become a JSON object."""
    filled = outbound.render(template or "{}", value=value, item_name=item_name, secrets=secrets)
    try:
        data = json.loads(filled)
    except ValueError:
        raise McpError("arguments") from None
    if not isinstance(data, dict):
        raise McpError("arguments")
    return data


def valid_mcp_config(config: object) -> bool:
    """An MCP tool step's saved settings: a server id, a tool name, a template."""
    from xelto.workflows.mcp_store import SERVER_ID

    return (isinstance(config, dict)
            and isinstance(config.get("server"), str) and bool(SERVER_ID.match(config["server"]))
            and isinstance(config.get("tool"), str) and bool(TOOL_NAME.match(config["tool"]))
            and isinstance(config.get("arguments", ""), str))


async def call_mcp_step(config: dict, servers: dict[str, McpServer], *, value: str,
                        item_name: str, secrets: dict[str, str]) -> str:
    server = servers.get(config.get("server", ""))
    if server is None:
        raise McpError("server_missing")
    arguments = tool_arguments(config.get("arguments", ""), value=value, item_name=item_name,
                               secrets=secrets)
    async with connect(server, secrets) as conn:
        return await conn.call_tool(config["tool"], arguments)
