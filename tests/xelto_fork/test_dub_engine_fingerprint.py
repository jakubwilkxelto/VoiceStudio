"""Fork D1: switching the TTS engine makes every dub segment stale."""
from __future__ import annotations

from services import incremental
from services.incremental import plan_incremental, segment_fingerprint
from xelto import dub_engine

SEG = {"id": "s1", "text": "Hello there", "target_lang": "en", "profile_id": "p1"}


def test_engine_changes_the_fingerprint():
    a = segment_fingerprint(SEG, track_lang="en", engine="cosyvoice")
    b = segment_fingerprint(SEG, track_lang="en", engine="indextts")
    assert a != b
    assert a != segment_fingerprint(SEG, track_lang="en")


def test_default_engine_keeps_existing_hashes():
    assert segment_fingerprint(SEG, track_lang="en", engine="omnivoice") == \
        segment_fingerprint(SEG, track_lang="en")


def test_plan_after_engine_switch_regenerates_everything():
    first = plan_incremental([SEG], track_lang="en", engine="omnivoice")
    stored = first["fingerprints"]
    same = plan_incremental([SEG], stored_hashes=stored, track_lang="en", engine="omnivoice")
    switched = plan_incremental([SEG], stored_hashes=stored, track_lang="en", engine="cosyvoice")
    assert same["stale"] == []
    assert switched["stale"] == ["s1"]


def test_engine_key_includes_configured_model(monkeypatch):
    import services.tts_backend as tts

    class Fake:
        @classmethod
        def configured_identity(cls):
            return "mlx-community/Kokoro"

    monkeypatch.setattr(tts, "active_backend_id", lambda: "mlx-audio")
    monkeypatch.setattr(tts, "get_backend_class", lambda _id: Fake)
    assert dub_engine.dub_engine_key() == "mlx-audio:mlx-community/Kokoro"


def test_engine_key_survives_unknown_engine(monkeypatch):
    import services.tts_backend as tts

    def boom(_id):
        raise ValueError("unknown")

    monkeypatch.setattr(tts, "active_backend_id", lambda: "gone")
    monkeypatch.setattr(tts, "get_backend_class", boom)
    assert dub_engine.dub_engine_key() == "gone"


def test_hook_is_wired():
    assert "engine" in incremental.segment_fingerprint.__code__.co_varnames
