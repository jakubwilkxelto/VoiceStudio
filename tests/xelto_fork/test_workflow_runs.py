"""Workflow runs on the server and their webhooks (fork G2)."""
from __future__ import annotations

import asyncio
import time

import pytest
from fastapi import Depends, File, Form, Request, UploadFile
from fastapi.responses import Response

from api.dependencies import require_admin, require_consumer
from xelto.identity import current_identity

from .conftest import CSRF, build_app, new_client, sign_in

LIBRARY = "/api/xelto/workflows"
RUN = "/api/xelto/workflows/w1/run"


def _step(id, kind, **kw):
    return {"id": id, "kind": kind, "position": {"x": 0, "y": 0}, "title": "", "text": "",
            "phone": "", **kw}


def _edge(s, t):
    return {"id": f"{s}-{t}", "source": s, "target": t}


def speech_workflow(doc_id="w1", text="One\n---\nTwo", voice="v1"):
    return {"id": doc_id, "name": "Speech", "updatedAt": 0,
            "steps": [_step("a", "start", text=text), _step("b", "speak", voiceId=voice),
                      _step("c", "normalize", targetDb=-3), _step("z", "end")],
            "connections": [_edge("a", "b"), _edge("b", "c"), _edge("c", "z")]}


def audio_workflow(doc_id="w2"):
    return {"id": doc_id, "name": "Audio", "updatedAt": 0,
            "steps": [_step("a", "audio", media=[]), _step("t", "transcribe"),
                      _step("r", "translate", sourceLanguage="Polish",
                            language="Portuguese (Portugal)"), _step("z", "end")],
            "connections": [_edge("a", "t"), _edge("t", "r"), _edge("r", "z")]}


@pytest.fixture
def calls():
    return []


@pytest.fixture
def app(multiuser_env, db_path, idp, calls):
    from xelto import install

    app = build_app()
    app.state.slow = None

    def who():
        identity = current_identity.get()
        return identity.sub if identity else None

    @app.post("/generate", dependencies=[Depends(require_consumer)])
    async def generate(request: Request, text: str = Form(...), profile_id: str = Form(""),
                       language: str = Form(""), speed: str = Form("")):
        calls.append(("generate", who(), text, profile_id, language, speed,
                      request.client.host))
        if app.state.slow is not None:
            await asyncio.sleep(app.state.slow)
        return Response(f"speech:{text}".encode(), media_type="audio/wav")

    @app.post("/tools/normalize-speech", dependencies=[Depends(require_admin)])
    async def normalize(audio: UploadFile = File(...), target_dbfs: str = Form(...)):
        calls.append(("normalize", who(), target_dbfs))
        return Response(b"norm:" + await audio.read(), media_type="audio/wav")

    @app.get("/dictation/readiness", dependencies=[Depends(require_consumer)])
    def readiness(purpose: str):
        return {"ready": True}

    @app.post("/transcribe", dependencies=[Depends(require_consumer)])
    async def transcribe(audio: UploadFile = File(...), mode: str = Form("")):
        calls.append(("transcribe", who(), mode))
        return {"text": "Cześć " + (await audio.read()).decode()}

    @app.post("/dub/translate", dependencies=[Depends(require_consumer)])
    async def translate(request: Request):
        body = await request.json()
        calls.append(("translate", who(), body["source_lang"], body["target_lang"]))
        return {"translated": [{"id": "workflow", "text": "Olá " + body["segments"][0]["text"]}]}

    install(app, oidc_transport=idp.transport)
    return app


@pytest.fixture
def alice(app, idp):
    with new_client(app) as client:
        sign_in(client, idp, idp.alice)
        yield client


def save(client, *documents):
    current = client.get(LIBRARY).json()["revision"]
    res = client.put(LIBRARY, json={"library": {"activeId": documents[0]["id"],
                                                "documents": list(documents)},
                                    "base_revision": current}, headers=CSRF)
    assert res.status_code == 200, res.text


