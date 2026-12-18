"""XTTS-v2 (Coqui, maintained by idiap as ``coqui-tts``): 17 languages with Polish and Czech.

Cross-lingual cloning from a few seconds of reference audio; without one, a
built-in studio voice (``options.default_speaker``). Weights ``coqui/XTTS-v2``
are under the Coqui Public Model License (non-commercial), so the catalog
gates the engine until an admin accepts it. The installer downloads them, so
the model's own downloader (and its licence prompt) never runs.
"""
from __future__ import annotations

import os

from adapters import base_language

# XTTS language codes; the app speaks ISO 639-1.
_LANGUAGES = {"en", "es", "fr", "de", "it", "pt", "pl", "tr", "ru", "nl", "cs", "ar", "zh-cn",
              "ja", "hu", "ko", "hi"}


def _xtts_language(value) -> str:
    code = base_language(value) or "en"
    return "zh-cn" if code == "zh" else code


class Engine:
    def __init__(self, weights_dir, device, options):
        if not weights_dir:
            raise RuntimeError("XTTS-v2 weights are missing; reinstall the engine")
        from TTS.tts.configs.xtts_config import XttsConfig
        from TTS.tts.models.xtts import Xtts

        config = XttsConfig()
        config.load_json(os.path.join(weights_dir, "config.json"))
        model = Xtts.init_from_config(config)
        model.load_checkpoint(config, checkpoint_dir=weights_dir, use_deepspeed=False)
        model.to(device)
        model.eval()  # Xtts.eval() prepares the GPT for inference and returns None
        self._model = model
        self._options = options
        self._rate = int(config.audio.output_sample_rate)
        self._latents: dict[str, tuple] = {}

    def _speaker(self, ref_audio):
        if ref_audio:
            cached = self._latents.get(ref_audio)
            if cached is None:
                cached = self._model.get_conditioning_latents(audio_path=[ref_audio])
                self._latents = {ref_audio: cached}  # keep only the latest voice
            return cached
        speakers = self._model.speaker_manager.speakers
        name = self._options.get("default_speaker") or next(iter(speakers))
        if name not in speakers:
            raise ValueError(f"XTTS-v2 has no built-in voice {name!r}")
        voice = speakers[name]
        return voice["gpt_cond_latent"], voice["speaker_embedding"]

    def synthesize(self, text, request):
        language = _xtts_language(request.get("language") or self._options.get("default_language"))
        if language not in _LANGUAGES:
            raise ValueError(f"XTTS-v2 does not speak {language!r}")
        gpt_cond_latent, speaker_embedding = self._speaker(request.get("ref_audio"))
        try:
            speed = float(request.get("speed") or 1.0)
        except (TypeError, ValueError):
            speed = 1.0
        out = self._model.inference(
            text,
            language,
            gpt_cond_latent,
            speaker_embedding,
            temperature=float(self._options.get("temperature", 0.7)),
            speed=min(2.0, max(0.5, speed)),
            enable_text_splitting=True,
        )
        return out["wav"], self._rate
