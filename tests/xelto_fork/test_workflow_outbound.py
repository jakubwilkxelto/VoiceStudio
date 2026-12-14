"""Workflow calls out of the server: HTTP tool step, callbacks, audio URLs (fork G2.2)."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import sqlite3
import time

import httpx
import pytest

from xelto.workflows import outbound
from xelto.workflows.outbound import (
    Outbound,
    OutboundRefused,
    Policy,
    extract,
    render,
    valid_http_config,
)

from .conftest import CSRF, fork_db, new_client, sign_in
from .test_workflow_runs import (  # noqa: F401 - fixtures
    _edge,
    _step,
    alice,
    app,
    audio_workflow,
    calls,
    save,
    speech_workflow,
    wait,
)

SECRET_VALUE = "sk-very-secret-value"


# ── policy, templates, extraction

@pytest.mark.parametrize("url, private", [
    ("https://api.test/x", False),
    ("http://sub.example.com/a?b=1", False),
    ("http://n8n.lan:5678/webhook/1", True),
])
def test_policy_allows_listed_hosts(url, private):
    policy = Policy(public=("api.test", "*.example.com"), private=("n8n.lan",))
    assert policy.check(url) is private


@pytest.mark.parametrize("url, code", [
    ("https://example.com/", "host_not_allowed"),       # the wildcard is subdomains only
    ("https://evil-example.com/", "host_not_allowed"),
    ("https://api.test.evil.org/", "host_not_allowed"),
    ("ftp://api.test/", "bad_url"),
    ("https://user:pw@api.test/", "bad_url"),
    ("https://api.test:99999/", "bad_url"),
    (5, "bad_url"),
])
def test_policy_refuses(url, code):
    with pytest.raises(OutboundRefused) as caught:
        Policy(public=("api.test", "*.example.com")).check(url)
    assert caught.value.code == code


def test_nothing_leaves_without_a_host_list(monkeypatch):
    monkeypatch.delenv(outbound.PUBLIC_ENV, raising=False)
    monkeypatch.delenv(outbound.PRIVATE_ENV, raising=False)
    sent = []
    monkeypatch.setattr(outbound, "make_transport",
                        lambda private: httpx.MockTransport(lambda r: sent.append(r)))
    with pytest.raises(OutboundRefused) as caught:
        asyncio.run(Outbound().request("GET", "https://api.test/"))
    assert caught.value.code == "disabled" and sent == []


def test_public_hosts_are_pinned_to_checked_addresses():
    from services.public_download_transport import PublicDownloadTransport

    assert isinstance(outbound.make_transport(False), PublicDownloadTransport)


def test_render_escapes_by_context():
    fill = dict(value='He said "hi"\n& left', item_name="clip 1", secrets={"KEY": "s/3"})
    assert render('{"text": {{input_json}}}', **fill) == '{"text": "He said \\"hi\\"\\n& left"}'
    assert render("https://x/{{input}}?k={{secret.KEY}}", url=True, **fill) == \
        "https://x/He%20said%20%22hi%22%0A%26%20left?k=s%2F3"
    assert render("{{ item.name }} {{other}}", **fill) == "clip 1 {{other}}"
    with pytest.raises(OutboundRefused) as caught:
        render("{{secret.MISSING}}", **fill)
    assert caught.value.code == "secret_missing"


def test_extract():
    data = {"data": {"items": [{"text": "a"}, {"n": [1, 2]}]}}
    assert extract(data, "data.items[0].text") == "a"
    assert extract(data, "data.items[1].n[1]") == 2
    for path in ("data.items[5]", "data.missing", "data.items.text", "data..[x"):
        with pytest.raises(OutboundRefused):
            extract(data, path)


@pytest.mark.parametrize("config, ok", [
    ({"method": "POST", "url": "https://api.test"}, True),
    ({"url": "https://api.test", "headers": [{"name": "X-Key", "value": "{{secret.K}}"}]}, True),
    ({"method": "TRACE", "url": "https://api.test"}, False),
    ({"method": "GET", "url": " "}, False),
    ({"url": "https://api.test", "headers": [{"name": "Host", "value": "x"}]}, False),
    ({"url": "https://api.test", "headers": [{"name": "X", "value": "a\r\nB: c"}]}, False),
    ({"url": "https://api.test", "headers": [{"name": "bad name", "value": "x"}]}, False),
    ({"url": "https://api.test", "headers": [{"name": "X", "value": "1"}] * 21}, False),
    (None, False),
])
def test_http_config_validation(config, ok):
    assert valid_http_config(config) is ok


def _run(handler, url="https://api.test/x", limit=outbound.MAX_RESPONSE, monkeypatch=None):
    monkeypatch.setenv(outbound.PUBLIC_ENV, "api.test")
    monkeypatch.setattr(outbound, "make_transport", lambda private: httpx.MockTransport(handler))
    return asyncio.run(Outbound().request("GET", url, limit=limit))


def test_redirects_are_not_followed(monkeypatch):
    seen = []

    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(302, headers={"location": "http://127.0.0.1/admin"})

    with pytest.raises(OutboundRefused) as caught:
        _run(handler, monkeypatch=monkeypatch)
    assert caught.value.code == "redirect" and seen == ["https://api.test/x"]


@pytest.mark.parametrize("response, code", [
    (httpx.Response(200, content=b"x" * 2048), "too_large"),
    (httpx.Response(200, headers={"content-length": "999999"}, content=b"x"), "too_large"),
    (httpx.Response(500, content=b"boom"), "http_status"),
])
def test_response_limits(monkeypatch, response, code):
    with pytest.raises(OutboundRefused) as caught:
        _run(lambda r: response, limit=1024, monkeypatch=monkeypatch)
    assert caught.value.code == code


@pytest.mark.parametrize("error, code", [
    ("private", "private_address"),
    (httpx.ConnectTimeout("t"), "timeout"),
    (httpx.ConnectError("c"), "unreachable"),
])
def test_transport_failures_become_codes(monkeypatch, error, code):
    from services.public_download_transport import PinnedLookupRefused

    def handler(request):
        raise PinnedLookupRefused("resolves to 127.0.0.1") if error == "private" else error

    with pytest.raises(OutboundRefused) as caught:
        _run(handler, monkeypatch=monkeypatch)
    assert caught.value.code == code


# ── secrets

def test_secrets_are_write_only_and_per_user(app, idp, alice, db_path):
    assert alice.put("/api/xelto/secrets/API_KEY", json={"value": SECRET_VALUE},
                     headers=CSRF).status_code == 204
    listed = alice.get("/api/xelto/secrets").json()["secrets"]
    assert [s["name"] for s in listed] == ["API_KEY"] and SECRET_VALUE not in json.dumps(listed)
    stored = sqlite3.connect(fork_db(db_path)).execute(
        "SELECT value FROM xelto_workflow_secret").fetchone()[0]
    assert SECRET_VALUE not in stored
    assert alice.put("/api/xelto/secrets/API_KEY", json={"value": SECRET_VALUE}).status_code == 403
    assert alice.put("/api/xelto/secrets/lower", json={"value": "x"},
                     headers=CSRF).status_code == 404
    assert alice.put("/api/xelto/secrets/BIG", json={"value": "x" * 4097},
                     headers=CSRF).status_code == 422
    with new_client(app) as bob:
        sign_in(bob, idp, idp.bob)
        assert bob.get("/api/xelto/secrets").json() == {"secrets": []}
        assert bob.delete("/api/xelto/secrets/API_KEY", headers=CSRF).status_code == 204
    assert len(alice.get("/api/xelto/secrets").json()["secrets"]) == 1
    assert alice.delete("/api/xelto/secrets/API_KEY", headers=CSRF).status_code == 204
    assert alice.get("/api/xelto/secrets").json() == {"secrets": []}


def test_outbound_state(app, idp, alice, monkeypatch):
    monkeypatch.delenv(outbound.PUBLIC_ENV, raising=False)
    state = alice.get("/api/xelto/outbound").json()
    assert state["enabled"] is False and "hosts" not in state
    assert set(state["agent"]) == {"ready", "reason"}
    monkeypatch.setenv(outbound.PUBLIC_ENV, "api.test")
    assert alice.get("/api/xelto/outbound").json()["enabled"] is True
    with new_client(app) as admin:
        sign_in(admin, idp, idp.admin)
        assert admin.get("/api/xelto/outbound").json()["hosts"] == ["api.test"]


# ── the HTTP tool step in a run

def http_workflow(config=None):
    config = config or {
        "method": "POST",
        "url": "https://api.test/v1/rewrite?item={{item.name}}",
        "headers": [{"name": "Authorization", "value": "Bearer {{secret.API_KEY}}"}],
        "body": '{"text": {{input_json}}}',
        "extract": "result.text",
    }
    return {"id": "w3", "name": "HTTP", "updatedAt": 0,
            "steps": [_step("a", "start", text='Say "hi"'), _step("h", "http", http=config),
                      _step("s", "speak", voiceId="v1"), _step("z", "end")],
            "connections": [_edge("a", "h"), _edge("h", "s"), _edge("s", "z")]}


@pytest.fixture
def remote(monkeypatch):
    """A fake outside world; every outbound request lands here."""
    state = {"requests": [], "reply": None}

    def handler(request: httpx.Request):
        state["requests"].append(request)
        if state["reply"] is not None:
            return state["reply"](request)
        body = json.loads(request.content or b"{}")
        return httpx.Response(200, json={"result": {"text": body.get("text", "") + "!"}})

    monkeypatch.setenv(outbound.PUBLIC_ENV, "api.test,hooks.test,media.test")
    monkeypatch.setattr(outbound, "make_transport", lambda private: httpx.MockTransport(handler))
    return state


def test_http_step_calls_out_with_the_owners_secret(alice, calls, remote, caplog):
    save(alice, http_workflow())
    alice.put("/api/xelto/secrets/API_KEY", json={"value": SECRET_VALUE}, headers=CSRF)
    res = alice.post("/api/xelto/workflows/w3/run", json={}, headers=CSRF)
    assert res.status_code == 202, res.text
    run = wait(alice, f"/api/xelto/runs/{res.json()['run_id']}")
    assert run["status"] == "done", run
    request = remote["requests"][0]
    assert request.method == "POST"
    assert str(request.url) == "https://api.test/v1/rewrite?item=1"
    assert request.headers["authorization"] == f"Bearer {SECRET_VALUE}"
    assert request.headers["content-type"] == "application/json"
    assert json.loads(request.content) == {"text": 'Say "hi"'}
    assert [c[2] for c in calls if c[0] == "generate"] == ['Say "hi"!']
    assert SECRET_VALUE not in json.dumps(run) and SECRET_VALUE not in caplog.text


def test_http_step_without_its_secret_fails_before_sending(alice, remote):
    save(alice, http_workflow())
    res = alice.post("/api/xelto/workflows/w3/run", json={}, headers=CSRF)
    run = wait(alice, f"/api/xelto/runs/{res.json()['run_id']}")
    assert run["status"] == "failed"
    assert run["items"][0]["error"] == "workflowRun.outbound_secret_missing"
    assert remote["requests"] == []


def test_http_step_fails_when_the_operator_has_not_enabled_outbound(alice, monkeypatch):
    monkeypatch.delenv(outbound.PUBLIC_ENV, raising=False)
    save(alice, http_workflow({"method": "GET", "url": "https://api.test/"}))
    res = alice.post("/api/xelto/workflows/w3/run", json={}, headers=CSRF)
    run = wait(alice, f"/api/xelto/runs/{res.json()['run_id']}")
    assert run["items"][0]["error"] == "workflowRun.outbound_disabled"


def test_misconfigured_http_step_is_refused_up_front(alice):
    save(alice, http_workflow({"method": "GET", "url": ""}))
    res = alice.post("/api/xelto/workflows/w3/run", json={}, headers=CSRF)
    assert res.status_code == 422 and res.json()["code"] == "http"


# ── callbacks

@pytest.fixture
def fast_retries(monkeypatch):
    from xelto.workflows import service

    monkeypatch.setattr(service, "CALLBACK_DELAYS", (0.0, 0.0, 0.0))


def _wait_callback(client, url, timeout=10.0):
    deadline = time.monotonic() + timeout
    while True:
        run = client.get(url).json()
        if run.get("callback"):
            return run
        assert time.monotonic() < deadline, run
        time.sleep(0.02)


def test_webhook_callback_is_signed_and_retried(app, alice, remote, fast_retries):
    save(alice, speech_workflow())
    issued = alice.post("/api/xelto/workflows/w1/hook", headers=CSRF).json()
    attempts = []

    def reply(request):
        attempts.append(request)
        return httpx.Response(500 if len(attempts) < 3 else 204)

    remote["reply"] = reply
    with new_client(app) as outside:
        res = outside.post(f"/api/xelto/hooks/{issued['token']}",
                           json={"text": "Hi", "callback_url": "https://hooks.test/done"})
        assert res.status_code == 202, res.text
        run = _wait_callback(outside, res.json()["status_url"])
    assert run["status"] == "done" and run["callback"] == "sent"
    assert len(attempts) == 3
    delivered = attempts[-1]
    expected = "sha256=" + hmac.new(bytes.fromhex(issued["signing_secret"]), delivered.content,
                                    hashlib.sha256).hexdigest()
    assert delivered.headers["x-xelto-signature"] == expected
    body = json.loads(delivered.content)
    assert body["id"] == run["id"] and body["status"] == "done"
    assert body["items"][0]["output"] == {"kind": "audio", "path": "items/0/audio"}
    assert "callback_url" not in body


def test_callback_gives_up_after_retries(alice, remote, fast_retries):
    save(alice, speech_workflow())
    remote["reply"] = lambda request: httpx.Response(503)
    res = alice.post("/api/xelto/workflows/w1/run",
                     json={"callback_url": "https://hooks.test/done"}, headers=CSRF)
    run = _wait_callback(alice, f"/api/xelto/runs/{res.json()['run_id']}")
    assert run["callback"] == "failed" and len(remote["requests"]) == 4
    assert "x-xelto-signature" not in remote["requests"][0].headers  # owner run: unsigned


def test_callback_to_an_unlisted_host_is_refused_up_front(alice, remote):
    save(alice, speech_workflow())
    res = alice.post("/api/xelto/workflows/w1/run",
                     json={"callback_url": "http://169.254.169.254/latest"}, headers=CSRF)
    assert res.status_code == 422 and res.json()["code"] == "outbound_host_not_allowed"
    assert alice.get("/api/xelto/workflows/w1/runs").json() == {"runs": []}


# ── audio from a URL

def test_audio_url_is_fetched_through_the_gate(alice, calls, remote):
    remote["reply"] = lambda request: httpx.Response(200, content=b"remote-bytes")
    save(alice, audio_workflow())
    res = alice.post("/api/xelto/workflows/w2/run",
                     json={"audio_url": "https://media.test/files/intro%20one.wav"}, headers=CSRF)
    assert res.status_code == 202, res.text
    run = wait(alice, f"/api/xelto/runs/{res.json()['run_id']}")
    assert run["status"] == "done", run
    assert run["items"][0]["name"] == "intro one"
    assert run["items"][0]["output"]["text"] == "Olá Cześć remote-bytes"


def test_audio_url_failure_fails_the_clip(alice, remote):
    remote["reply"] = lambda request: httpx.Response(404)
    save(alice, audio_workflow())
    res = alice.post("/api/xelto/workflows/w2/run",
                     json={"audio_urls": ["https://media.test/a.wav"]}, headers=CSRF)
    run = wait(alice, f"/api/xelto/runs/{res.json()['run_id']}")
    assert run["items"][0]["error"] == "workflowRun.outbound_http_status"


@pytest.mark.parametrize("body", [
    {"audio_url": "https://elsewhere.test/a.wav"},
    {"audio_url": "file:///etc/passwd"},
])
def test_audio_url_to_an_unlisted_host_is_refused(alice, remote, body):
    save(alice, audio_workflow())
    res = alice.post("/api/xelto/workflows/w2/run", json=body, headers=CSRF)
    assert res.status_code == 422
    assert res.json()["code"] in ("outbound_host_not_allowed", "outbound_bad_url")


@pytest.mark.parametrize("body", [{"audio_urls": "x"}, {"audio_url": 5}, {"callback_url": 5}])
def test_malformed_outbound_fields(alice, body):
    save(alice, audio_workflow())
    assert alice.post("/api/xelto/workflows/w2/run", json=body,
                      headers=CSRF).status_code == 422
