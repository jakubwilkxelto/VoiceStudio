"""Media steps of server workflow runs: dub, audiobook, mix, export (fork G4)."""
from __future__ import annotations

import asyncio
import json
import subprocess

import pytest
from fastapi import Depends, File, Form, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from api.dependencies import require_consumer
from xelto import resources
from xelto.identity import current_identity
from xelto.workflows import assets as assets_module
from xelto.workflows.assets import ExportStore
from xelto.workflows.compile import WorkflowValidationError, compile_workflow
from xelto.workflows.media import audio_extension, output_name

from .conftest import CSRF, build_app, new_client, sign_in
from .test_workflow_runs import _edge, _step, save, wait

RUN = "/api/xelto/workflows/{}/run"
ASSETS = "/api/xelto/workflow-assets"
WAV = b"RIFF\x24\x00\x00\x00WAVEfmt "
M4B = b"\x00\x00\x00\x20ftypM4B \x00\x00\x02\x00"


def _doc(doc_id, steps, name="Media"):
    edges = [_edge(a["id"], b["id"]) for a, b in zip(steps, steps[1:])]
    return {"id": doc_id, "name": name, "updatedAt": 0, "steps": steps, "connections": edges}


def dub_workflow(doc_id="dub", **dub):
    return _doc(doc_id, [
        _step("a", "audio", media=[]),
        _step("d", "dub", dub={"language": "English", "voiceId": "v1", **dub}),
        _step("e", "export"),
        _step("z", "end"),
    ])


def book_workflow(doc_id="book", fmt="m4b"):
    return _doc(doc_id, [
        _step("a", "start", text="Chapter"),
        _step("b", "audiobook", book={"format": fmt, "language": "Auto"}),
        _step("e", "export"),
        _step("z", "end"),
    ])


# ── compiler

@pytest.mark.parametrize("steps, error", [
    ([("start", {}), ("audiobook", {"book": {"format": "mp3"}}), ("normalize", {})],
     "unsupported"),
    ([("start", {}), ("audiobook", {"book": {"format": "wav"}})], "audiobook"),
    ([("audio", {}), ("dub", {"dub": {"language": "Auto"}})], "dub"),
    ([("audio", {}), ("dub", {"dub": {}})], "dub"),
    ([("audio", {}), ("dub", {"dub": {"language": "English", "quality": "agent"}})], "dub"),
    ([("audio", {}), ("dub", {"dub": {"language": "English", "sourceLang": "?"}})], "dub"),
    ([("start", {}), ("dub", {"dub": {"language": "English"}})], "unsupported"),
    ([("audio", {}), ("mix", {"mix": {"assetId": ""}})], "mix"),
    ([("audio", {}), ("mix", {"mix": {"assetId": "a", "gainDb": 6}})], "mix"),
    ([("start", {}), ("mix", {"mix": {"assetId": "a"}})], "unsupported"),
    ([("start", {}), ("audiobook", {"book": {}}), ("transcribe", {})], "unsupported"),
    ([("start", {}), ("export", {"export": {"name": "x" * 101}})], "export"),
])
def test_media_step_contracts(steps, error):
    built = [_step(str(i), kind, text="Hi", **extra) for i, (kind, extra) in enumerate(steps)]
    with pytest.raises(WorkflowValidationError) as caught:
        compile_workflow(_doc("w", built + [_step("z", "end")]))
    assert caught.value.code == error


def test_a_book_goes_to_an_export_and_audio_through_dub_and_mix():
    plan = compile_workflow(book_workflow())
    assert [s["kind"] for s in plan.steps] == ["start", "audiobook", "export", "end"]
    plan = compile_workflow(_doc("w", [
        _step("a", "audio", media=[]), _step("d", "dub", dub={"language": "German"}),
        _step("m", "mix", mix={"assetId": "bed1", "gainDb": -20, "loop": False}),
        _step("n", "normalize"), _step("t", "transcribe"), _step("e", "export"),
        _step("z", "end")]))
    assert len(plan.steps) == 7


@pytest.mark.parametrize("head, ext", [
    (WAV, "wav"), (b"ID3\x04", "mp3"), (b"\xff\xfb\x90", "mp3"), (M4B, "m4b"),
    (b"\x00\x00\x00\x20ftypM4A ", "m4a"), (b"OggS", "ogg"), (b"????", "wav"),
])
def test_audio_extension_from_the_first_bytes(head, ext):
    assert audio_extension(head) == ext


def test_output_name_matches_the_editor():
    assert output_name('My: "show"', "clip/1", 0, "wav") == "My_ _show_-01-clip_1.wav"
    assert output_name("", "", 9, "txt") == "workflow-10-audio.txt"


