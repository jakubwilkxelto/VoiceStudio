"""MCP servers and the MCP tool step of server workflows (fork G2.3)."""
from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from xelto.workflows import mcp_client, outbound
from xelto.workflows.mcp_client import McpConnection, McpError, McpServer, tool_arguments
from xelto.workflows.outbound import OutboundRefused

from .conftest import CSRF, new_client, sign_in
from .test_workflow_runs import (  # noqa: F401 - fixtures
    _edge,
    _step,
    alice,
    app,
    calls,
    save,
    wait,
)

SECRET_VALUE = "mcp-token-123"


# ── the real client against an in-process FastMCP server

def _fastmcp_app(seen_headers: list):
    from mcp.server.fastmcp import FastMCP
    from mcp.server.transport_security import TransportSecuritySettings

    server = FastMCP("test", stateless_http=True, json_response=True,
                     transport_security=TransportSecuritySettings(
                         enable_dns_rebinding_protection=False))

    @server.tool()
    def shout(text: str) -> str:
        """Upper-case the text."""
        return text.upper() + "!"

    @server.tool()
    def broken() -> str:
        """Always fails."""
        raise ValueError("nope")

    inner = server.streamable_http_app()

    async def recording(scope, receive, send):
        if scope["type"] == "http":
            seen_headers.append({k.decode(): v.decode() for k, v in scope["headers"]})
        await inner(scope, receive, send)

    return server, recording


def test_real_client_lists_and_calls_tools_through_the_gate(monkeypatch):
    seen: list[dict] = []
    server, asgi = _fastmcp_app(seen)
    monkeypatch.setenv(outbound.PUBLIC_ENV, "mcp.test")
    transports = []

    def make_transport(private):
        transports.append(private)
        return httpx.ASGITransport(app=asgi)

    monkeypatch.setattr(outbound, "make_transport", make_transport)
    config = McpServer("srv", "Test", "https://mcp.test/mcp",
                       [{"name": "Authorization", "value": "Bearer {{secret.TOKEN}}"}])

    async def scenario():
        async with server.session_manager.run():
            async with McpConnection(config, {"TOKEN": SECRET_VALUE}) as conn:
                tools = await conn.list_tools()
                shouted = await conn.call_tool("shout", {"text": "hi"})
                with pytest.raises(McpError) as failed:
                    await conn.call_tool("broken", {})
        return tools, shouted, failed.value.code

    tools, shouted, code = asyncio.run(scenario())
    assert {t["name"] for t in tools} == {"shout", "broken"}
    shout = next(t for t in tools if t["name"] == "shout")
    assert shout["description"] == "Upper-case the text."
    assert shout["input_schema"]["properties"]["text"]["type"] == "string"
    assert shouted == "HI!"
    assert code == "tool_error"
    assert transports and transports[0] is False  # a public host: the pinned transport
    assert all(h.get("authorization") == f"Bearer {SECRET_VALUE}" for h in seen)


def test_connection_refuses_unlisted_hosts_before_connecting(monkeypatch):
    monkeypatch.setenv(outbound.PUBLIC_ENV, "mcp.test")
    monkeypatch.setattr(outbound, "make_transport",
                        lambda private: pytest.fail("must not connect"))

    async def scenario():
        async with McpConnection(McpServer("s", "S", "https://elsewhere.test/mcp"), {}):
            pass

    with pytest.raises(OutboundRefused) as caught:
        asyncio.run(scenario())
    assert caught.value.code == "host_not_allowed"


def test_a_redirecting_server_is_not_followed(monkeypatch):
    monkeypatch.setenv(outbound.PUBLIC_ENV, "mcp.test")
    seen = []

    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(307, headers={"location": "http://127.0.0.1/mcp"})

    monkeypatch.setattr(outbound, "make_transport", lambda private: httpx.MockTransport(handler))

    async def scenario():
        async with McpConnection(McpServer("s", "S", "https://mcp.test/mcp"), {}):
            pass

    with pytest.raises(McpError) as caught:
        asyncio.run(scenario())
    assert caught.value.code in ("unreachable", "timeout")
    assert all(url.startswith("https://mcp.test/") for url in seen)


def test_tool_arguments():
    fill = dict(value='say "hi"', item_name="1", secrets={"K": "v"})
    assert tool_arguments('{"text": {{input_json}}, "k": "{{secret.K}}"}', **fill) == \
        {"text": 'say "hi"', "k": "v"}
    for bad in ("[1]", "{not json", '"x"'):
        with pytest.raises(McpError) as caught:
            tool_arguments(bad, **fill)
        assert caught.value.code == "arguments"


# ── a fake connector for the API and runs

class FakeConnection:
    def __init__(self, log, tools=None, result="tool answer", error=None):
        self.log, self.tools, self.result, self.error = log, tools, result, error

    async def __aenter__(self):
        if self.error:
            raise self.error
        return self

    async def __aexit__(self, *exc):
        return None

    async def list_tools(self):
        return self.tools or [{"name": "lookup", "description": "Find a fact.",
                               "input_schema": {"type": "object", "properties": {
                                   "q": {"type": "string"}}}}]

    async def call_tool(self, name, arguments):
        self.log.append((name, arguments))
        return self.result


