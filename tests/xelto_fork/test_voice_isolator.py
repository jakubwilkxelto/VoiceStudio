"""Voice isolator routes (fork N2, xelto/voice_isolator.py)."""
from __future__ import annotations

import io
import wave
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from xelto import voice_isolator
from xelto.policy import RouteClass, classify

from .conftest import CSRF, new_client, sign_in

URL = voice_isolator.ROUTE


def _wav(seconds: float = 0.5) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(16000)
        out.writeframes(b"\x01\x10" * int(16000 * seconds))
    return buffer.getvalue()


@pytest.fixture
def separation(monkeypatch, tmp_path):
    """Demucs replaced: records its calls and answers with a marked file."""
    state = {"ready": True, "calls": [], "fail": False}
    monkeypatch.setattr("services.video_voice_swap.separation_available", lambda: True)

    async def ready():
        return state["ready"]

    async def separate(track, workdir, *, offline=False):
        state["calls"].append({"track": track, "workdir": workdir, "offline": offline})
        if state["fail"]:
            return None
        vocals = Path(workdir) / "vocals.wav"
        vocals.write_bytes(_wav(0.1))
        return str(vocals), str(vocals)

    async def decode(source, directory):
        assert Path(source).read_bytes()
        return source

    monkeypatch.setattr(voice_isolator, "_model_ready", ready)
    monkeypatch.setattr("services.video_voice_swap.separate_vocals", separate)
    state["real_decode"] = voice_isolator._decode
    monkeypatch.setattr(voice_isolator, "_decode", decode)
    return state


def _post(client, name="talk.mp3", headers=None, **data):
    return client.post(URL, files={"audio": (name, _wav())}, data=data, headers=headers or {})


@pytest.fixture
def single(separation):
    from api.dependencies import require_consumer_reads_admin_writes

    app = FastAPI()
    app.include_router(voice_isolator.router)
    app.dependency_overrides[require_consumer_reads_admin_writes] = lambda: None
    return TestClient(app)


def test_the_voice_comes_back_and_nothing_stays_on_disk(single, separation):
    res = _post(single)
    assert res.status_code == 200, res.text
    assert res.content == _wav(0.1) and res.headers["content-type"] == "audio/wav"
    assert "talk_voice.wav" in res.headers["content-disposition"]
    assert separation["calls"][0]["offline"] is True  # a model that is here needs no network
    assert not Path(separation["calls"][0]["workdir"]).exists()


def test_a_failure_cleans_up_too(single, separation):
    separation["fail"] = True
    res = _post(single)
    assert res.status_code == 500 and res.json()["detail"]["code"] == "isolation_failed"
    assert not Path(separation["calls"][0]["workdir"]).exists()


def test_the_model_is_fetched_only_when_asked(single, separation):
    separation["ready"] = False
    assert single.get(URL + "/status").json()["model_ready"] is False
    res = _post(single)
    assert res.status_code == 409 and not separation["calls"]
    assert _post(single, download_model="true").status_code == 200
    assert separation["calls"][0]["offline"] is False


def test_other_files_are_refused(single, separation):
    assert _post(single, name="notes.pdf").status_code == 415
    assert _post(single, format="ogg").status_code == 422
    assert not separation["calls"]


def test_unreadable_and_long_recordings_are_refused(single, separation, monkeypatch):
    from services.ffmpeg_utils import find_ffmpeg

    if not find_ffmpeg():
        pytest.skip("ffmpeg not available")
    monkeypatch.setattr(voice_isolator, "_decode", separation["real_decode"])
    res = single.post(URL, files={"audio": ("bad.mp3", b"not audio at all" * 50)})
    assert res.status_code == 422, res.text
    monkeypatch.setattr(voice_isolator, "MAX_SECONDS", 0.1)
    res = single.post(URL, files={"audio": ("long.wav", _wav(2))})
    assert res.status_code == 413, res.text
    assert not separation["calls"]


def test_a_real_recording_becomes_mp3(single, separation, monkeypatch):
    from services.ffmpeg_utils import find_ffmpeg

    if not find_ffmpeg():
        pytest.skip("ffmpeg not available")
    monkeypatch.setattr(voice_isolator, "_decode", separation["real_decode"])
    res = _post(single, name="talk.wav", format="mp3")
    assert res.status_code == 200, res.text
    assert res.headers["content-type"] == "audio/mpeg" and len(res.content) > 200


def test_users_isolate_but_only_the_admin_downloads(gated_app, idp, separation):
    assert classify("POST", URL)[0] is RouteClass.USER
    assert classify("GET", URL + "/status")[0] is RouteClass.USER
    assert classify("POST", "/clean-audio")[0] is RouteClass.ADMIN
    separation["ready"] = False
    with new_client(gated_app) as client:
        assert _post(client, headers=CSRF).status_code == 401
        sign_in(client, idp, idp.alice)
        assert client.get(URL + "/status").json()["can_download"] is False
        res = _post(client, headers=CSRF, download_model="true")
        assert res.status_code == 403 and "dministrator" in res.text
        separation["ready"] = True
        assert _post(client, headers=CSRF).status_code == 200
    separation["ready"] = False
    with new_client(gated_app) as client:
        sign_in(client, idp, idp.admin)
        assert client.get(URL + "/status").json()["can_download"] is True
        assert _post(client, headers=CSRF, download_model="true").status_code == 200