def test_export_store_keeps_the_newest_within_the_cap(tmp_path, monkeypatch):
    import sqlite3

    db = tmp_path / "x.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE xelto_workflow_export (sub TEXT, id TEXT, filename TEXT, "
                 "size INTEGER, created_at REAL, PRIMARY KEY (sub, id))")
    conn.commit()
    conn.close()
    monkeypatch.setattr(assets_module, "MAX_EXPORTS", 2)
    store = ExportStore(lambda: str(db), lambda: tmp_path / "files")
    assert store.put("alice", "e1", "a.wav", b"1") == []
    assert store.put("bob", "e9", "b.wav", b"9") == []
    assert store.put("alice", "e2", "b.wav", b"2") == []
    assert store.put("alice", "e3", "c.wav", b"3") == ["e1"]
    assert store.path("alice", "e1") is None
    assert store.path("alice", "e3").read_bytes() == b"3"
    assert store.path("bob", "e3") is None
    assert store.path("bob", "e9") is not None


# ── runs through the gate

@pytest.fixture
def calls():
    return []


@pytest.fixture
def app(multiuser_env, db_path, idp, calls, tmp_path, monkeypatch):
    from xelto import install

    outputs = tmp_path / "outputs"
    outputs.mkdir()
    # The gate lets the owner fetch /audio/<output> only once it saw that file
    # written during their render (xelto.resources.ResponseTap).
    monkeypatch.setattr("core.config.OUTPUTS_DIR", str(outputs))

    app = build_app()
    app.state.batch_status = "done"
    app.state.book_events = None
    jobs = resources.BatchJobs()

    def who():
        identity = current_identity.get()
        return identity.sub if identity else None

    @app.post("/batch/enqueue", dependencies=[Depends(require_consumer)])
    async def enqueue(video: UploadFile = File(...), langs: str = Form("es"),
                      voice_id: str = Form(None), preserve_bg: bool = Form(True),
                      translation_provider: str = Form(None),
                      xelto_options: str = Form(None)):
        job_id = f"job{len(jobs) + 1}"
        jobs[job_id] = {"id": job_id, "status": "queued"}
        calls.append(("enqueue", who(), video.filename, await video.read(), langs, voice_id,
                      preserve_bg, translation_provider))
        app.state.batch_options = xelto_options
        return {"job_id": job_id, "status": "queued"}

    @app.get("/batch/jobs/{job_id}", dependencies=[Depends(require_consumer)])
    def job(job_id: str):
        status = app.state.batch_status
        return {"id": job_id, "status": status,
                "error": "ASR failed" if status == "failed" else None}

    @app.get("/batch/download/{job_id}/{lang}", dependencies=[Depends(require_consumer)])
    def download(job_id: str, lang: str):
        calls.append(("download", who(), job_id, lang))
        return Response(WAV + b"dubbed", media_type="audio/wav")

    @app.post("/batch/jobs/{job_id}/cancel", dependencies=[Depends(require_consumer)])
    def cancel(job_id: str):
        calls.append(("cancel", who(), job_id))
        return {"cancelled": True}

    @app.delete("/batch/jobs/{job_id}", dependencies=[Depends(require_consumer)])
    def delete(job_id: str):
        calls.append(("delete", who(), job_id))
        return {"deleted": True}

    @app.post("/audiobook/import", dependencies=[Depends(require_consumer)])
    async def book_import(file: UploadFile = File(...)):
        calls.append(("import", who(), file.filename))
        return {"text": "# One\n" + (await file.read()).decode(), "chapters": 1}

    @app.post("/audiobook", dependencies=[Depends(require_consumer)])
    async def book(request: Request):
        body = await request.json()
        calls.append(("audiobook", who(), body))
        events = app.state.book_events or [
            {"type": "progress"},
            {"type": "done", "output": "book_1.m4b", "failed_chapters": []},
        ]

        (outputs / "book_1.m4b").write_bytes(M4B + b"book")

        async def stream():
            for event in events:
                yield f"data: {json.dumps(event)}\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream")

    # Upstream serves renders from a static mount (main.py), not a route.
    app.mount("/audio", StaticFiles(directory=str(outputs)), name="audio")

    @app.post("/export/record", dependencies=[Depends(require_consumer)])
    async def record(request: Request):
        body = await request.json()
        export_id = f"ex{sum(1 for c in calls if c[0] == 'record') + 1}"
        calls.append(("record", who(), body))
        return {"success": True, "id": export_id}

    install(app, oidc_transport=idp.transport)
    return app


@pytest.fixture
def alice(app, idp):
    with new_client(app) as client:
        sign_in(client, idp, idp.alice)
        yield client


def _named(calls, name):
    return [c for c in calls if c[0] == name]


