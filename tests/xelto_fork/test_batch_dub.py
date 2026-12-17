"""Batch dubbing on par with the Dubbing editor (fork B5, xelto/batch_dub.py)."""
from __future__ import annotations

import asyncio
import json
import math

import numpy as np
import pytest
import soundfile as sf
import torch
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from test_dub_batch_engine_selection import (  # noqa: F401 - fixtures used by name
    batch_job_env,
    fake_registry,
    no_omnivoice_model_manager,
)
from xelto import batch_dub
from xelto.policy import Owner, RouteClass, classify, path_owner

RATE = 16000


# ── spoken language ────────────────────────────────────────────────────────

class Recognizer:
    """Hears English in the first ``intro`` seconds, Polish after them."""
    id = "faster-whisper"

    def __init__(self, intro: float):
        self.intro = intro
        self.calls: list[tuple[float, str | None]] = []

    def transcribe(self, audio_path, *, word_timestamps=True, language=None):
        info = sf.info(audio_path)
        first = float(sf.read(audio_path, frames=1)[0])  # the file encodes its own position
        start = first * 1000
        self.calls.append((info.duration, language))
        heard = language or ("en" if start < self.intro else "pl")
        return {"chunks": [{"text": "x", "timestamp": (0.0, info.duration)}], "segments": [],
                "language": heard, "language_probability": 0.95}


def _recording(path, seconds: int) -> str:
    """Each second's samples hold that second / 1000, so a slice knows where it starts."""
    seconds_index = np.repeat(np.arange(seconds), RATE)
    sf.write(str(path), (seconds_index / 1000).astype("float32"), RATE, subtype="FLOAT")
    return str(path)


def test_an_english_intro_does_not_label_a_polish_recording(tmp_path):
    audio = _recording(tmp_path / "audio.wav", 300)
    asr, job = Recognizer(intro=30), {"langs": ["en"]}
    result = batch_dub.transcribe(asr, audio, 300.0, job)
    assert result["language"] == "pl"
    assert asr.calls[-1] == (300.0, "pl")  # the whole file once, in the voted language
    assert [call for call in asr.calls if call[0] > batch_dub.PROBE_S] == [(300.0, "pl")]
    assert job["transcript_language"] == "pl" and not job["xelto_language_uncertain"]
    batch_dub.check_source_language(job, "pl")
    assert not (tmp_path / "language-probe.wav").exists()


def test_the_chosen_language_skips_detection(tmp_path):
    audio = _recording(tmp_path / "audio.wav", 120)
    asr = Recognizer(intro=1000)
    job = {"langs": ["pl"], batch_dub.KEY: {"source_lang": "pl"}}
    assert batch_dub.transcribe(asr, audio, 120.0, job)["language"] == "pl"
    assert asr.calls == [(120.0, "pl")]
    batch_dub.check_source_language(job, "pl")  # the user's choice is never a guess


def test_a_short_clip_is_transcribed_once(tmp_path):
    audio = _recording(tmp_path / "audio.wav", 20)
    asr = Recognizer(intro=0)
    assert batch_dub.transcribe(asr, audio, 20.0, {"langs": ["en"]})["language"] == "pl"
    assert asr.calls == [(20.0, None)]


def test_a_recognizer_without_a_language_option_still_gets_the_voted_label(tmp_path):
    class Fixed(Recognizer):
        def transcribe(self, audio_path, *, word_timestamps=True):
            return super().transcribe(audio_path, word_timestamps=word_timestamps)

    audio = _recording(tmp_path / "audio.wav", 300)
    assert batch_dub.transcribe(Fixed(intro=30), audio, 300.0, {"langs": ["en"]})["language"] == "pl"


def test_failing_samples_fall_back_to_the_whole_file(tmp_path):
    audio = _recording(tmp_path / "audio.wav", 300)

    class Fragile(Recognizer):
        def transcribe(self, audio_path, **kw):
            if "probe" in audio_path:
                raise RuntimeError("no")
            return super().transcribe(audio_path, **kw)

    assert batch_dub.transcribe(Fragile(intro=0), audio, 300.0, {"langs": ["en"]})["language"] == "pl"


def test_a_guess_equal_to_the_target_stops_the_job():
    job = {"langs": ["en-US", "cs"], "xelto_language_uncertain": True}
    with pytest.raises(batch_dub.SourceLanguageUncertain, match="Choose the spoken"):
        batch_dub.check_source_language(job, "en")
    assert job["setup_required"] == {"kind": "source_language", "detected": "en"}
    # A guess that still gets translated is not stopped.
    other = {"langs": ["cs"], "xelto_language_uncertain": True}
    batch_dub.check_source_language(other, "en")
    assert "setup_required" not in other


