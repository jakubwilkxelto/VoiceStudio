"""Fork plan E3: a dub speaker's extracted voice saves as a voice profile."""

from __future__ import annotations

import asyncio

import pytest
from fastapi import FastAPI, HTTPException

from xelto import speaker_profile
from xelto.policy import Owner, RouteClass, classify, path_owner


@pytest.fixture()
def dub_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(speaker_profile, "DUB_DIR", str(tmp_path))
    return tmp_path


def _job(monkeypatch, job, ref):
    import api.routers.dub_generate as dub_generate
    import services.dub_pipeline as dub_pipeline

    monkeypatch.setattr(dub_pipeline, "get_job", lambda _id: job)
    monkeypatch.setattr(dub_generate, "resolve_consistent_ref", lambda _job, _speaker: ref)


def _status(call) -> int:
    with pytest.raises(HTTPException) as caught:
        call()
    return caught.value.status_code


def test_an_unknown_or_foreign_job_is_404(dub_dir, monkeypatch):
    # get_job returns None for another user's job in multi-user mode too.
    _job(monkeypatch, None, None)
    assert _status(lambda: speaker_profile._reference("x", "Speaker 1")) == 404


def test_a_speaker_without_an_extracted_voice_is_409(dub_dir, monkeypatch):
    _job(monkeypatch, {"id": "j"}, None)
    assert _status(lambda: speaker_profile._reference("j", "Speaker 1")) == 409
    _job(monkeypatch, {"id": "j"}, {"ref_audio": str(dub_dir / "gone.wav")})
    assert _status(lambda: speaker_profile._reference("j", "Speaker 1")) == 409


def test_a_reference_outside_the_dub_folder_is_refused(dub_dir, tmp_path_factory, monkeypatch):
    outside = tmp_path_factory.mktemp("elsewhere") / "voice.wav"
    outside.write_bytes(b"RIFF")
    _job(monkeypatch, {"id": "j"}, {"ref_audio": str(outside)})
    assert _status(lambda: speaker_profile._reference("j", "Speaker 1")) == 409


def test_saves_the_dub_reference_through_create_profile(dub_dir, monkeypatch):
    clip = dub_dir / "job" / "voice_speaker_1.wav"
    clip.parent.mkdir()
    clip.write_bytes(b"RIFF-audio")
    _job(monkeypatch, {"id": "j"}, {"ref_audio": str(clip), "ref_text": "Dzień dobry"})
    seen = {}

    async def fake_create_profile(**kwargs):
        seen.update(kwargs)
        seen["bytes"] = await kwargs["ref_audio"].read()
        return {"id": "p1", "name": kwargs["name"], "kind": kwargs["kind"]}

    import api.routers.profiles as profiles

    monkeypatch.setattr(profiles, "create_profile", fake_create_profile)
    body = speaker_profile.SpeakerProfileRequest(speaker=" Speaker 1 ", name="Anna")
    result = asyncio.run(speaker_profile.save_speaker_profile("j", body))
    assert result == {"id": "p1", "name": "Anna", "kind": "clone"}
    assert seen["bytes"] == b"RIFF-audio"
    assert seen["ref_audio"].filename == "voice_speaker_1.wav"
    assert seen["ref_text"] == "Dzień dobry" and seen["language"] == "Auto"


def test_the_route_is_registered_once_in_every_mode(monkeypatch):
    from xelto.install import install

    monkeypatch.delenv("OMNIVOICE_MULTIUSER", raising=False)
    app = FastAPI()
    install(app)
    install(app)
    paths = [getattr(route, "path", None) for route in app.router.routes]
    assert paths.count(speaker_profile.ROUTE) == 1


def test_multi_user_gate_checks_the_job_owner():
    assert classify("POST", speaker_profile.ROUTE) == (RouteClass.USER, True)
    assert path_owner("POST", speaker_profile.ROUTE) is Owner.DUB


def test_http_route_takes_a_json_body(dub_dir, monkeypatch):
    from fastapi.testclient import TestClient

    from api.dependencies import require_consumer_reads_admin_writes
    import api.routers.profiles as profiles

    clip = dub_dir / "voice.wav"
    clip.write_bytes(b"RIFF")
    _job(monkeypatch, {"id": "j"}, {"ref_audio": str(clip)})

    async def fake_create_profile(**kwargs):
        return {"id": "p2", "name": kwargs["name"]}

    monkeypatch.setattr(profiles, "create_profile", fake_create_profile)
    app = FastAPI()
    app.include_router(speaker_profile.router)
    app.dependency_overrides[require_consumer_reads_admin_writes] = lambda: None
    client = TestClient(app)
    response = client.post("/dub/speaker-profile/j", json={"speaker": "Speaker 1", "name": "Anna"})
    assert response.status_code == 200 and response.json() == {"id": "p2", "name": "Anna"}
    assert client.post("/dub/speaker-profile/j", json={"speaker": "", "name": "Anna"}).status_code == 422