def test_dub_step_runs_the_batch_queue_and_exports(alice, calls, monkeypatch):
    monkeypatch.setattr("xelto.workflows.media.DUB_POLL_S", 0.01)
    save(alice, dub_workflow())
    res = alice.post(RUN.format("dub"), files={"audio": ("talk.wav", WAV + b"talk")},
                     headers=CSRF)
    assert res.status_code == 202, res.text
    run = wait(alice, f"/api/xelto/runs/{res.json()['run_id']}")
    assert run["status"] == "done", run
    enqueue = _named(calls, "enqueue")[0]
    assert enqueue[1:] == ("sub-alice", "talk.wav", WAV + b"talk", "en", "v1", False, None)
    assert _named(calls, "delete") and not _named(calls, "cancel")
    out = alice.get(run["items"][0]["output"]["url"])
    assert out.content == WAV + b"dubbed" and out.headers["content-type"] == "audio/wav"
    record = _named(calls, "record")[0][2]
    assert record == {"filename": "Media-01-talk.wav",
                      "destination_path": "workflow://Media-01-talk.wav", "mode": "audio"}
    download = alice.get("/api/xelto/exports/ex1")
    assert download.status_code == 200 and download.content == WAV + b"dubbed"
    assert "Media-01-talk.wav" in download.headers["content-disposition"]


def test_dub_step_passes_the_spoken_language_and_quality(alice, calls, app, monkeypatch):
    monkeypatch.setattr("xelto.workflows.media.DUB_POLL_S", 0.01)
    save(alice, dub_workflow(sourceLang="pl", quality="autofit"))
    res = alice.post(RUN.format("dub"), files={"audio": ("talk.wav", WAV)}, headers=CSRF)
    assert wait(alice, f"/api/xelto/runs/{res.json()['run_id']}")["status"] == "done"
    assert json.loads(app.state.batch_options) == {"source_lang": "pl", "quality": "autofit"}


def test_a_failed_batch_job_fails_the_clip(alice, calls, app, monkeypatch):
    monkeypatch.setattr("xelto.workflows.media.DUB_POLL_S", 0.01)
    app.state.batch_status = "failed"
    save(alice, dub_workflow())
    res = alice.post(RUN.format("dub"), files={"audio": ("talk.wav", WAV)}, headers=CSRF)
    run = wait(alice, f"/api/xelto/runs/{res.json()['run_id']}")
    assert run["status"] == "failed" and run["items"][0]["error"] == "ASR failed"
    assert _named(calls, "delete") and not _named(calls, "record")


def test_cancelling_a_run_cancels_its_batch_job(alice, calls, app, monkeypatch):
    monkeypatch.setattr("xelto.workflows.media.DUB_POLL_S", 0.01)
    app.state.batch_status = "running"
    save(alice, dub_workflow())
    run_id = alice.post(RUN.format("dub"), files={"audio": ("talk.wav", WAV)},
                        headers=CSRF).json()["run_id"]
    wait(alice, f"/api/xelto/runs/{run_id}", until=("running",))
    for _ in range(200):
        if _named(calls, "enqueue"):
            break
        asyncio.run(asyncio.sleep(0.01))
    assert alice.post(f"/api/xelto/runs/{run_id}/cancel", headers=CSRF).json()["cancelled"]
    run = wait(alice, f"/api/xelto/runs/{run_id}")
    assert run["status"] == "cancelled"
    for _ in range(200):
        if _named(calls, "delete"):
            break
        asyncio.run(asyncio.sleep(0.01))
    assert _named(calls, "cancel") and _named(calls, "delete")


def test_document_input_becomes_a_book(alice, calls):
    save(alice, book_workflow())
    res = alice.post(RUN.format("book"), files={"document": ("novel.epub", b"Once upon")},
                     headers=CSRF)
    assert res.status_code == 202, res.text
    run = wait(alice, f"/api/xelto/runs/{res.json()['run_id']}")
    assert run["status"] == "done", run
    assert run["items"][0]["name"] == "novel"
    assert _named(calls, "import")[0][2] == "novel.epub"
    body = _named(calls, "audiobook")[0][2]
    assert body == {"text": "# One\nOnce upon", "format": "m4b", "language": None,
                    "default_voice": None}
    out = alice.get(run["items"][0]["output"]["url"])
    assert out.headers["content-type"] == "audio/mp4" and out.content.startswith(M4B)
    assert _named(calls, "record")[0][2]["filename"] == "Media-01-novel.m4b"