def test_an_unknown_language_offers_the_choice():
    job = {"langs": ["en"]}
    batch_dub.check_source_language(job, None)  # upstream raises its own error next
    assert job["setup_required"] == {"kind": "source_language", "detected": None}


# ── options ────────────────────────────────────────────────────────────────

def test_options_are_validated_and_defaults_dropped():
    assert batch_dub.parse_options(None) is None
    assert batch_dub.parse_options("{}") is None
    assert batch_dub.parse_options(json.dumps({"quality": "fast", "source_lang": ""})) is None
    assert batch_dub.parse_options(json.dumps({
        "source_lang": "PL", "quality": "cinematic", "instructions": " Formal. ",
        "glossary": [{"source": "kadź", "target": "vat", "note": "", "lang": "en"}],
        "reflect": False,
    })) == {"source_lang": "pl", "quality": "cinematic", "instructions": "Formal.",
            "glossary": [{"source": "kadź", "target": "vat", "lang": "en"}], "reflect": False}


@pytest.mark.parametrize("raw", [
    "{", "[]", '{"quality": "agent"}', '{"source_lang": "polish please"}', '{"source_lang": 3}',
    '{"glossary": [{"source": "a"}]}', '{"glossary": "a"}', '{"reflect": "yes"}',
    json.dumps({"instructions": "x" * 5001}),
])
def test_bad_options_are_refused(raw):
    with pytest.raises(HTTPException) as error:
        batch_dub.parse_options(raw)
    assert error.value.status_code == 422


def test_translation_fields():
    assert batch_dub.translate_options({}, "en") == {"quality": "fast"}
    job = {batch_dub.KEY: {"quality": "autofit", "instructions": "Formal.", "auto_glossary": False,
                           "glossary": [{"source": "kadź", "target": "vat", "lang": "en"},
                                        {"source": "kadź", "target": "káď", "lang": "cs"},
                                        {"source": "XELTO", "target": "XELTO"}]}}
    fields = batch_dub.translate_options(job, "cs")
    assert fields["quality"] == "autofit" and fields["auto_glossary"] is False
    assert fields["translation_instructions"] == "Formal."
    assert [term["target"] for term in fields["glossary"]] == ["káď", "XELTO"]


