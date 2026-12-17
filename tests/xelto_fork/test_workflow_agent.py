"""The workflow Agent step (fork G2.3): an LLM skill that may call MCP and HTTP tools."""
from __future__ import annotations

import asyncio
import json
import time
from types import SimpleNamespace

import httpx
import pytest

from xelto.workflows import agent, mcp_client, outbound
from xelto.workflows.agent import AgentError, run_agent, valid_agent_config
from xelto.workflows.mcp_client import McpServer
from xelto.workflows.outbound import Outbound

from .conftest import CSRF
from .test_workflow_mcp import FakeConnection
from .test_workflow_runs import (  # noqa: F401 - fixtures
    _edge,
    _step,
    alice,
    app,
    calls,
    save,
    wait,
)


def reply(content=None, tool_calls=()):
    calls_ = [SimpleNamespace(id=f"c{i}", function=SimpleNamespace(name=n, arguments=a))
              for i, (n, a) in enumerate(tool_calls)]
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
        content=content, tool_calls=calls_ or None))])


class FakeLLM:
    """A skill client answering from a script; records every request."""

    def __init__(self, *script, delay=0.0, error=None):
        self.script, self.requests, self.delay, self.error = list(script), [], delay, error
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        self.requests.append(json.loads(json.dumps(kwargs, default=str)))
        if self.delay:
            time.sleep(self.delay)
        if self.error:
            raise self.error
        return self.script.pop(0)


def skill(llm):
    return lambda: SimpleNamespace(client=llm, model="test-model", provider_id="p", timeout=30)


def step(text="Rewrite it politely.", **config):
    return {"id": "g", "kind": "agent", "text": text, "agent": config}


def go(llm, the_step, value="hi", servers=None, secrets=None):
    return asyncio.run(run_agent(the_step, value, servers=servers or {}, secrets=secrets or {},
                                 outbound=Outbound(), item_name="1", client_factory=skill(llm)))


@pytest.fixture
def world(monkeypatch):
    """MCP and HTTP tools that answer locally."""
    state = {"mcp": [], "http": []}

    def connect(server, secrets):
        return FakeConnection(state["mcp"], result=f"{server.id} says 42")

    def handler(request):
        state["http"].append(request)
        return httpx.Response(200, json={"forecast": "sunny in " + json.loads(request.content)["q"]})

    monkeypatch.setattr(mcp_client, "connect", connect)
    monkeypatch.setenv(outbound.PUBLIC_ENV, "api.test,mcp.test")
    monkeypatch.setattr(outbound, "make_transport", lambda private: httpx.MockTransport(handler))
    return state


WEATHER = {"name": "weather", "description": "Weather for a city.", "method": "POST",
           "url": "https://api.test/weather", "headers": [],
           "body": '{"q": {{input_json}}}', "extract": "forecast"}


def test_without_tools_the_answer_is_the_reply(world):
    llm = FakeLLM(reply("Hello there."))
    assert go(llm, step()) == ("Hello there.", 1)
    request = llm.requests[0]
    assert "tools" not in request
    assert request["messages"][0]["role"] == "system"
    assert "Rewrite it politely." in request["messages"][0]["content"]
    assert request["messages"][1] == {"role": "user", "content": "hi"}


def test_calls_mcp_then_http_then_answers(world):
    llm = FakeLLM(
        reply(tool_calls=[("mcp_kb_lookup", '{"q": "answer"}')]),
        reply(tool_calls=[("http_weather", '{"input": "Kraków"}')]),
        reply("42, and sunny in Kraków."),
    )
    servers = {"kb": McpServer("kb", "KB", "https://mcp.test/mcp")}
    answer, turns = go(llm, step(mcp_servers=["kb"], http_tools=[WEATHER]), servers=servers)
    assert (answer, turns) == ("42, and sunny in Kraków.", 3)
    assert world["mcp"] == [("lookup", {"q": "answer"})]
    assert json.loads(world["http"][0].content) == {"q": "Kraków"}
    names = [t["function"]["name"] for t in llm.requests[0]["tools"]]
    assert names == ["mcp_kb_lookup", "http_weather"]
    tool_messages = [m for m in llm.requests[2]["messages"] if m["role"] == "tool"]
    assert [m["content"] for m in tool_messages] == ["kb says 42", "sunny in Kraków"]


def test_tool_mistakes_go_back_to_the_model(world):
    llm = FakeLLM(
        reply(tool_calls=[("no_such_tool", "{}"), ("http_weather", "not json")]),
        reply("Sorry."),
    )
    assert go(llm, step(http_tools=[WEATHER]))[0] == "Sorry."
    results = [m["content"] for m in llm.requests[1]["messages"] if m["role"] == "tool"]
    assert results == ["Error: there is no tool with this name.",
                       "Error: the arguments are not valid JSON."]
    assert world["http"] == []


def test_a_refused_call_is_reported_to_the_model_as_a_code(world, monkeypatch):
    monkeypatch.setenv(outbound.PUBLIC_ENV, "mcp.test")  # api.test no longer allowed
    llm = FakeLLM(reply(tool_calls=[("http_weather", '{"input": "x"}')]), reply("done"))
    go(llm, step(http_tools=[WEATHER]))
    result = [m for m in llm.requests[1]["messages"] if m["role"] == "tool"][0]["content"]
    assert result == "Error: workflowRun.outbound_host_not_allowed"


