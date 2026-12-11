"""Wilga TTS (lion-ai/wilga) — XELTO fork engine; see docs/fork/wilga.md.

A ~6M-parameter ONNX model per language (Polish, English) with fixed preset
voices, run in-process on the CPU through the ``wilga`` package (numpy +
onnxruntime + huggingface_hub, all already parent dependencies). No voice
cloning and no voice design: like KittenTTS, ``ref_audio`` / ``instruct``
are ignored and the voice comes from ``extras["voice"]``.

The weights are CC BY-NC 4.0. The ``lion-ai/wilga`` record in
``backend/config/model_licenses.json`` names this engine, so the shared
licence gate (``services.tts_backend.ensure_engine_licence``) asks for
acceptance before the first generation.
"""
from __future__ import annotations

import importlib.util
import logging
from threading import Lock

import torch

from engines.wilga import constants as wc
from services.tts_backend import (
    TTSBackend,
    TTSInputError,
    _retry_once_with_fresh_hf_client,
)

logger = logging.getLogger("omnivoice.wilga")


class WilgaBackend(TTSBackend):
    """lion-ai/wilga — Polish + English preset voices, ONNX on the CPU."""

    id = "wilga"
    display_name = "Wilga (Polish + English, 10 preset voices, CPU)"
    gpu_compat = ("cpu",)
    supports_cloning = False  # fixed preset voices only; ref_audio is ignored
    supports_voice_design = False  # instruct is ignored
    # The ONNX graph takes voice/speed/pitch only: no step or guidance knobs.
    supports_num_step = False
    supports_guidance_scale = False

    PRESET_VOICES = [voice for voices in wc.VOICES_BY_LANG.values() for voice in voices]

    def __init__(self):
        # One loaded wilga.Wilga per language. Named ``_model`` so the base
        # ``unload()`` (``_MODEL_ATTRS``) releases it on engine switch.
        self._model: dict | None = None
        self._load_lock = Lock()

    @classmethod
    def is_available(cls) -> tuple[bool, str]:
        try:
            found = importlib.util.find_spec("wilga") is not None
        except (ImportError, ValueError) as exc:
            return False, f"wilga not installed: {exc}"
        if not found:
            return False, "wilga not installed: pip install wilga"
        return True, "ready"

    @property
    def sample_rate(self) -> int:
        return wc.SAMPLE_RATE

    @property
    def supported_languages(self) -> list[str]:
        return list(wc.VOICES_BY_LANG)

    def _load(self, language: str):
        with self._load_lock:
            models = self._model if self._model is not None else {}
            if language not in models:
                import wilga

                logger.info("Loading Wilga %s model from %s@%s",
                            language, wc.WILGA_REPO, wc.WILGA_REVISION)
                models[language] = _retry_once_with_fresh_hf_client(
                    lambda: wilga.Wilga(language, repo_id=wc.WILGA_REPO,
                                        revision=wc.WILGA_REVISION),
                    what="Wilga",
                )
            self._model = models
            return models[language]

    @staticmethod
    def _voice_for(language: str, requested: object) -> str:
        voices = wc.VOICES_BY_LANG[language]
        if isinstance(requested, str) and requested in voices:
            return requested
        default = wc.DEFAULT_VOICE[language]
        if requested:
            logger.info("Wilga: voice %r is not a %s voice, using %r. Valid: %s",
                        requested, language, default, list(voices))
        return default

    def generate(self, text: str, **kw) -> torch.Tensor:
        language = self._check_language(kw.get("language")) or wc.DEFAULT_LANGUAGE
        voice = self._voice_for(language, kw.get("voice"))
        speed = float(kw.get("speed", 1.0) or 1.0)
        if not isinstance(text, str) or not text.strip():
            raise TTSInputError("Wilga: the input contains no speakable text — send at least one word.")
        model = self._load(language)

        import numpy as np
        import wilga

        try:
            audio = model.speak(text, voice=voice, speed=speed)
        except wilga.NothingToPronounce as exc:
            raise TTSInputError(
                "Wilga: the input contains no speakable text (empty or "
                "punctuation-only after cleanup) — send at least one word."
            ) from exc
        wav = torch.from_numpy(np.ascontiguousarray(audio, dtype=np.float32))
        return wav.unsqueeze(0) if wav.ndim == 1 else wav