def test_options_survive_a_restart(tmp_path, monkeypatch):
    from api.routers import batch

    monkeypatch.setattr(batch, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(batch, "_jobs", {})
    monkeypatch.setattr(batch, "_ensure_queue", lambda: None)
    root = tmp_path / "batch"
    root.mkdir()
    options = {"source_lang": "pl", "quality": "autofit"}
    for job_id, saved in (("good", options), ("odd", {"quality": "agent"})):
        (root / f"{job_id}.mp4").write_bytes(b"video")
        batch._save_record({"id": job_id, "filename": "a.mp4", "langs": ["en"], "created_at": 1.0,
                            "video_path": str(root / f"{job_id}.mp4"), "attempts": 1,
                            batch_dub.KEY: saved})

    async def restart():
        monkeypatch.setattr(batch, "_queue", asyncio.Queue())
        return await batch.restore_interrupted_jobs()

    assert asyncio.run(restart()) == 2
    assert batch._jobs["good"][batch_dub.KEY] == options
    assert batch._jobs["odd"][batch_dub.KEY] is None  # unreadable options never drop the job


# ── fitting ────────────────────────────────────────────────────────────────

def _tone(seconds: float) -> torch.Tensor:
    t = torch.arange(int(seconds * RATE)) / RATE
    return (0.5 * torch.sin(2 * math.pi * 220 * t)).unsqueeze(0)


def _fit(audio, segments, index=0, duration=100.0):
    job: dict = {}
    fitted, samples = asyncio.run(batch_dub.fit_speech(
        audio, RATE, segments, index, duration, job, "en"))
    assert fitted.shape[-1] <= samples
    return fitted, samples / RATE, job.get("warnings", [])


def test_a_line_that_fits_is_untouched():
    audio = _tone(1.0)
    fitted, samples, warnings = _fit(audio, [{"start": 0, "end": 2}])
    assert fitted is audio and samples == 2 and not warnings


def test_a_long_line_uses_the_pause_after_it():
    audio = _tone(2.5)
    fitted, samples, warnings = _fit(audio, [{"start": 0, "end": 2}, {"start": 4, "end": 5}])
    assert fitted.shape[-1] == audio.shape[-1] and samples == pytest.approx(2.5) and not warnings


@pytest.fixture
def stretched(monkeypatch):
    calls = []

    async def stretch(wav, target, sr):
        calls.append(wav.shape[-1] / target)
        return torch.nn.functional.interpolate(wav.unsqueeze(0), size=target).squeeze(0)

    monkeypatch.setattr("services.ffmpeg_utils._pitch_preserving_stretch", stretch)
    return calls


def test_a_line_with_no_pause_is_sped_up_not_cut(stretched):
    audio = torch.cat([_tone(2.4), torch.full((1, int(0.2 * RATE)), 0.9)], dim=1)  # its last word
    segments = [{"start": 0, "end": 2}, {"start": 2, "end": 4}]
    fitted, samples, warnings = _fit(audio, segments)
    assert samples == 2 and stretched == [pytest.approx(1.3)]
    assert float(fitted[0, -100:].min()) == pytest.approx(0.9)  # the ending is still there
    assert not warnings


def test_a_rushed_line_is_reported(stretched):
    _, samples, warnings = _fit(_tone(4.0), [{"start": 0, "end": 2}, {"start": 2, "end": 4}])
    assert samples == 2 and "2.0x faster" in warnings[0]


def test_the_last_line_stays_inside_the_recording(stretched):
    _, samples, _ = _fit(_tone(4.0), [{"start": 8, "end": 9.8}], duration=10.0)
    assert samples == pytest.approx(2.0)


# ── the pipeline ───────────────────────────────────────────────────────────

@pytest.mark.usefixtures("asr_model_installed")
def test_each_track_uses_the_voice_recorded_in_its_language(
    batch_job_env, fake_registry, no_omnivoice_model_manager, monkeypatch, tmp_path,  # noqa: F811
):
    b, make_job = batch_job_env
    fake = fake_registry("fake-batch-variant")
    monkeypatch.setenv("OMNIVOICE_TTS_BACKEND", "fake-batch-variant")
    clip = tmp_path / "p1-var-cs-0.wav"
    clip.write_bytes(b"czech")
    monkeypatch.setattr("xelto.profile_variants.variant_for",
                        lambda profile, lang: (str(clip), "Dobrý den") if lang == "cs" else None)
    monkeypatch.setattr(b, "_batch_voice", lambda _id: {
        "ref_audio": "base.wav", "ref_text": "Dzień dobry", "instruct": "", "seed": None,
        "requires_cloning": True})
    requests = []

    async def translate(request):
        requests.append(request)
        return {"translated": [{"id": segment.id, "text": "ahoj"} for segment in request.segments]}

    monkeypatch.setattr("api.routers.dub_translate.dub_translate", translate)
    job = make_job("variants", voice_id="p1")
    job["langs"] = ["cs", "en"]
    job[batch_dub.KEY] = {"quality": "autofit"}
    asyncio.run(b._run_batch_pipeline("variants", job))

    (_, czech), (_, english) = fake.calls
    assert czech["ref_text"] == "Dobrý den"
    assert open(czech["ref_audio"], "rb").read() == b"czech" and czech["ref_audio"] != str(clip)
    assert (english["ref_audio"], english["ref_text"]) == ("base.wav", "Dzień dobry")
    assert [request.quality for request in requests] == ["autofit"]
    assert requests[0].segments[0].slot_seconds == 1.0  # nothing to fit the text to without it


# ── choosing the language after a failure ──────────────────────────────────

@pytest.fixture
def client(monkeypatch):
    from api.dependencies import require_consumer_reads_admin_writes
    from api.routers import batch

    jobs = {"stopped": {"id": "stopped", "status": "failed", batch_dub.KEY: {"quality": "autofit"}},
            "live": {"id": "live", "status": "running"}}
    monkeypatch.setattr(batch, "_jobs", jobs)
    app = FastAPI()
    app.include_router(batch_dub.router)
    app.dependency_overrides[require_consumer_reads_admin_writes] = lambda: None
    return TestClient(app), jobs


def test_the_language_of_a_stopped_job_can_be_set(client):
    http, jobs = client
    assert http.post("/batch/source-language/stopped", json={"language": "pl"}).status_code == 200
    assert jobs["stopped"][batch_dub.KEY] == {"quality": "autofit", "source_lang": "pl"}
    assert http.post("/batch/source-language/stopped", json={"language": "??"}).status_code == 422
    assert http.post("/batch/source-language/live", json={"language": "pl"}).status_code == 409
    assert http.post("/batch/source-language/none", json={"language": "pl"}).status_code == 404


def test_the_route_is_checked_against_the_jobs_owner():
    assert classify("POST", batch_dub.ROUTE)[0] is RouteClass.USER
    assert path_owner("POST", batch_dub.ROUTE) is Owner.BATCH
