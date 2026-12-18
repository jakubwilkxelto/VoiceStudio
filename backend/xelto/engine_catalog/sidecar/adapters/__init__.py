"""Adapters for catalog engines: one module per model family (fork plan K2).

Imported only inside an engine's own venv by ``../runner.py``, so nothing here
may import the app. Each module defines::

    class Engine:
        def __init__(self, weights_dir: str | None, device: str, options: dict): ...
        def synthesize(self, text: str, request: dict) -> tuple[audio, sample_rate]: ...

``request`` carries what the app sent: ``language``, ``ref_audio`` (a local
PCM WAV path), ``ref_text``, ``instruct``, ``speed``, ``seed`` and any
engine-specific controls. ``audio`` is mono float in [-1, 1] (numpy or torch).
"""
from __future__ import annotations

import os


def pick_device() -> str:
    """``XELTO_CATALOG_DEVICE`` if set, else CUDA, then Apple MPS, then CPU."""
    forced = os.environ.get("XELTO_CATALOG_DEVICE", "").strip().lower()
    if forced:
        return forced
    try:
        import torch
    except ImportError:
        return "cpu"
    if torch.cuda.is_available():
        return "cuda"
    mps = getattr(torch.backends, "mps", None)
    if mps is not None and mps.is_available():
        return "mps"
    return "cpu"


def seed_everything(seed: int) -> None:
    import random

    random.seed(seed)
    try:
        import numpy as np

        np.random.seed(seed % (2 ** 32))
    except ImportError:
        pass
    try:
        import torch

        torch.manual_seed(seed)
    except ImportError:
        pass


def base_language(value) -> str | None:
    """``pl-PL`` / ``PL`` / ``Polish`` → ``pl``; None for empty or "auto"."""
    if not value:
        return None
    text = str(value).strip().lower().replace("_", "-")
    if text in ("auto", "multi", ""):
        return None
    return text.split("-", 1)[0]
