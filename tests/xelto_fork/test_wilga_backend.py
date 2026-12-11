"""Wilga TTS engine (XELTO fork, backend/engines/wilga/).

No network and no ONNX: the ``wilga`` package is replaced by a fake module,
so the tests pin the adapter's contract with VoiceStudio (registry, voices,
language routing, pinned revision, licence gate), not the model.
"""
from __future__ import annotations

import importlib
import sys
import types

import numpy as np
import pytest
import torch

from engines.wilga import WilgaBackend
from engines.wilga import constants as wc

REPO = "lion-ai/wilga"


class _NothingToPronounce(ValueError):
    pass


@pytest.fixture
def fake_wilga(monkeypatch):
    """A stand-in ``wilga`` module recording every model it builds and call it gets."""
    built: list[dict] = []
    calls: list[dict] = []

    class Wilga:
        def __init__(self, language="pl", model_dir=None, repo_id=None, revision=None, threads=None):
            self.language = language
            built.append({"language": language, "repo_id": repo_id, "revision": revision})

        def speak(self, text, voice=None, speed=1.0, **_):
            calls.append({"language": self.language, "text": text, "voice": voice, "speed": speed})
            if not any(ch.isalnum() for ch in text):
                raise _NothingToPronounce("nothing in the text could be read")
            return np.full(240, 0.25, dtype=np.float32)

    module = types.ModuleType("wilga")
    module.Wilga = Wilga
    module.NothingToPronounce = _NothingToPronounce
    monkeypatch.setitem(sys.modules, "wilga", module)
    monkeypatch.setattr(importlib.util, "find_spec",
                        lambda name, *a, **k: object() if name == "wilga" else None)
    return types.SimpleNamespace(built=built, calls=calls)


def test_registered_under_its_id():
    tts_backend = importlib.import_module("services.tts_backend")
    assert tts_backend._REGISTRY["wilga"] is WilgaBackend
    assert tts_backend._ENGINE_DOCS["wilga"] == "docs/fork/wilga.md"


def test_unavailable_with_a_reason_when_the_package_is_missing(monkeypatch):
    monkeypatch.setattr(importlib.util, "find_spec", lambda name, *a, **k: None)
    ok, why = WilgaBackend.is_available()
    assert ok is False and "wilga" in why


def test_available_when_the_package_is_installed(fake_wilga):
    assert WilgaBackend.is_available() == (True, "ready")


def test_exposes_all_ten_preset_voices():
    tts_backend = importlib.import_module("services.tts_backend")
    voices = tts_backend.preset_voices_of(WilgaBackend)
    assert voices == [*wc.VOICES_BY_LANG["pl"], *wc.VOICES_BY_LANG["en"]]
    assert len(voices) == 10
    assert WilgaBackend.supports_cloning is False
    assert WilgaBackend().supported_languages == ["pl", "en"]


def test_loads_the_pinned_revision_once_per_language(fake_wilga):
    engine = WilgaBackend()
    engine.generate("Dzień dobry", language="pl")
    engine.generate("Do widzenia", language="pl")
    engine.generate("Hello there", language="en")
    assert fake_wilga.built == [
        {"language": "pl", "repo_id": REPO, "revision": wc.WILGA_REVISION},
        {"language": "en", "repo_id": REPO, "revision": wc.WILGA_REVISION},
    ]
    assert len(wc.WILGA_REVISION) == 40


def test_returns_mono_24khz_tensor(fake_wilga):
    engine = WilgaBackend()
    wav = engine.generate("Z 5 kotami o 14:30.", language="pl", voice="marta", speed=1.2)
    assert isinstance(wav, torch.Tensor) and wav.shape == (1, 240) and wav.dtype == torch.float32
    assert engine.sample_rate == 24000
    assert fake_wilga.calls[-1] == {"language": "pl", "text": "Z 5 kotami o 14:30.",
                                    "voice": "marta", "speed": 1.2}


@pytest.mark.parametrize(
    ("language", "voice", "expected"),
    [
        ("pl", None, "dorota"),
        ("pl", "emma", "dorota"),  # an English voice is not a Polish one
        ("en", "nobody", "emma"),
        ("en", "james", "james"),
        (None, None, "dorota"),  # no preference: Polish, the engine's default
        ("auto", "kuba", "kuba"),
    ],
)
def test_voice_falls_back_to_the_language_default(fake_wilga, language, voice, expected):
    WilgaBackend().generate("Tekst", language=language, voice=voice)
    assert fake_wilga.calls[-1]["voice"] == expected


def test_rejects_a_language_it_cannot_speak(fake_wilga):
    with pytest.raises(ValueError, match="doesn't support language"):
        WilgaBackend().generate("Bonjour", language="fr")
    assert fake_wilga.built == []


@pytest.mark.parametrize("text", ["", "   ", "?!…"])
def test_unspeakable_text_is_an_input_error(fake_wilga, text):
    tts_backend = importlib.import_module("services.tts_backend")
    with pytest.raises(tts_backend.TTSInputError):
        WilgaBackend().generate(text, language="pl")


def test_unload_releases_the_models(fake_wilga):
    engine = WilgaBackend()
    engine.generate("Tekst", language="pl")
    assert engine._model
    engine.unload()
    assert engine._model is None
    engine.generate("Tekst", language="pl")
    assert len(fake_wilga.built) == 2


# ── licence gate: CC BY-NC 4.0 weights ────────────────────────────────────


@pytest.fixture
def licence_store(monkeypatch):
    settings_store = importlib.import_module("services.settings_store")
    data: dict[str, str] = {}
    monkeypatch.setattr(settings_store, "get_text", lambda key, default=None: data.get(key, default))
    monkeypatch.setattr(settings_store, "set_text", lambda key, value: data.__setitem__(key, value))
    monkeypatch.setattr(settings_store, "get_license_accepted", lambda engine: False)
    return data


@pytest.mark.model_licence_gate
def test_noncommercial_licence_must_be_accepted_first(licence_store):
    ma = importlib.import_module("services.model_acceptance")
    tts_backend = importlib.import_module("services.tts_backend")
    with pytest.raises(ma.ModelLicenceNotAccepted) as err:
        tts_backend.ensure_engine_licence(WilgaBackend)
    detail = err.value.detail()
    assert detail["code"] == "model_licence_required"
    assert [m["repo_id"] for m in detail["models"]] == [REPO]

    ma.accept(REPO, ma.status(REPO)["fingerprint"])
    tts_backend.ensure_engine_licence(WilgaBackend)  # accepted: no error


def test_licence_record_is_noncommercial_and_pinned_like_the_engine():
    model_licenses = importlib.import_module("services.model_licenses")
    record = next(r for r in model_licenses.load_registry()["models"] if r["id"] == REPO)
    assert record["engines"] == ["wilga"]
    assert record["commercial_use"] is False and record["review_status"] == "noncommercial"
    assert model_licenses.license_category(record) == "noncommercial"
    assert record["runtime_revision"] == wc.WILGA_REVISION
    assert record["runtime_pin_scope"] == "external"
