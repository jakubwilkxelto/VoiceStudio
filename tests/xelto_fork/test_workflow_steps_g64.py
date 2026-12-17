"""LLM, voice isolator and sound effect steps, LLM translation (fork G6.4)."""
from __future__ import annotations

import asyncio
import json
import wave
from io import BytesIO
from types import SimpleNamespace

import pytest
from fastapi import Depends, File, Form, Request, UploadFile
from fastapi.responses import Response

from api.dependencies import require_consumer
from xelto.workflows import llm_step, readiness, sound
from xelto.workflows.compile import WorkflowValidationError, compile_workflow, text_scripts

from .conftest import CSRF
from .test_workflow_agent import FakeLLM, reply, skill
from .test_workflow_media import _ffmpeg, _tone
from .test_workflow_runs import (  # noqa: F401 - fixtures used by name
    RUN,
    _edge,
    _step,
    alice,
    app,
    calls,
    save,
    wait,
)


def chain(*steps):
    built = [_step(f"s{i}", kind, **extra) for i, (kind, extra) in enumerate(steps)]
    built.append(_step("z", "end"))
    return {"id": "w1", "name": "Steps", "updatedAt": 0, "steps": built,
            "connections": [_edge(a["id"], b["id"]) for a, b in zip(built, built[1:])]}


@pytest.fixture(autouse=True)
def everything_ready(monkeypatch):
    for need in readiness.CHECKS:
        monkeypatch.setitem(readiness.CHECKS, need, lambda: readiness.READY)


@pytest.mark.parametrize("steps, error", [
    ([("start", {"text": "x"}), ("llm", {})], "llm"),
    ([("start", {"text": "x"}), ("llm", {"llm": {"preset": "shout"}})], "llm"),
    ([("start", {"text": "x"}), ("llm", {"llm": {"preset": "custom"}, "text": " "})], "llm"),
    ([("start", {"text": "x"}), ("isolate", {})], "unsupported"),
    ([("audio", {}), ("sfx", {"sfx": {"prompt": ""}})], "sfx"),
    ([("audio", {}), ("sfx", {"sfx": {"prompt": "Bell", "seconds": 90}})], "sfx"),
    ([("audio", {}), ("sfx", {"sfx": {"prompt": "Bell", "place": "inside"}})], "sfx"),
])
def test_unusable_settings_are_refused(steps, error):
    with pytest.raises(WorkflowValidationError) as caught:
        compile_workflow(chain(*steps))
    assert caught.value.code == error


def test_the_note_adds_to_a_preset_or_is_the_whole_instruction():
    note = {"text": "At most three sentences."}
    assert llm_step.instruction({"llm": {"preset": "summarize"}, **note}).endswith(
        "Also:\nAt most three sentences.")
    assert llm_step.instruction({"llm": {"preset": "custom"}, **note}) == note["text"]


def test_llm_step_answers_without_its_thinking():
    llm = FakeLLM(reply("<think>hmm\nlong</think>\nShort."))
    step = {"llm": {"preset": "summarize"}, "text": ""}
    assert asyncio.run(llm_step.run_llm(step, "A long text", client_factory=skill(llm))) == "Short."
    with pytest.raises(Exception, match="llm_too_long"):
        asyncio.run(llm_step.run_llm(step, "x" * (llm_step.MAX_INPUT + 1),
                                     client_factory=skill(llm)))


def test_a_text_for_the_llm_may_be_as_long_as_it_reads():
    text = "x" * 50_000
    plan = compile_workflow(chain(("start", {"text": text}), ("llm", {"llm": {"preset": "narrate"}})))
    assert len(text_scripts(plan, None)) == 1
    with pytest.raises(WorkflowValidationError):
        text_scripts(compile_workflow(chain(("start", {}), ("speak", {"voiceId": "v"}))), text)


def test_llm_then_speech_in_a_run(alice, calls, monkeypatch):
    from services import llm_skills

    monkeypatch.setattr(llm_skills, "resolve_skill_client", lambda _id: skill(FakeLLM(reply("Short.")))())
    save(alice, chain(("start", {"text": "Long"}), ("llm", {"llm": {"preset": "summarize"}}),
                      ("speak", {"voiceId": "v1"})))
    res = alice.post(RUN, json={}, headers=CSRF)
    run = wait(alice, f"/api/xelto/runs/{res.json()['run_id']}")
    assert run["status"] == "done", run
    assert run["items"][0]["steps"]["s1"]["value"]["text"] == "Short."
    assert [c[2] for c in calls if c[0] == "generate"] == ["Short."]


