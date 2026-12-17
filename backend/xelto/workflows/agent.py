"""The workflow Agent step: an LLM that may call tools before it answers (fork G2.3).

The model thinks through the "workflow_agent" LLM skill (Settings → LLM
Skills: on/off and which provider), registered by :func:`register_skill`.
Its tools are the MCP tools of the servers the step names and the HTTP
requests the step defines; with neither, the step simply rewrites its input
by the instruction. Every tool call goes through the outbound gate.

Bounded on every axis: ``max_steps`` model turns (at most 10), 180 s overall,
tool results cut to 16 KiB. Tool arguments and the messages in between never
reach the run record or the log; the record keeps the number of turns, and the
step's input and answer for the run's owner alone (:mod:`xelto.workflows.values`).
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass

from xelto.workflows import mcp_client
from xelto.workflows.mcp_client import McpError, McpServer
from xelto.workflows.outbound import OutboundRefused, call_http_step, valid_http_config

SKILL = "workflow_agent"
MAX_STEPS = 10
DEFAULT_STEPS = 6
DEADLINE = 180.0
MAX_TOOL_RESULT = 16 * 1024
MAX_HTTP_TOOLS = 10
MAX_INSTRUCTION = 20_000
HTTP_TOOL_NAME = re.compile(r"^[a-z0-9_]{1,40}$")

FRAME = (
    "You are one step of an automated workflow. Follow the instruction below and "
    "reply with only the text the next step should receive: no preamble, no "
    "explanation. Use a tool only when the instruction needs information or an "
    "action it provides."
)


class AgentError(Exception):
    """``code``: llm_unavailable, too_many_steps, timeout, llm_failed."""

    def __init__(self, code: str):
        super().__init__(f"workflowRun.agent_{code}")
        self.code = code


def register_skill() -> None:
    """Add the skill to upstream's registry (idempotent; multi-user mode only)."""
    from services import llm_skills

    if SKILL in llm_skills._BY_ID:
        return
    skill = llm_skills._skill(SKILL)
    llm_skills._SKILLS = (*llm_skills._SKILLS, skill)
    llm_skills._BY_ID = {**llm_skills._BY_ID, SKILL: skill}


def skill_state() -> dict:
    from services import llm_skills

    try:
        resolved = llm_skills.resolve_skill(SKILL)
    except KeyError:
        return {"ready": False, "reason": "unregistered"}
    return {"ready": resolved.ready, "reason": resolved.reason}


def valid_agent_config(step: dict) -> bool:
    text = step.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_INSTRUCTION:
        return False
    config = step.get("agent") or {}
    if not isinstance(config, dict):
        return False
    servers = config.get("mcp_servers") or []
    tools = config.get("http_tools") or []
    steps = config.get("max_steps", DEFAULT_STEPS)
    if not isinstance(servers, list) or len(servers) > 20 or not all(
            isinstance(s, str) for s in servers):
        return False
    if (not isinstance(steps, int) or isinstance(steps, bool)
            or not 1 <= steps <= MAX_STEPS):
        return False
    if not isinstance(tools, list) or len(tools) > MAX_HTTP_TOOLS:
        return False
    names = set()
    for tool in tools:
        if (not isinstance(tool, dict) or not isinstance(tool.get("name"), str)
                or not HTTP_TOOL_NAME.match(tool["name"]) or tool["name"] in names
                or not isinstance(tool.get("description", ""), str)
                or not valid_http_config(tool)):
            return False
        names.add(tool["name"])
    return True


def _function_name(prefix: str, *parts: str) -> str:
    name = re.sub(r"[^A-Za-z0-9_-]", "_", "_".join((prefix, *parts)))
    return name[:64]


@dataclass
class _Tool:
    schema: dict
    kind: str  # "mcp" | "http"
    server: McpServer | None = None
    target: str = ""  # MCP tool name
    http: dict | None = None


