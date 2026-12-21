"""Generic sidecar for catalog engines (fork plan K2).

Runs under the ENGINE's own venv, never the app's, so it imports nothing from
the app: only the standard library and the adapter named in
``XELTO_CATALOG_ADAPTER``. The adapter folder sits next to this file and Python
puts a script's own folder first on ``sys.path``, which is how ``adapters`` is
found here and nowhere else.

Wire protocol: the one ``services/subprocess_backend.py`` speaks —
``[4-byte big-endian length][UTF-8 JSON]`` frames on stdin/stdout:

* on start: ``{"op": "ready"}`` before any heavy import;
* ``ping`` → ``pong``;
* ``synthesize`` → ``progress`` heartbeats while loading/generating, then
  ``audio`` (base64 PCM, ``s16le`` or ``f32le``) or ``error``;
* ``shutdown`` → exit.
"""
from __future__ import annotations

import base64
import contextlib
import importlib
import json
import os
import re
import struct
import sys
import threading
import traceback

MAX_FRAME_BYTES = 64 * 1024 * 1024  # mirrors subprocess_backend.MAX_FRAME_BYTES
_HEARTBEAT_S = 5.0
_ADAPTER_NAME = re.compile(r"[a-z][a-z0-9_]*\Z")
_URL = re.compile(r"^[a-z][a-z0-9+.-]*://", re.IGNORECASE)
_send_lock = threading.Lock()


def _send(stream, obj: dict) -> None:
    body = json.dumps(obj, separators=(",", ":")).encode("utf-8")
    with _send_lock:
        stream.write(struct.pack("!I", len(body)))
        stream.write(body)
        stream.flush()


def _recv(stream):
    header = stream.read(4)
    if len(header) < 4:
        return None
    (n,) = struct.unpack("!I", header)
    if n > MAX_FRAME_BYTES:
        raise IOError(f"frame too large: {n}")
    body = bytearray()
    while len(body) < n:
        chunk = stream.read(n - len(body))
        if not chunk:
            raise IOError("short read")
        body.extend(chunk)
    return json.loads(bytes(body).decode("utf-8"))


@contextlib.contextmanager
def _heartbeating(stdout, stage: str):
    """Progress frames re-arm the parent's watchdog during a long native call."""
    stop = threading.Event()

    def beat() -> None:
        pct = 1
        while not stop.wait(_HEARTBEAT_S):
            pct = min(pct + 1, 99)
            _send(stdout, {"op": "progress", "stage": stage, "percent": pct})

    thread = threading.Thread(target=beat, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(timeout=1)


def _to_pcm_b64(wav, audio_format: str) -> tuple[str, int]:
    import numpy as np  # noqa: PLC0415 — engine venv only

    if hasattr(wav, "detach"):
        wav = wav.detach().float().cpu().numpy()
    arr = np.asarray(wav, dtype=np.float32).squeeze()
    if arr.ndim != 1:
        raise ValueError(f"adapter returned audio of shape {arr.shape}; mono expected")
    if not np.isfinite(arr).all():
        raise ValueError("adapter returned non-finite samples")
    arr = np.clip(arr, -1.0, 1.0)
    if audio_format == "f32le":
        pcm = arr.astype("<f4").tobytes()
    elif audio_format == "s16le":
        pcm = (arr * 32767.0).astype("<i2").tobytes()
    else:
        raise ValueError(f"unsupported audio format {audio_format!r}")
    return base64.b64encode(pcm).decode("ascii"), int(arr.shape[0])


class _Engine:
    """The adapter, loaded on the first request (the ready frame comes first)."""

    def __init__(self) -> None:
        name = os.environ.get("XELTO_CATALOG_ADAPTER", "")
        if not _ADAPTER_NAME.fullmatch(name):
            raise RuntimeError("XELTO_CATALOG_ADAPTER is missing or invalid")
        self.name = name
        self.weights = os.environ.get("XELTO_CATALOG_WEIGHTS") or None
        self.options = json.loads(os.environ.get("XELTO_CATALOG_OPTIONS") or "{}")
        self._impl = None

    def get(self, stdout):
        if self._impl is None:
            _send(stdout, {"op": "progress", "stage": "loading_model", "percent": 0})
            module = importlib.import_module(f"adapters.{self.name}")
            from adapters import pick_device  # noqa: PLC0415

            with _heartbeating(stdout, "loading_model"):
                self._impl = module.Engine(self.weights, pick_device(), dict(self.options))
            _send(stdout, {"op": "progress", "stage": "loading_model", "percent": 100})
        return self._impl


def _synthesize(engine: _Engine, msg: dict, stdout) -> None:
    text = msg.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("synthesize: missing or empty 'text'")
    ref_audio = msg.get("ref_audio") or None
    if ref_audio is not None and (not isinstance(ref_audio, str) or _URL.match(ref_audio)):
        raise ValueError("ref_audio must be a local file path (local-first)")
    impl = engine.get(stdout)
    seed = msg.get("seed")
    if seed is not None:
        from adapters import seed_everything  # noqa: PLC0415

        seed_everything(int(seed))
    request = {k: v for k, v in msg.items() if k not in ("op", "text", "audio_format")}
    with _heartbeating(stdout, "generating"):
        wav, sample_rate = impl.synthesize(text, request)
    audio_format = msg.get("audio_format", "s16le")
    pcm_b64, n_samples = _to_pcm_b64(wav, audio_format)
    _send(stdout, {
        "op": "audio",
        "audio_pcm_b64": pcm_b64,
        "audio_format": audio_format,
        "sample_rate": int(sample_rate),
        "n_samples": n_samples,
    })


def main() -> int:
    stdin = sys.stdin.buffer
    # Frames go down a private fd; fd 1 is pointed at stderr so library prints
    # (tqdm, native torch output) cannot corrupt the frame stream (#1428).
    frame_fd = os.dup(1)
    os.dup2(2, 1)
    stdout = os.fdopen(frame_fd, "wb")
    engine_id = os.environ.get("XELTO_CATALOG_ENGINE", "catalog")
    try:
        engine = _Engine()
    except Exception as exc:  # noqa: BLE001
        _send(stdout, {"op": "error", "stage": "startup", "message": f"{type(exc).__name__}: {exc}"})
        return 1
    _send(stdout, {"op": "ready", "engine": engine_id})

    while True:
        try:
            msg = _recv(stdin)
        except Exception as exc:  # noqa: BLE001
            _send(stdout, {"op": "error", "stage": "recv", "message": f"{type(exc).__name__}: {exc}",
                           "traceback": traceback.format_exc()})
            return 1
        if msg is None:
            return 0
        op = msg.get("op") if isinstance(msg, dict) else None
        try:
            if op == "ping":
                _send(stdout, {"op": "pong"})
            elif op == "synthesize":
                _synthesize(engine, msg, stdout)
            elif op == "shutdown":
                return 0
            else:
                _send(stdout, {"op": "error", "stage": "dispatch", "message": f"unknown op: {op!r}"})
        except Exception as exc:  # noqa: BLE001
            _send(stdout, {"op": "error", "stage": op or "unknown",
                           "message": f"{type(exc).__name__}: {exc}",
                           "traceback": traceback.format_exc()})


if __name__ == "__main__":
    sys.exit(main())