def test_step_limit(world):
    llm = FakeLLM(*[reply(tool_calls=[("http_weather", '{"input": "x"}')])] * 3)
    with pytest.raises(AgentError) as caught:
        go(llm, step(http_tools=[WEATHER], max_steps=3))
    assert caught.value.code == "too_many_steps" and len(llm.requests) == 3


def test_time_limit(world, monkeypatch):
    monkeypatch.setattr(agent, "DEADLINE", 0.2)
    with pytest.raises(AgentError) as caught:
        go(FakeLLM(reply("late"), delay=1.0), step())
    assert caught.value.code == "timeout"


def test_unavailable_and_failing_llm(world):
    with pytest.raises(AgentError) as caught:
        asyncio.run(run_agent(step(), "hi", servers={}, secrets={}, outbound=Outbound(),
                              item_name="1", client_factory=lambda: None))
    assert caught.value.code == "llm_unavailable"
    with pytest.raises(AgentError) as caught:
        go(FakeLLM(error=RuntimeError("prompt: Rewrite it politely.")), step())
    assert caught.value.code == "llm_failed" and "Rewrite" not in str(caught.value)


def test_missing_mcp_server(world):
    from xelto.workflows.mcp_client import McpError

    with pytest.raises(McpError) as caught:
        go(FakeLLM(reply("x")), step(mcp_servers=["gone"]))
    assert caught.value.code == "server_missing"


@pytest.mark.parametrize("the_step, ok", [
    (step(), True),
    (step(mcp_servers=["kb"], http_tools=[WEATHER], max_steps=10), True),
    (step(text="  "), False),
    (step(max_steps=0), False),
    (step(max_steps=11), False),
    (step(max_steps=True), False),
    (step(http_tools=[{**WEATHER, "name": "Bad Name"}]), False),
    (step(http_tools=[WEATHER, WEATHER]), False),
    (step(http_tools=[{**WEATHER, "url": ""}]), False),
    (step(mcp_servers="kb"), False),
])
def test_config_validation(the_step, ok):
    assert valid_agent_config(the_step) is ok


# ── in a run, through the LLM skill

def agent_workflow(text="Answer briefly."):
    return {"id": "w5", "name": "Agent", "updatedAt": 0,
            "steps": [_step("a", "start", text="What is 6 x 7?"), _step("g", "agent", text=text),
                      _step("s", "speak", voiceId="v1"), _step("z", "end")],
            "connections": [_edge("a", "g"), _edge("g", "s"), _edge("s", "z")]}


def test_agent_in_a_run_uses_the_workflow_agent_skill(alice, calls, monkeypatch):
    from services import llm_skills

    llm = FakeLLM(reply("42"))
    asked = []

    def resolve(skill_id):
        asked.append(skill_id)
        return skill(llm)()

    monkeypatch.setattr(llm_skills, "resolve_skill_client", resolve)
    save(alice, agent_workflow())
    res = alice.post("/api/xelto/workflows/w5/run", json={}, headers=CSRF)
    assert res.status_code == 202, res.text
    run = wait(alice, f"/api/xelto/runs/{res.json()['run_id']}")
    assert run["status"] == "done", run
    assert asked == ["workflow_agent"]
    assert run["items"][0]["agent_steps"] == 1
    assert [c[2] for c in calls if c[0] == "generate"] == ["42"]
    # The owner sees what went into each step (fork G6.1); lists stay free of prompts.
    assert run["items"][0]["steps"]["a"]["value"]["text"] == "What is 6 x 7?"
    listed = alice.get("/api/xelto/runs").json()["runs"]
    assert listed and "6 x 7" not in json.dumps(listed)


def test_agent_without_a_ready_skill_fails_the_clip(alice, monkeypatch):
    from services import llm_skills

    monkeypatch.setattr(llm_skills, "resolve_skill_client", lambda skill_id: None)
    save(alice, agent_workflow())
    res = alice.post("/api/xelto/workflows/w5/run", json={}, headers=CSRF)
    run = wait(alice, f"/api/xelto/runs/{res.json()['run_id']}")
    assert run["items"][0]["error"] == "workflowRun.agent_llm_unavailable"


def test_agent_without_an_instruction_is_refused_up_front(alice):
    save(alice, agent_workflow(text=" "))
    res = alice.post("/api/xelto/workflows/w5/run", json={}, headers=CSRF)
    assert res.status_code == 422 and res.json()["code"] == "agent"


def test_skill_is_registered_only_in_multiuser_mode(app):
    from services import llm_skills

    assert llm_skills.get_skill("workflow_agent") is not None
    agent.register_skill()  # idempotent
    assert [s.id for s in llm_skills.all_skills()].count("workflow_agent") == 1


def test_skill_is_absent_without_multiuser_mode():
    from services import llm_skills

    assert llm_skills.get_skill("workflow_agent") is None
