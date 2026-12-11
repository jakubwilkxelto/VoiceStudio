"""Wilga TTS engine (XELTO fork; see docs/fork/wilga.md).

``services.tts_backend._LAZY_REGISTRY`` resolves :class:`WilgaBackend` from
here on first access, so ``services.tts_backend`` finishes loading before
this package imports it (the same indirection as ``engines.supertonic3``).
The ``wilga`` package itself is imported only when the engine is probed or
used, never at import time.
"""
from __future__ import annotations

from engines.wilga.backend import WilgaBackend

__all__ = ["WilgaBackend"]
