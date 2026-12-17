"""Fork plan V3: per-language reference clips of a voice profile."""

from __future__ import annotations

import io
import json
import wave

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core.db import db_conn
from xelto import profile_variants
from xelto.identity import use_identity
from xelto.policy import Owner, RouteClass, classify, path_owner

from .conftest import ALICE, BOB


def _wav(seconds: float = 0.5) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(16000)
        frames = int(16000 * seconds)
        out.writeframes(bytes((i * 37) % 256 for i in range(frames * 2)))
    return buf.getvalue()


@pytest.fixture
def voices(tmp_path, monkeypatch, db_path):
    import core.config as config

    directory = tmp_path / "voices"
    directory.mkdir()
    monkeypatch.setattr(config, "VOICES_DIR", str(directory))
    from core.db import _BASE_SCHEMA

    with db_conn() as conn:
        conn.executescript(_BASE_SCHEMA)
        conn.execute(
            "INSERT INTO voice_profiles(id, name, kind, ref_audio_path, ref_text, language) "
            "VALUES ('p1', 'Anna', 'clone', 'p1.wav', 'Dzień dobry', 'pl')"
        )
    (directory / "p1.wav").write_bytes(_wav())

    async def no_transcript(_path):
        return ""

    import api.routers.profiles as profiles

    monkeypatch.setattr(profiles, "_auto_transcribe_reference", no_transcript)
    return directory


@pytest.fixture
def client(voices):
    from api.dependencies import require_consumer_reads_admin_writes

    app = FastAPI()
    app.include_router(profile_variants.router)
    app.dependency_overrides[require_consumer_reads_admin_writes] = lambda: None
    return TestClient(app)


def _add(client, language="cs", text="Dobrý den", profile="p1"):
    return client.post(
        f"/profiles/{profile}/variants",
        data={"language": language, "ref_text": text},
        files={"ref_audio": ("cs.wav", _wav(), "audio/wav")},
    )


def test_language_names_tags_and_codes_normalize():
    assert profile_variants.normalize_language("Czech") == "cs"
    assert profile_variants.normalize_language("cs-CZ") == "cs"
    assert profile_variants.normalize_language("pl") == "pl"
    assert profile_variants.normalize_language("Auto") is None
    assert profile_variants.normalize_language("") is None


def test_add_list_play_and_delete_a_variant(client, voices):
    response = _add(client, language="Czech")
    assert response.status_code == 200, response.text
    assert response.json()["language"] == "cs"
    listed = client.get("/profiles/p1/variants").json()
    assert [item["language"] for item in listed] == ["cs"]
    assert listed[0]["ref_text"] == "Dobrý den"
    assert client.get("/profiles/p1/variants/cs/audio").status_code == 200
    assert client.get("/profiles-variants").json() == {"p1": ["cs"]}
    clips = list(voices.glob("p1-var-cs-*.wav"))
    assert len(clips) == 1

    assert client.delete("/profiles/p1/variants/cs").status_code == 200
    assert client.get("/profiles/p1/variants").json() == []
    assert not list(voices.glob("p1-var-*"))
    assert not (voices / "p1.variants.json").exists()
    assert client.delete("/profiles/p1/variants/cs").status_code == 404


def test_replacing_a_variant_removes_the_old_clip(client, voices):
    _add(client)
    first = {p.name for p in voices.glob("p1-var-cs-*")}
    _add(client, text="Ahoj")
    second = {p.name for p in voices.glob("p1-var-cs-*")}
    assert len(second) == 1 and second != first
    assert client.get("/profiles/p1/variants").json()[0]["ref_text"] == "Ahoj"


def test_refuses_unknown_profiles_bad_audio_and_missing_language(client):
    assert _add(client, profile="nope").status_code == 404
    assert _add(client, profile="../etc").status_code == 404
    assert _add(client, language="Auto").status_code == 422
    bad = client.post(
        "/profiles/p1/variants",
        data={"language": "cs"},
        files={"ref_audio": ("cs.txt", b"x" * 2000, "text/plain")},
    )
    assert bad.status_code == 415