def wait(client, url, until=("done", "failed", "cancelled"), timeout=10.0):
    deadline = time.monotonic() + timeout
    while True:
        body = client.get(url).json()
        if body["status"] in until:
            return body
        assert time.monotonic() < deadline, body
        time.sleep(0.02)


def test_owner_runs_a_saved_workflow_as_themselves(alice, calls):
    save(alice, speech_workflow())
    res = alice.post(RUN, json={}, headers=CSRF)
    assert res.status_code == 202, res.text
    run = wait(alice, f"/api/xelto/runs/{res.json()['run_id']}")
    assert run["status"] == "done" and run["error"] is None
    assert [i["state"] for i in run["items"]] == ["done", "done"]
    audio = alice.get(run["items"][1]["output"]["url"])
    assert audio.status_code == 200 and audio.content == b"norm:speech:Two"
    generated = [c for c in calls if c[0] == "generate"]
    # Same fields the editor sends, as the owner, through the gate's user peer.
    assert generated[0][1:6] == ("sub-alice", "One", "v1", "Auto", "1")
    assert generated[0][6] != "127.0.0.1"
    assert ("normalize", "sub-alice", "-3") in calls
    listed = alice.get("/api/xelto/workflows/w1/runs").json()["runs"]
    assert [r["id"] for r in listed] == [run["id"]]


def test_run_text_replaces_the_saved_clips(alice, calls):
    save(alice, speech_workflow())
    res = alice.post(RUN, json={"text": "Only this"}, headers=CSRF)
    run = wait(alice, f"/api/xelto/runs/{res.json()['run_id']}")
    assert len(run["items"]) == 1
    assert [c[2] for c in calls if c[0] == "generate"] == ["Only this"]


def test_audio_workflow_takes_uploaded_files(alice, calls):
    save(alice, audio_workflow())
    res = alice.post("/api/xelto/workflows/w2/run", headers=CSRF,
                     files=[("audio", ("intro.wav", b"one", "audio/wav")),
                            ("audio", ("outro.wav", b"two", "audio/wav"))])
    assert res.status_code == 202, res.text
    run = wait(alice, f"/api/xelto/runs/{res.json()['run_id']}")
    assert [i["name"] for i in run["items"]] == ["intro", "outro"]
    assert run["items"][0]["output"] == {"kind": "text", "text": "Olá Cześć one"}
    assert ("translate", "sub-alice", "pl", "pt-PT") in calls
    # An audio workflow without audio is refused before anything is queued.
    refused = alice.post("/api/xelto/workflows/w2/run", json={"text": "x"}, headers=CSRF)
    assert refused.status_code == 422 and refused.json()["code"] == "media"


def test_cookie_writes_need_csrf_and_signed_out_is_refused(app, alice):
    save(alice, speech_workflow())
    assert alice.post(RUN, json={}).status_code == 403
    with new_client(app) as anonymous:
        assert anonymous.post(RUN, json={}, headers=CSRF).status_code == 401
        assert anonymous.get("/api/xelto/runs/abc").status_code == 401


def test_bearer_token_user_runs_without_csrf(app, idp, calls):
    token = idp.access_token(idp.alice)
    with new_client(app, headers={"authorization": f"Bearer {token}"}) as api:
        save_res = api.put(LIBRARY, json={"library": {"documents": [speech_workflow()]},
                                          "base_revision": 0})
        assert save_res.status_code == 200
        res = api.post(RUN, json={})
        assert res.status_code == 202
        assert wait(api, f"/api/xelto/runs/{res.json()['run_id']}")["status"] == "done"


def test_unknown_and_invalid_workflows(alice):
    save(alice, speech_workflow(voice=""))
    assert alice.post("/api/xelto/workflows/nope/run", json={}, headers=CSRF).status_code == 404
    res = alice.post(RUN, json={}, headers=CSRF)
    assert res.status_code == 422
    assert res.json() == {"detail": "workflowRun.invalid_voice", "code": "voice"}


