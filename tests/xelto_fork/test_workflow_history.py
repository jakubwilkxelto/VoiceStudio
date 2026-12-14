"""The run history of server workflows (fork G5.3)."""
from __future__ import annotations

from .conftest import CSRF, new_client, sign_in
from .test_workflow_runs import (  # noqa: F401 - fixtures used by name
    RUN,
    alice,
    app,
    calls,
    save,
    speech_workflow,
    wait,
)

HISTORY = "/api/xelto/runs"


def _run(client, body=None, url=RUN, headers=CSRF):
    res = client.post(url, json=body or {}, headers=headers)
    assert res.status_code == 202, res.text
    return wait(client, f"{HISTORY}/{res.json()['run_id']}")


def test_history_lists_every_workflow_newest_first(alice):
    save(alice, speech_workflow("w1", text="One"), speech_workflow("w9", text="Nine"))
    first = _run(alice)
    second = _run(alice, url="/api/xelto/workflows/w9/run")
    runs = alice.get(HISTORY).json()["runs"]
    assert [r["id"] for r in runs] == [second["id"], first["id"]]
    assert runs[0]["workflow_name"] == "Speech" and runs[0]["trigger"] == "editor"
    assert [r["id"] for r in alice.get(HISTORY, params={"workflow": "w1"}).json()["runs"]] \
        == [first["id"]]
    assert alice.get(HISTORY, params={"status": "failed"}).json()["runs"] == []
    assert alice.get(HISTORY, params={"status": "nope"}).status_code == 422


def test_history_pages_with_a_cursor(alice):
    save(alice, speech_workflow(text="One"))
    ids = [_run(alice)["id"] for _ in range(3)]
    page = alice.get(HISTORY, params={"limit": 2}).json()
    assert [r["id"] for r in page["runs"]] == ids[:0:-1]
    rest = alice.get(HISTORY, params={"limit": 2, "before": page["next"]}).json()
    assert [r["id"] for r in rest["runs"]] == [ids[0]] and rest["next"] is None


def test_each_clip_keeps_a_timed_trace_of_its_steps(alice):
    save(alice, speech_workflow())
    run = _run(alice)
    item = run["items"][0]
    assert [e["step"] for e in item["trace"]] == ["b", "c"]
    assert all(e["state"] == "done" and e["ms"] >= 0 for e in item["trace"])
    assert item["finished"] >= item["started"]


def test_a_failed_step_is_marked_in_the_trace(alice, app):
    from fastapi.responses import JSONResponse

    save(alice, speech_workflow(voice="v1"))
    app.router.routes = [r for r in app.router.routes
                         if getattr(r, "path", "") != "/tools/normalize-speech"]

    @app.post("/tools/normalize-speech")
    def broken():
        return JSONResponse({"detail": "normalizer exploded"}, status_code=500)

    run = _run(alice)
    trace = run["items"][0]["trace"]
    assert run["status"] == "failed"
    assert [(e["step"], e["state"]) for e in trace] == [("b", "done"), ("c", "failed")]


def test_a_webhook_run_is_marked_as_such(alice):
    save(alice, speech_workflow())
    hook = alice.post("/api/xelto/workflows/w1/hook", headers=CSRF).json()
    # The token in the path is the webhook's only credential; the cookie plays no part.
    res = alice.post(hook["url"], json={})
    assert res.status_code == 202
    wait(alice, res.json()["status_url"])
    assert [r["trigger"] for r in alice.get(HISTORY).json()["runs"]] == ["webhook"]


def test_a_bearer_token_run_is_marked_as_api(app, idp):
    # One client per test: the run queue lives on the event loop that started it.
    token = idp.access_token(idp.alice)
    with new_client(app, headers={"authorization": f"Bearer {token}"}) as api:
        assert api.put("/api/xelto/workflows", json={
            "library": {"documents": [speech_workflow()]}, "base_revision": 0},
        ).status_code == 200
        assert _run(api, headers={})["trigger"] == "api"
        assert [r["trigger"] for r in api.get(HISTORY).json()["runs"]] == ["api"]


def test_history_is_the_owners_alone(app, idp, alice):
    save(alice, speech_workflow())
    run = _run(alice)
    with new_client(app) as bob:
        sign_in(bob, idp, idp.bob)
        assert bob.get(HISTORY).json()["runs"] == []
        assert bob.delete(f"{HISTORY}/{run['id']}", headers=CSRF).status_code == 404
    assert alice.get(f"{HISTORY}/{run['id']}").status_code == 200


def test_deleting_a_run_removes_its_files_but_not_a_live_one(app, alice):
    save(alice, speech_workflow(text="One"))
    run = _run(alice)
    audio = alice.get(run["items"][0]["output"]["url"])
    assert audio.status_code == 200
    assert alice.delete(f"{HISTORY}/{run['id']}", headers=CSRF).status_code == 204
    assert alice.get(f"{HISTORY}/{run['id']}").status_code == 404
    assert alice.get(run["items"][0]["output"]["url"]).status_code == 404

    app.state.slow = 5
    live = alice.post(RUN, json={}, headers=CSRF).json()["run_id"]
    assert alice.delete(f"{HISTORY}/{live}", headers=CSRF).status_code == 409
    alice.post(f"{HISTORY}/{live}/cancel", headers=CSRF)