def test_resolver_uses_the_variant_for_its_language_only(client, voices):
    from api.routers.generation import _resolve_profile_conditioning

    _add(client)
    with db_conn() as conn:
        row = conn.execute("SELECT * FROM voice_profiles WHERE id='p1'").fetchone()
    czech = _resolve_profile_conditioning(row, language="Czech")
    assert czech["ref_audio_path"].endswith(".wav") and "-var-cs-" in czech["ref_audio_path"]
    assert czech["ref_text"] == "Dobrý den"
    assert czech["persist_ref_text"] is False
    polish = _resolve_profile_conditioning(row, language="pl")
    assert polish["ref_audio_path"].endswith("p1.wav") and polish["ref_text"] == "Dzień dobry"
    # Explicit Auto keeps the base clip.
    assert _resolve_profile_conditioning(row, language="Auto")["ref_audio_path"].endswith("p1.wav")
    # No request language: the profile's own (pl) applies, so the base clip.
    assert _resolve_profile_conditioning(row)["ref_audio_path"].endswith("p1.wav")


def test_the_variant_beats_a_locked_take(client, voices):
    from api.routers.generation import _resolve_profile_conditioning

    (voices / "p1_locked.wav").write_bytes(_wav())
    with db_conn() as conn:
        conn.execute("UPDATE voice_profiles SET is_locked=1, locked_audio_path='p1_locked.wav' WHERE id='p1'")
        row = conn.execute("SELECT * FROM voice_profiles WHERE id='p1'").fetchone()
    assert _resolve_profile_conditioning(row, language="cs")["ref_audio_path"].endswith("p1_locked.wav")
    _add(client)
    assert "-var-cs-" in _resolve_profile_conditioning(row, language="cs")["ref_audio_path"]


def test_kwargs_and_ref_hooks(client, voices):
    _add(client)
    kw = {"language": "cs", "ref_audio": "base.wav", "ref_text": "base"}
    profile_variants.apply_to_kwargs("p1", kw)
    assert "-var-cs-" in kw["ref_audio"] and kw["ref_text"] == "Dobrý den"
    untouched = {"language": "en", "ref_audio": "base.wav"}
    assert profile_variants.apply_to_kwargs("p1", untouched) == {"language": "en", "ref_audio": "base.wav"}
    ref, text = profile_variants.apply_to_ref("p1", "cs", "base.wav", "base")
    assert "-var-cs-" in ref and text == "Dobrý den"
    assert profile_variants.apply_to_ref("p1", None, "base.wav", "base") == ("base.wav", "base")


def test_deleting_the_profile_removes_its_variants(client, voices, monkeypatch):
    from core import event_bus

    monkeypatch.setattr(event_bus, "emit", lambda kind, payload=None: None)
    profile_variants.install_delete_cleanup()
    profile_variants.install_delete_cleanup()  # idempotent
    _add(client)
    assert list(voices.glob("p1-var-*"))
    event_bus.emit("profiles", {"action": "deleted", "id": "p1"})
    assert not list(voices.glob("p1-var-*"))
    assert not (voices / "p1.variants.json").exists()


def test_a_corrupt_index_reads_as_no_variants(voices):
    (voices / "p1.variants.json").write_text("{not json", encoding="utf-8")
    assert profile_variants.variant_for("p1", "cs") is None
    (voices / "p1.variants.json").write_text(json.dumps({"cs": {"file": "../../etc/passwd"}}))
    assert profile_variants.variant_for("p1", "cs") is None


def test_routes_are_user_routes_owned_by_the_profile():
    for method, template in (
        ("GET", "/profiles/{profile_id}/variants"),
        ("POST", "/profiles/{profile_id}/variants"),
        ("GET", "/profiles/{profile_id}/variants/{language}/audio"),
        ("DELETE", "/profiles/{profile_id}/variants/{language}"),
    ):
        assert classify(method, template)[0] is RouteClass.USER
        assert path_owner(method, template) is Owner.PROFILE
    assert classify("GET", "/profiles-variants")[0] is RouteClass.USER


def test_registered_once_in_every_mode(monkeypatch):
    from xelto.install import install

    monkeypatch.delenv("OMNIVOICE_MULTIUSER", raising=False)
    app = FastAPI()
    install(app)
    install(app)
    paths = [getattr(route, "path", None) for route in app.router.routes]
    assert paths.count("/profiles/{profile_id}/variants") == 2  # GET and POST
    assert paths.count("/profiles-variants") == 1


def test_another_users_profile_is_invisible(scoped_db, tmp_path, monkeypatch):
    import core.config as config

    monkeypatch.setattr(config, "VOICES_DIR", str(tmp_path))
    with use_identity(ALICE), db_conn() as conn:
        conn.execute("INSERT INTO voice_profiles(id, name) VALUES ('a1', 'Alice voice')")
    with use_identity(BOB):
        with pytest.raises(Exception) as refused:
            profile_variants._require_profile("a1")
        assert getattr(refused.value, "status_code", None) == 404
    with use_identity(ALICE):
        profile_variants._require_profile("a1")