def test_another_user_cannot_see_or_cancel_a_run(app, idp, alice):
    save(alice, speech_workflow())
    run_id = alice.post(RUN, json={}, headers=CSRF).json()["run_id"]
    run = wait(alice, f"/api/xelto/runs/{run_id}")
    with new_client(app) as bob:
        sign_in(bob, idp, idp.bob)
        assert bob.get(f"/api/xelto/runs/{run_id}").status_code == 404
        assert bob.get(run["items"][0]["output"]["url"]).status_code == 404
        assert bob.post(f"/api/xelto/runs/{run_id}/cancel", headers=CSRF).status_code == 404
        assert bob.post(RUN, json={}, headers=CSRF).status_code == 404  # not bob's workflow
        assert bob.get("/api/xelto/workflows/w1/runs").json() == {"runs": []}


def test_webhook_runs_as_the_owner(app, alice, calls):
    save(alice, speech_workflow())
    assert alice.get("/api/xelto/workflows/w1/hook").json() == {"active": False,
                                                                "created_at": None}
    issued = alice.post("/api/xelto/workflows/w1/hook", headers=CSRF)
    assert issued.status_code == 201
    token = issued.json()["token"]
    assert alice.get("/api/xelto/workflows/w1/hook").json()["active"] is True
    with new_client(app) as outside:  # no session, no CSRF: the token is the credential
        res = outside.post(f"/api/xelto/hooks/{token}", json={"text": "From outside"})
        assert res.status_code == 202, res.text
        status_url = res.json()["status_url"]
        run = wait(outside, status_url)
        assert run["status"] == "done"
        assert outside.get(run["items"][0]["output"]["url"]).content == \
            b"norm:speech:From outside"
    assert [c[1] for c in calls if c[0] == "generate"] == ["sub-alice"]
    # The owner sees the webhook's run too.
    assert alice.get(f"/api/xelto/runs/{run['id']}").json()["status"] == "done"


def test_webhook_token_rotation_and_revocation(app, alice):
    save(alice, speech_workflow())
    first = alice.post("/api/xelto/workflows/w1/hook", headers=CSRF).json()["token"]
    with new_client(app) as outside:
        run_id = outside.post(f"/api/xelto/hooks/{first}", json={}).json()["run_id"]
        second = alice.post("/api/xelto/workflows/w1/hook", headers=CSRF).json()["token"]
        assert outside.post(f"/api/xelto/hooks/{first}", json={}).status_code == 404
        assert outside.get(f"/api/xelto/hooks/{first}/runs/{run_id}").status_code == 404
        # A new token does not reach runs started through the old one.
        assert outside.get(f"/api/xelto/hooks/{second}/runs/{run_id}").status_code == 404
        assert alice.delete("/api/xelto/workflows/w1/hook", headers=CSRF).status_code == 204
        assert outside.post(f"/api/xelto/hooks/{second}", json={}).status_code == 404
        assert outside.post("/api/xelto/hooks/" + "x" * 43, json={}).status_code == 404
        assert outside.post("/api/xelto/hooks/short", json={}).status_code == 404


def test_webhook_for_a_missing_workflow_is_404(alice):
    assert alice.post("/api/xelto/workflows/nope/hook", headers=CSRF).status_code == 404


def test_webhook_rate_limit(app, alice):
    save(alice, speech_workflow(voice=""))  # invalid: every call is refused quickly
    token = alice.post("/api/xelto/workflows/w1/hook", headers=CSRF).json()["token"]
    with new_client(app) as outside:
        codes = [outside.post(f"/api/xelto/hooks/{token}", json={}).status_code
                 for _ in range(11)]
    assert codes[:10] == [422] * 10 and codes[10] == 429


def test_body_limits(alice):
    save(alice, speech_workflow())
    big = alice.post(RUN, content=b'{"text": "' + b"x" * (1024 * 1024) + b'"}',
                     headers={**CSRF, "content-type": "application/json"})
    assert big.status_code == 413
    assert alice.post(RUN, content=b"{", headers={**CSRF, "content-type": "application/json"}
                      ).status_code == 422
    assert alice.post(RUN, json={"text": 5}, headers=CSRF).status_code == 422