@pytest.fixture
def fake_mcp(monkeypatch):
    state = {"log": [], "servers": [], "error": None, "result": "tool answer"}

    def connect(server, secrets):
        state["servers"].append((server, dict(secrets)))
        return FakeConnection(state["log"], result=state["result"], error=state["error"])

    monkeypatch.setattr(mcp_client, "connect", connect)
    monkeypatch.setenv(outbound.PUBLIC_ENV, "mcp.test,api.test")
    return state


SERVER = {"name": "Knowledge", "url": "https://mcp.test/mcp",
          "headers": [{"name": "Authorization", "value": "Bearer {{secret.TOKEN}}"}]}


def test_mcp_servers_api(app, idp, alice, fake_mcp):
    assert alice.put("/api/xelto/mcp-servers/kb", json=SERVER).status_code == 403  # CSRF
    assert alice.put("/api/xelto/mcp-servers/kb", json=SERVER, headers=CSRF).status_code == 204
    listed = alice.get("/api/xelto/mcp-servers").json()["servers"]
    assert listed == [{"id": "kb", **SERVER}]
    tools = alice.get("/api/xelto/mcp-servers/kb/tools").json()["tools"]
    assert tools[0]["name"] == "lookup"
    fake_mcp["error"] = McpError("unreachable")
    failed = alice.get("/api/xelto/mcp-servers/kb/tools")
    assert failed.status_code == 502 and failed.json()["detail"] == "workflowRun.mcp_unreachable"
    with new_client(app) as bob:
        sign_in(bob, idp, idp.bob)
        assert bob.get("/api/xelto/mcp-servers").json() == {"servers": []}
        assert bob.get("/api/xelto/mcp-servers/kb/tools").status_code == 404
    assert alice.delete("/api/xelto/mcp-servers/kb", headers=CSRF).status_code == 204
    assert alice.get("/api/xelto/mcp-servers").json() == {"servers": []}


@pytest.mark.parametrize("server_id, body, status", [
    ("kb", {**SERVER, "url": "https://evil.test/mcp"}, 422),
    ("kb", {**SERVER, "url": "file:///etc/passwd"}, 422),
    ("kb", {**SERVER, "name": ""}, 422),
    ("kb", {**SERVER, "headers": [{"name": "Host", "value": "x"}]}, 422),
    ("KB", SERVER, 404),
])
def test_mcp_server_validation(alice, fake_mcp, server_id, body, status):
    assert alice.put(f"/api/xelto/mcp-servers/{server_id}", json=body,
                     headers=CSRF).status_code == status


def mcp_workflow(config=None):
    config = config if config is not None else {
        "server": "kb", "tool": "lookup", "arguments": '{"q": {{input_json}}}'}
    return {"id": "w4", "name": "MCP", "updatedAt": 0,
            "steps": [_step("a", "start", text="capital of Poland"),
                      _step("m", "mcp", mcp=config), _step("s", "speak", voiceId="v1"),
                      _step("z", "end")],
            "connections": [_edge("a", "m"), _edge("m", "s"), _edge("s", "z")]}


def test_mcp_step_calls_the_owners_server(alice, calls, fake_mcp):
    alice.put("/api/xelto/secrets/TOKEN", json={"value": SECRET_VALUE}, headers=CSRF)
    alice.put("/api/xelto/mcp-servers/kb", json=SERVER, headers=CSRF)
    fake_mcp["result"] = "Warsaw"
    save(alice, mcp_workflow())
    res = alice.post("/api/xelto/workflows/w4/run", json={}, headers=CSRF)
    assert res.status_code == 202, res.text
    run = wait(alice, f"/api/xelto/runs/{res.json()['run_id']}")
    assert run["status"] == "done", run
    assert fake_mcp["log"] == [("lookup", {"q": "capital of Poland"})]
    server, secrets = fake_mcp["servers"][0]
    assert server.id == "kb" and secrets == {"TOKEN": SECRET_VALUE}
    assert [c[2] for c in calls if c[0] == "generate"] == ["Warsaw"]
    assert SECRET_VALUE not in json.dumps(run)


def test_mcp_step_with_a_missing_server_fails_the_clip(alice, fake_mcp):
    save(alice, mcp_workflow())
    res = alice.post("/api/xelto/workflows/w4/run", json={}, headers=CSRF)
    run = wait(alice, f"/api/xelto/runs/{res.json()['run_id']}")
    assert run["items"][0]["error"] == "workflowRun.mcp_server_missing"


@pytest.mark.parametrize("config", [{}, {"server": "kb"}, {"server": "kb", "tool": "a b"},
                                    {"server": "KB!", "tool": "x"}])
def test_misconfigured_mcp_step_is_refused_up_front(alice, config):
    save(alice, mcp_workflow(config))
    res = alice.post("/api/xelto/workflows/w4/run", json={}, headers=CSRF)
    assert res.status_code == 422 and res.json()["code"] == "mcp"