@pytest.mark.parametrize("events, error", [
    ([{"type": "error", "error": "engine missing"}], "engine missing"),
    ([{"type": "done", "output": "b.mp3", "failed_chapters": [2]}], "workflowRun.incomplete"),
    ([{"type": "progress"}], "workflowRun.incomplete"),
])
def test_an_incomplete_book_fails_the_clip(alice, app, events, error):
    app.state.book_events = events
    save(alice, book_workflow())
    res = alice.post(RUN.format("book"), json={"text": "Story"}, headers=CSRF)
    run = wait(alice, f"/api/xelto/runs/{res.json()['run_id']}")
    assert run["status"] == "failed" and run["items"][0]["error"] == error


def test_long_text_is_allowed_only_for_books(alice):
    save(alice, book_workflow(), _doc("speak", [
        _step("a", "start"), _step("s", "speak", voiceId="v1"), _step("z", "end")]))
    long_text = "word " * 5000
    assert alice.post(RUN.format("book"), json={"text": long_text},
                      headers=CSRF).status_code == 202
    res = alice.post(RUN.format("speak"), json={"text": long_text}, headers=CSRF)
    assert res.status_code == 422 and res.json()["code"] == "scripts"


@pytest.mark.parametrize("files, code", [
    ({"document": ("book.docx", b"x")}, "document"),
    ({"document": ("book.epub", b"x"), "text": (None, "also text")}, "document"),
])
def test_bad_document_input_is_refused(alice, files, code):
    save(alice, book_workflow())
    res = alice.post(RUN.format("book"), files=files, headers=CSRF)
    assert res.status_code == 422 and res.json()["code"] == code


def test_documents_need_a_workflow_that_starts_from_text(alice):
    save(alice, dub_workflow())
    res = alice.post(RUN.format("dub"), files={"document": ("book.epub", b"x")}, headers=CSRF)
    assert res.status_code == 422 and res.json()["code"] == "document"


# ── mix and background files

def _ffmpeg():
    from services.ffmpeg_utils import find_ffmpeg

    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        pytest.skip("ffmpeg not available")
    return ffmpeg


def _tone(ffmpeg, path, seconds, freq):
    subprocess.run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                    f"sine=frequency={freq}:duration={seconds}", str(path)],
                   check=True, timeout=60)
    return path.read_bytes()


def test_mix_lays_speech_over_the_owners_bed(alice, app, idp, calls, tmp_path, monkeypatch):
    ffmpeg = _ffmpeg()
    voice = _tone(ffmpeg, tmp_path / "voice.wav", 1.0, 440)
    bed = _tone(ffmpeg, tmp_path / "bed.mp3", 0.3, 110)
    uploaded = alice.post(ASSETS, files={"file": ("music.mp3", bed)}, headers=CSRF)
    assert uploaded.status_code == 201, uploaded.text
    asset = uploaded.json()
    assert alice.get(ASSETS).json()["assets"][0]["name"] == "music.mp3"
    save(alice, _doc("mix", [
        _step("a", "audio", media=[]),
        _step("m", "mix", mix={"assetId": asset["id"], "gainDb": -12, "loop": True}),
        _step("z", "end")]))
    res = alice.post(RUN.format("mix"), files={"audio": ("voice.wav", voice)}, headers=CSRF)
    assert res.status_code == 202, res.text
    run = wait(alice, f"/api/xelto/runs/{res.json()['run_id']}", timeout=60)
    assert run["status"] == "done", run
    mixed = alice.get(run["items"][0]["output"]["url"]).content
    assert mixed[:4] == b"RIFF" and mixed != voice

    with new_client(app) as bob:
        sign_in(bob, idp, idp.bob)
        assert bob.get(ASSETS).json()["assets"] == []
        assert bob.delete(f"{ASSETS}/{asset['id']}", headers=CSRF).status_code == 204
    assert alice.get(ASSETS).json()["assets"]  # bob's delete touched nothing of alice's
    assert alice.delete(f"{ASSETS}/{asset['id']}", headers=CSRF).status_code == 204
    res = alice.post(RUN.format("mix"), files={"audio": ("voice.wav", voice)}, headers=CSRF)
    assert res.status_code == 422 and res.json()["code"] == "mix"


def test_a_bed_must_be_audio(alice):
    res = alice.post(ASSETS, files={"file": ("notes.txt", b"just text")}, headers=CSRF)
    assert res.status_code == 415


def test_exports_are_the_owners_alone(alice, app, idp, calls, monkeypatch):
    monkeypatch.setattr("xelto.workflows.media.DUB_POLL_S", 0.01)
    save(alice, dub_workflow())
    res = alice.post(RUN.format("dub"), files={"audio": ("talk.wav", WAV)}, headers=CSRF)
    assert wait(alice, f"/api/xelto/runs/{res.json()['run_id']}")["status"] == "done"
    with new_client(app) as bob:
        sign_in(bob, idp, idp.bob)
        assert bob.get("/api/xelto/exports/ex1").status_code == 404
    assert alice.get("/api/xelto/exports/nope").status_code == 404
