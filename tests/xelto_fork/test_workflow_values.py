"""Step values, partial runs and parallel branches of server workflows (fork G6.1, G6.3)."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

from xelto.workflows import values
from xelto.workflows.compile import WorkflowValidationError, compile_workflow

from .conftest import CSRF, fork_db, new_client, sign_in
from .test_workflow_runs import (  # noqa: F401 - fixtures used by name
    RUN,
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


def languages(doc_id="w1", **english):
    """Text translated to two languages at once; the English one is also spoken."""
    return {"id": doc_id, "name": "Languages", "updatedAt": 0,
            "steps": [_step("a", "start", text="Hi"),
                      _step("e", "translate", sourceLanguage="Polish", language="English"),
                      _step("s", "speak", voiceId="v1", **english),
                      _step("c", "translate", sourceLanguage="Polish", language="Czech",
                            title="Czech text"),
                      _step("z", "end")],
            "connections": [_edge("a", "e"), _edge("a", "c"), _edge("e", "s"), _edge("s", "z"),
                            _edge("c", "z")]}


def run(client, doc_id="w1", **body):
    res = client.post(f"/api/xelto/workflows/{doc_id}/run", json=body, headers=CSRF)
    assert res.status_code == 202, res.text
    return wait(client, f"/api/xelto/runs/{res.json()['run_id']}")


def names(calls):
    return [call[0] for call in calls]


# ── values

def test_every_step_keeps_its_value_for_the_owner(alice, calls):
    save(alice, speech_workflow(text="One"))
    done = run(alice)
    steps = done["items"][0]["steps"]
    assert {k: v["state"] for k, v in steps.items()} == {"a": "done", "b": "done", "c": "done"}
    assert steps["a"]["value"]["text"] == "One" and "file" not in steps["a"]["value"]
    audio = alice.get(steps["b"]["value"]["url"])
    assert audio.content == b"speech:One" and audio.headers["content-type"] == "audio/wav"
    assert done["document"]["steps"][1]["voiceId"] == "v1" and done["values_kept"] is True
    # Lists stay small: no values there.
    assert "steps" not in alice.get("/api/xelto/runs").json()["runs"][0]["items"][0]


def test_a_long_text_is_previewed_and_served_whole(alice):
    text = "word " * 1000
    save(alice, speech_workflow(text=text))
    value = run(alice)["items"][0]["steps"]["a"]["value"]
    assert len(value["text"]) == values.PREVIEW_CHARS and value["chars"] == len(text.strip())
    assert alice.get(value["url"]).text == text.strip()


def test_only_what_changed_is_done_again(alice, calls):
    save(alice, speech_workflow(text="One"))
    run(alice)
    calls.clear()
    again = run(alice, mode="changed")
    assert calls == [] and again["status"] == "done"
    assert again["items"][0]["steps"]["b"]["reused"] is True
    assert alice.get(again["items"][0]["output"]["url"]).content == b"norm:speech:One"

    louder = speech_workflow(text="One")
    louder["steps"][2]["targetDb"] = -6
    louder["steps"][1].update(title="Reader", position={"x": 9, "y": 9})  # looks only
    save(alice, louder)
    run(alice, mode="changed")
    assert names(calls) == ["normalize"]


def test_defaults_the_editor_writes_on_loading_change_nothing():
    bare = {"id": "s", "kind": "speak", "voiceId": "v", "dub": {"language": "English"}}
    loaded = {**bare, "language": "Auto", "speed": 1, "provider": "argos", "match": "contains",
              "media": [], "scripts": [], "targetDb": -2, "text": "",
              "dub": {"language": "English", "voiceId": None, "preserveBackground": False}}
    assert values.settings(bare) == values.settings(loaded)
    assert values.settings({**bare, "speed": 1.2}) != values.settings(bare)


def test_a_full_run_does_everything_again(alice, calls):
    save(alice, speech_workflow(text="One"))
    run(alice)
    calls.clear()
    run(alice)
    assert names(calls) == ["generate", "normalize"]


def test_another_engine_or_voice_recording_makes_the_speech_again(alice, calls, monkeypatch):
    state = {"engine": "omnivoice", "voice": "take 1"}
    monkeypatch.setattr("xelto.dub_engine.dub_engine_key", lambda: state["engine"])
    monkeypatch.setattr(values, "_voice_version", lambda _id: state["voice"])
    save(alice, speech_workflow(text="One"))
    run(alice, mode="changed")
    for change in ({"engine": "cosyvoice"}, {"voice": "take 2"}):
        calls.clear()
        state.update(change)
        run(alice, mode="changed")
        assert names(calls) == ["generate"], change  # the same audio, so nothing after it
    calls.clear()
    run(alice, mode="changed")
    assert calls == []


def test_steps_that_act_outside_are_done_by_every_full_run():
    step = {"id": "h", "kind": "http"}
    assert not values.StepValues(Path("."), "changed").reusable(step)
    assert values.StepValues(Path("."), "step", "x", frozenset({"x"})).reusable(step)
    assert not values.StepValues(Path("."), "step", "h", frozenset({"h"})).reusable(step)
    assert values.StepValues(Path("."), "changed").reusable({"id": "s", "kind": "speak"})
    assert not values.StepValues(Path("."), "all").reusable({"id": "s", "kind": "speak"})


def test_old_values_are_cleared_but_results_stay(tmp_path, monkeypatch):
    def make(run_id, doc, size, status="done"):
        folder = tmp_path / run_id / values.STEPS_DIR
        folder.mkdir(parents=True)
        (folder / "v.wav").write_bytes(b"x" * size)
        (tmp_path / run_id / "01.wav").write_bytes(b"result")
        return SimpleNamespace(id=run_id, doc_id=doc, status=status)

    monkeypatch.setattr(values, "MAX_VALUE_BYTES", 1000)
    runs = [make("live", "w", 10, "running"), *(make(f"w{i}", "w", 10) for i in range(6)),
            make("big", "big", 2000), make("big-old", "big", 10)]
    assert values.prune_values(runs, lambda run_id: tmp_path / run_id) == 3
    kept = {p.parent.name for p in tmp_path.glob("*/steps")}
    assert kept == {"live", "w0", "w1", "w2", "w3", "big"}
    assert len(list(tmp_path.glob("*/01.wav"))) == len(runs)


# ── parts of a workflow

def test_one_step_runs_in_an_unfinished_workflow(alice, calls):
    draft = speech_workflow(text="One")
    draft["steps"].append(_step("loose", "speak"))  # not connected, no voice
    draft["connections"] = draft["connections"][:1]  # nothing after the first step
    save(alice, draft)
    assert alice.post(RUN, json={}, headers=CSRF).status_code == 422
    done = run(alice, mode="step", step="b")
    assert done["status"] == "done" and (done["mode"], done["target"]) == ("step", "b")
    assert set(done["items"][0]["steps"]) == {"a", "b"}
    assert names(calls) == ["generate"]
    # Asked for again, it is done again: that is how another take is made.
    run(alice, mode="step", step="b")
    assert names(calls) == ["generate", "generate"]


def test_a_step_takes_what_is_already_done_before_it(alice, calls):
    save(alice, speech_workflow(text="One"))
    run(alice)
    calls.clear()
    run(alice, mode="step", step="c")
    assert names(calls) == ["normalize"]


def test_run_from_a_step_redoes_it_and_everything_after(alice, calls):
    save(alice, languages())
    run(alice)
    calls.clear()
    done = run(alice, mode="from", step="e")
    assert names(calls) == ["translate", "generate"]
    assert done["items"][0]["steps"]["c"]["reused"] is True


@pytest.mark.parametrize("body, status", [
    ({"mode": "step"}, 422), ({"mode": "step", "step": "nope"}, 422),
    ({"mode": "step", "step": "a"}, 422), ({"mode": "step", "step": "z"}, 422),
    ({"mode": "from", "step": "nope"}, 422), ({"mode": "sideways"}, 422),
    ({"mode": "all", "step": "b"}, 422), ({"step": 3, "mode": "step"}, 422),
    ({"base_run": "nope"}, 409),
])
def test_impossible_requests_are_refused(alice, body, status):
    save(alice, speech_workflow(text="One"))
    assert alice.post(RUN, json=body, headers=CSRF).status_code == status


def test_a_step_behind_a_condition_is_skipped_when_the_clip_goes_the_other_way(alice, calls):
    doc = {"id": "w1", "name": "C", "updatedAt": 0,
           "steps": [_step("a", "start", text="yes please\n---\nno"),
                     _step("q", "condition", text="yes"), _step("s", "speak", voiceId="v"),
                     _step("z", "end")],
           "connections": [_edge("a", "q"), {**_edge("q", "s"), "sourceHandle": "yes"},
                           {**_edge("q", "z"), "sourceHandle": "no"}, _edge("s", "z")]}
    save(alice, doc)
    done = run(alice, mode="step", step="s")
    assert done["status"] == "done"
    assert ["s" in item["steps"] for item in done["items"]] == [True, False]
    assert done["items"][1]["steps"]["q"]["branch"] == "no"
    assert len(calls) == 1


def test_uploaded_recordings_are_used_again_without_sending_them(alice, calls):
    save(alice, audio_workflow())
    res = alice.post("/api/xelto/workflows/w2/run", headers=CSRF, data={"mode": "changed"},
                     files=[("audio", ("intro.wav", b"one", "audio/wav")),
                            ("audio", ("outro.wav", b"two", "audio/wav"))])
    first = wait(alice, f"/api/xelto/runs/{res.json()['run_id']}")
    calls.clear()
    again = run(alice, "w2", mode="step", step="r", base_run=first["id"])
    assert [i["name"] for i in again["items"]] == ["intro", "outro"]
    assert names(calls) == ["translate", "translate"]  # the transcripts were there already


def test_input_stays_usable_after_a_run_that_stopped_early(alice):
    bad = speech_workflow(text="One\n---\nTwo", voice="v1")
    bad["steps"][2] = _step("c", "http", http={"method": "POST", "url": "https://x.test"})
    bad["connections"] = [_edge("a", "c"), _edge("c", "b"), _edge("b", "z")]
    save(alice, bad)
    failed = run(alice)
    assert failed["status"] == "failed" and failed["items"][1]["state"] == "ready"
    save(alice, speech_workflow(text="Other"))
    again = run(alice, base_run=failed["id"])
    assert [i["steps"]["a"]["value"]["text"] for i in again["items"]] == ["One", "Two"]


# ── parallel branches

def test_parallel_branches_give_one_clip_several_results(alice, calls):
    save(alice, languages())
    done = run(alice)
    item = done["items"][0]
    assert names(calls) == ["translate", "generate", "translate"]
    assert [(o["step"], o["kind"], o["title"]) for o in item["outputs"]] == [
        ("s", "audio", ""), ("c", "text", "Czech text")]
    # The first one is where it always was.
    assert item["output"] == {"kind": "audio",
                              "url": f"/api/xelto/runs/{done['id']}/items/0/audio"}
    assert alice.get(item["output"]["url"]).content == alice.get(item["outputs"][0]["url"]).content
    assert alice.get(f"/api/xelto/runs/{done['id']}/items/0/outputs/5").status_code == 404


def test_a_failed_branch_lets_the_others_finish(alice, app, calls):
    doc = languages()
    doc["steps"][1] = _step("e", "http", http={"method": "POST", "url": "https://x.test"})
    doc["steps"][0]["text"] = "Hi\n---\nThere"
    save(alice, doc)
    done = run(alice)
    first, second = done["items"]
    assert done["status"] == "failed" and first["state"] == "failed"
    assert first["step_id"] == "e" and first["error"] == done["error"]
    assert first["steps"]["e"]["state"] == "failed" and first["steps"]["c"]["state"] == "done"
    assert first["output"]["text"].startswith("Olá")
    assert second["state"] == "ready"  # the next clip would only fail the same way


def test_branches_may_not_meet_before_the_end():
    doc = languages()
    doc["connections"] = [_edge("a", "e"), _edge("a", "c"), _edge("e", "s"), _edge("c", "s"),
                          _edge("s", "z")]
    with pytest.raises(WorkflowValidationError) as caught:
        compile_workflow(doc)
    assert caught.value.code == "join"


# ── who sees what

def test_a_webhook_gets_results_but_not_what_was_in_between(app, alice):
    save(alice, languages())
    hook = alice.post("/api/xelto/workflows/w1/hook", headers=CSRF).json()["url"]
    with new_client(app) as caller:
        started = caller.post(hook, json={"mode": "step", "step": "e"}).json()
        seen = wait(caller, started["status_url"])
        assert seen["mode"] == "all" and "document" not in seen  # it cannot ask for a part
        item = seen["items"][0]
        assert "steps" not in item
        assert caller.get(item["outputs"][0]["url"]).content.startswith(b"speech:")
        assert caller.get(f"{started['status_url']}/items/0/steps/e").status_code == 404


def test_another_user_cannot_open_a_step_value(app, idp, alice):
    save(alice, speech_workflow(text="One"))
    done = run(alice)
    url = done["items"][0]["steps"]["b"]["value"]["url"]
    with new_client(app) as bob:
        sign_in(bob, idp, idp.bob)
        assert bob.get(url).status_code == 404
        save(bob, speech_workflow(text="Mine"))
        assert bob.post(RUN, json={"base_run": done["id"]}, headers=CSRF).status_code == 409


def test_runs_from_before_the_migration_still_open(alice, db_path):
    save(alice, speech_workflow(text="One"))
    done = run(alice)
    with sqlite3.connect(fork_db(db_path)) as conn:
        conn.execute("UPDATE xelto_workflow_run SET document=NULL, mode=NULL, target=NULL, "
                     "items=?", ('[{"name": "1", "state": "done", "output": '
                                 '{"kind": "audio", "file": "01.wav"}}]',))
    old = alice.get(f"/api/xelto/runs/{done['id']}").json()
    assert old["items"][0]["steps"] == {} and old["document"] is None
    assert alice.get(old["items"][0]["output"]["url"]).status_code == 200