async def _collect_tools(config: dict, servers: dict[str, McpServer],
                         secrets: dict[str, str]) -> dict[str, _Tool]:
    tools: dict[str, _Tool] = {}
    for server_id in config.get("mcp_servers") or []:
        server = servers.get(server_id)
        if server is None:
            raise McpError("server_missing")
        async with mcp_client.connect(server, secrets) as conn:
            listed = await conn.list_tools()
        for tool in listed:
            name = _function_name("mcp", server.id, tool["name"])
            while name in tools:
                name = name[:60] + f"_{len(tools)}"
            tools[name] = _Tool(
                schema={"type": "function", "function": {
                    "name": name, "description": tool["description"][:1024],
                    "parameters": tool["input_schema"]}},
                kind="mcp", server=server, target=tool["name"])
    for tool in config.get("http_tools") or []:
        name = _function_name("http", tool["name"])
        tools[name] = _Tool(
            schema={"type": "function", "function": {
                "name": name, "description": (tool.get("description") or "")[:1024],
                "parameters": {"type": "object", "properties": {
                    "input": {"type": "string", "description": "Text for the request."}},
                    "required": ["input"]}}},
            kind="http", http=tool)
    return tools


async def _call_tool(tool: _Tool, raw_arguments: str, *, outbound, item_name: str,
                     secrets: dict[str, str]) -> str:
    try:
        arguments = json.loads(raw_arguments or "{}")
    except ValueError:
        return "Error: the arguments are not valid JSON."
    if not isinstance(arguments, dict):
        return "Error: the arguments must be a JSON object."
    try:
        if tool.kind == "mcp":
            async with mcp_client.connect(tool.server, secrets) as conn:
                result = await conn.call_tool(tool.target, arguments)
        else:
            text = arguments.get("input", "")
            result = await call_http_step(outbound, tool.http, value=str(text),
                                          item_name=item_name, secrets=secrets)
    except (McpError, OutboundRefused) as exc:
        # The model may recover (another tool, other arguments); the code is all it sees.
        return f"Error: {exc}"
    return result[:MAX_TOOL_RESULT]


def _message(response):
    choice = response.choices[0]
    return choice.message


def _assistant_entry(message) -> dict:
    entry = {"role": "assistant", "content": message.content or ""}
    calls = getattr(message, "tool_calls", None) or []
    if calls:
        entry["tool_calls"] = [{"id": c.id, "type": "function", "function": {
            "name": c.function.name, "arguments": c.function.arguments or "{}"}} for c in calls]
    return entry


async def run_agent(step: dict, value: str, *, servers: dict[str, McpServer],
                    secrets: dict[str, str], outbound, item_name: str,
                    client_factory=None) -> tuple[str, int]:
    """The step's answer and how many model turns it took."""
    from services import llm_skills

    resolve = client_factory or (lambda: llm_skills.resolve_skill_client(SKILL))
    skill = await asyncio.to_thread(resolve)
    if skill is None:
        raise AgentError("llm_unavailable")
    config = step.get("agent") or {}
    limit = config.get("max_steps", DEFAULT_STEPS)
    tools = await _collect_tools(config, servers, secrets)
    messages = [
        {"role": "system", "content": f"{FRAME}\n\nInstruction:\n{step['text'].strip()}"},
        {"role": "user", "content": value},
    ]
    deadline = time.monotonic() + DEADLINE
    for turn in range(1, limit + 1):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise AgentError("timeout")
        kwargs = {"model": skill.model, "messages": messages,
                  "timeout": min(skill.timeout, remaining)}
        if tools:
            kwargs["tools"] = [t.schema for t in tools.values()]
        try:
            response = await asyncio.wait_for(
                asyncio.to_thread(skill.client.chat.completions.create, **kwargs), remaining)
        except asyncio.TimeoutError:
            raise AgentError("timeout") from None
        except Exception:  # noqa: BLE001 - provider errors carry prompts; keep them out
            raise AgentError("llm_failed") from None
        message = _message(response)
        calls = getattr(message, "tool_calls", None) or []
        if not calls:
            return (message.content or "").strip(), turn
        messages.append(_assistant_entry(message))
        for call in calls:
            tool = tools.get(call.function.name)
            result = ("Error: there is no tool with this name." if tool is None else
                      await _call_tool(tool, call.function.arguments, outbound=outbound,
                                       item_name=item_name, secrets=secrets))
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
    raise AgentError("too_many_steps")
