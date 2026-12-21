"""Chatterbox Multilingual (Resemble AI, MIT): 23 languages with Polish, zero-shot cloning.

Package ``chatterbox-tts`` (``chatterbox.mtl_tts``). The weights are the
multilingual subset of ``ResembleAI/chatterbox``, downloaded by the installer
at a pinned revision, so ``from_local`` never reaches the network. Output
carries Resemble's inaudible PerTh watermark, as upstream ships it.
"""
from __future__ import annotations

from adapters import base_language

_FLOAT_CONTROLS = {
    # control: (default, low, high)
    "exaggeration": (0.5, 0.0, 2.0),
    "cfg_weight": (0.5, 0.0, 1.0),
    "temperature": (0.8, 0.05, 2.0),
}


def _control(request: dict, options: dict, name: str) -> float:
    default, low, high = _FLOAT_CONTROLS[name]
    value = request.get(name, options.get(name, default))
    try:
        value = float(value)
    except (TypeError, ValueError):
        value = default
    return min(high, max(low, value))


class Engine:
    def __init__(self, weights_dir, device, options):
        if not weights_dir:
            raise RuntimeError("Chatterbox weights are missing; reinstall the engine")
        from chatterbox.mtl_tts import SUPPORTED_LANGUAGES, ChatterboxMultilingualTTS

        self._languages = set(SUPPORTED_LANGUAGES)
        self._options = options
        self._model = ChatterboxMultilingualTTS.from_local(weights_dir, device)

    def synthesize(self, text, request):
        language = base_language(request.get("language")) or self._options.get("default_language", "en")
        if language not in self._languages:
            raise ValueError(f"Chatterbox does not speak {language!r}")
        wav = self._model.generate(
            text,
            language_id=language,
            audio_prompt_path=request.get("ref_audio") or None,
            exaggeration=_control(request, self._options, "exaggeration"),
            cfg_weight=_control(request, self._options, "cfg_weight"),
            temperature=_control(request, self._options, "temperature"),
        )
        return wav.squeeze(0), self._model.sr
