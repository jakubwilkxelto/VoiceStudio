"""Wilga TTS (XELTO fork): pinned model revision and voice roster.

``lion-ai/wilga`` holds one ONNX model per language (``pl/model.onnx``,
``en/model.onnx`` with their ``config.json``); the ``wilga`` package
downloads them through ``huggingface_hub`` at ``WILGA_REVISION``, so the
weights never move under a running install. To move to a newer model,
change the SHA here and ``runtime_revision`` in the ``lion-ai/wilga`` record
of ``backend/config/model_licenses.json`` together (docs/fork/wilga.md).
"""
from __future__ import annotations

WILGA_REPO: str = "lion-ai/wilga"
WILGA_REVISION: str = "21dc156d4550354d88b2d47da02da6f18b86a87c"

# Same order and defaults as wilga.VOICES / wilga.DEFAULT_VOICE (0.3.x).
VOICES_BY_LANG: dict[str, tuple[str, ...]] = {
    "pl": ("dorota", "marta", "zosia", "nela", "tomasz", "kuba", "jerzy"),
    "en": ("emma", "james", "henry"),
}
DEFAULT_VOICE: dict[str, str] = {"pl": "dorota", "en": "emma"}
DEFAULT_LANGUAGE: str = "pl"
SAMPLE_RATE: int = 24000