def test_too_many_waiting_runs(alice):
    from xelto import store
    from xelto.workflows.store import RunStore

    save(alice, speech_workflow())
    runs = RunStore(store.db_path)
    for _ in range(5):
        runs.create("sub-alice", "w1", [], None)
    res = alice.post(RUN, json={}, headers=CSRF)
    # The first run sweeps the five as interrupted, so it is accepted...
    assert res.status_code == 202
    for _ in range(5):
        runs.create("sub-alice", "w1", [], None)
    # ...and five live ones after that make the next wait.
    refused = alice.post(RUN, json={}, headers=CSRF)
    assert refused.status_code == 429 and refused.headers["retry-after"] == "30"


def test_restart_marks_unfinished_runs_failed(db_path):
    from xelto import store
    from xelto.workflows.store import INTERRUPTED, RunStore

    runs = RunStore(store.db_path)
    queued = runs.create("sub-alice", "w1", [], None)
    runs.update(queued.id, status="done", items=[])
    live = runs.create("sub-alice", "w1", [], None)
    assert runs.sweep_interrupted() == 1
    assert runs.get("sub-alice", live.id).status == "failed"
    assert runs.get("sub-alice", live.id).error == INTERRUPTED
    assert runs.get("sub-alice", queued.id).status == "done"


def test_cancel_a_running_run(app, alice):
    app.state.slow = 30
    save(alice, speech_workflow())
    run_id = alice.post(RUN, json={}, headers=CSRF).json()["run_id"]
    wait(alice, f"/api/xelto/runs/{run_id}", until=("running",))
    assert alice.post(f"/api/xelto/runs/{run_id}/cancel", headers=CSRF).json() == \
        {"cancelled": True}
    run = wait(alice, f"/api/xelto/runs/{run_id}")
    assert run["status"] == "cancelled"
    assert [i["state"] for i in run["items"]] == ["cancelled", "cancelled"]
    assert alice.post(f"/api/xelto/runs/{run_id}/cancel", headers=CSRF).json() == \
        {"cancelled": False}


def test_master_key_cannot_run_workflows(multiuser_env, db_path, idp):
    from xelto import install

    multiuser_env.setenv("OMNIVOICE_API_KEY", "m" * 40)
    multiuser_env.setenv("OMNIVOICE_MULTIUSER_ALLOW_MASTER_KEY", "1")
    app = build_app()
    install(app, oidc_transport=idp.transport)
    with new_client(app, headers={"authorization": "Bearer " + "m" * 40}) as client:
        assert client.post(RUN, json={}).status_code == 403
        assert client.get("/api/xelto/runs/abc").status_code == 403


def _gate(app):
    from xelto.middleware import XeltoMultiUserMiddleware

    layer = app.middleware_stack
    while layer is not None and not isinstance(layer, XeltoMultiUserMiddleware):
        layer = getattr(layer, "app", None)
    assert layer is not None
    return layer


@pytest.mark.parametrize("path, expected", [
    ("/system/logs", 403),          # ADMIN route: refused for a user, as for their requests
    ("/api/xelto/workflows", 404),  # never the fork's own endpoints
    ("/api/auth/oidc/login", 404),
    ("/profiles", 200),
])
def test_dispatch_as_takes_the_gate_path(alice, app, path, expected):
    import httpx

    from xelto.identity import Identity

    gate = _gate(app)

    async def call():
        transport = httpx.ASGITransport(app=gate.dispatch_as(Identity(sub="sub-alice")))
        async with httpx.AsyncClient(transport=transport, base_url=gate.public_url) as client:
            return await client.get(path)

    response = asyncio.run(call())
    assert response.status_code == expected
    if expected == 200:
        assert response.json()["sub"] == "sub-alice"