def test_translation_by_llm_takes_the_style_note(alice, app, monkeypatch):
    sent = []
    from xelto.workflows.operations import InProcessOperations

    real = InProcessOperations._request

    async def spy(self, method, url, **kwargs):
        if url == "/dub/translate":
            sent.append(kwargs["json"])
        return await real(self, method, url, **kwargs)

    monkeypatch.setattr(InProcessOperations, "_request", spy)
    for provider in ("openai", "argos"):
        save(alice, chain(("start", {"text": "Hi"}),
                          ("translate", {"sourceLanguage": "Polish", "language": "English",
                                         "provider": provider, "text": "Formal"})))
        res = alice.post(RUN, json={}, headers=CSRF)
        assert wait(alice, f"/api/xelto/runs/{res.json()['run_id']}")["status"] == "done"
    assert sent[0]["provider"] == "openai" and sent[0]["translation_instructions"] == "Formal"
    assert sent[1]["provider"] == "argos" and "translation_instructions" not in sent[1]


def _seconds(data: bytes) -> float:
    with wave.open(BytesIO(data)) as audio:
        return audio.getnframes() / audio.getframerate()


@pytest.mark.parametrize("place, expected", [("before", 1.8), ("after", 1.8), ("under", 1.0)])
def test_an_effect_goes_before_after_or_under_the_speech(tmp_path, place, expected):
    ffmpeg = _ffmpeg()
    voice = _tone(ffmpeg, tmp_path / "voice.wav", 1.0, 440)
    effect = _tone(ffmpeg, tmp_path / "effect.wav", 0.5, 110)
    assert _seconds(sound.place_effect(voice, effect, place, -6)) == pytest.approx(expected, abs=0.05)


def test_isolator_and_effect_in_a_run(alice, app, calls, tmp_path, monkeypatch):
    joined = []
    monkeypatch.setattr(sound, "place_effect",
                        lambda *args: joined.append(args) or b"RIFFjoined")
    # Routes go before the test app's catch-alls, like upstream's.
    from fastapi import APIRouter

    router = APIRouter()

    @router.post("/audio-isolation", dependencies=[Depends(require_consumer)])
    async def isolate(audio: UploadFile = File(...), format: str = Form("")):
        calls.append(("isolate", audio.filename, format))
        return Response(b"RIFFvoice", media_type="audio/wav")

    @router.post("/api/sfx/generate", dependencies=[Depends(require_consumer)])
    async def effect(request: Request):
        calls.append(("sfx", await request.json()))
        return {"audio_url": "/audio/effect.wav"}

    from xelto.workflows.operations import InProcessOperations

    real = InProcessOperations._request

    async def answer(self, method, url, **kwargs):
        if url == "/audio/effect.wav":
            return SimpleNamespace(content=b"RIFFeffect")
        return await real(self, method, url, **kwargs)

    monkeypatch.setattr(InProcessOperations, "_request", answer)
    app.router.routes[:] = [*router.routes, *(r for r in app.router.routes
                                              if getattr(r, "path", "") != "/audio-isolation")]
    save(alice, chain(("audio", {"media": []}), ("isolate", {}),
                      ("sfx", {"sfx": {"prompt": " Bell ", "seconds": 2, "place": "after"}})))
    res = alice.post(RUN, files={"audio": ("talk.mp3", b"ID3talk")}, headers=CSRF)
    assert res.status_code == 202, res.text
    run = wait(alice, f"/api/xelto/runs/{res.json()['run_id']}")
    assert run["status"] == "done", run
    assert calls == [("isolate", "clip.mp3", "wav"), ("sfx", {"prompt": "Bell", "duration": 2.0})]
    assert joined == [(b"RIFFvoice", b"RIFFeffect", "after", -6.0)]


def test_a_step_the_server_cannot_do_is_said_before_the_run(alice, calls, monkeypatch):
    monkeypatch.setitem(readiness.CHECKS, "llm", lambda: {"ready": False, "reason": "no_provider"})
    save(alice, chain(("start", {"text": "x"}), ("speak", {"voiceId": "v"}), ("transcribe", {}),
                      ("llm", {"llm": {"preset": "correct"}})))
    res = alice.post(RUN, json={}, headers=CSRF)
    assert res.status_code == 422 and res.json()["code"] == "unready_llm"
    assert calls == [] and alice.get("/api/xelto/runs").json()["runs"] == []
    seen = alice.get("/api/xelto/step-readiness").json()
    assert seen["llm"] == {"ready": False, "reason": "no_provider"} and seen["sfx"]["ready"]
    # A step before it can still be tried on its own.
    assert alice.post(RUN, json={"mode": "step", "step": "s1"}, headers=CSRF).status_code == 202


def test_a_broken_check_does_not_block_a_step(monkeypatch):
    def broken():
        raise RuntimeError("no")

    monkeypatch.setitem(readiness.CHECKS, "sfx", broken)
    assert readiness.check("sfx")["ready"] is True
    assert json.dumps(readiness.check("sfx"))
