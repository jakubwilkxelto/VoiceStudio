"""Sound steps of a workflow: voice isolation and sound effects (fork G6.4).

Like the other steps, each calls the route the app's own page uses, as the
run's owner: ``/audio-isolation`` (:mod:`xelto.voice_isolator`) and
``/api/sfx/generate``. The effect is then joined to the recording here: before
it, after it, or under it.
"""
from __future__ import annotations

import asyncio
import logging
import subprocess
import tempfile
from pathlib import Path

from xelto.workflows.executor import INCOMPLETE, StepFailed
from xelto.workflows.media import (
    MAX_GAIN_DB,
    MIN_GAIN_DB,
    MIX_TIMEOUT_S,
    _mix_with_bed,
    _number,
    audio_extension,
)

logger = logging.getLogger("omnivoice.xelto")

PLACES = ("before", "after", "under")
DEFAULT_PLACE = "before"
MIN_SECONDS, MAX_SECONDS, DEFAULT_SECONDS = 1, 30, 4
MAX_PROMPT = 500
DEFAULT_EFFECT_GAIN_DB = -6.0
PAUSE_S = 0.3  # between the effect and the speech
JOIN_FAILED = "workflowRun.mix_failed"


def valid_sfx_config(step: dict) -> bool:
    config = step.get("sfx")
    if not isinstance(config, dict):
        return False
    prompt = config.get("prompt")
    seconds = config.get("seconds", DEFAULT_SECONDS)
    gain = config.get("gainDb", DEFAULT_EFFECT_GAIN_DB)
    return (isinstance(prompt, str) and bool(prompt.strip()) and len(prompt) <= MAX_PROMPT
            and _number(seconds) and MIN_SECONDS <= seconds <= MAX_SECONDS
            and _number(gain) and MIN_GAIN_DB <= gain <= MAX_GAIN_DB
            and config.get("place", DEFAULT_PLACE) in PLACES)


def _join(first: bytes, second: bytes, gains: tuple[float, float]) -> bytes:
    """Two recordings one after the other, with a short pause between them."""
    from services.ffmpeg_utils import find_ffmpeg, local_inputs_only

    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise StepFailed("workflowRun.ffmpeg_missing")
    with tempfile.TemporaryDirectory(prefix="xelto-join-") as tmp:
        inputs: list[str] = []
        for place, data in enumerate((first, second)):
            path = Path(tmp) / f"{place}.{audio_extension(data)}"
            path.write_bytes(data)
            inputs += ["-i", str(path)]
        out = Path(tmp) / "joined.wav"
        shape = "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo"
        graph = (f"[0:a]{shape},volume={gains[0]:g}dB,apad=pad_dur={PAUSE_S}[a];"
                 f"[1:a]{shape},volume={gains[1]:g}dB[b];[a][b]concat=n=2:v=0:a=1[out]")
        try:
            subprocess.run(
                local_inputs_only([ffmpeg, "-hide_banner", "-nostdin", "-y", *inputs,
                                   "-filter_complex", graph, "-map", "[out]", "-c:a",
                                   "pcm_s16le", str(out)]),
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=MIX_TIMEOUT_S,
                check=True)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            logger.info("workflow sound effect could not be joined: %s", type(exc).__name__)
            raise StepFailed(JOIN_FAILED) from None
        return out.read_bytes()


def place_effect(voice: bytes, effect: bytes, place: str, gain_db: float) -> bytes:
    """The recording with the effect where the step puts it (worker thread)."""
    if place == "before":
        return _join(effect, voice, (gain_db, 0.0))
    if place == "after":
        return _join(voice, effect, (0.0, gain_db))
    with tempfile.TemporaryDirectory(prefix="xelto-effect-") as tmp:
        bed = Path(tmp) / f"effect.{audio_extension(effect)}"
        bed.write_bytes(effect)
        return _mix_with_bed(voice, bed, gain_db, False)


class SoundSteps:
    """Mixed into :class:`~xelto.workflows.operations.ServerOperations`."""

    async def isolate(self, audio: bytes, step: dict, item: dict, index: int) -> bytes:
        name = f"clip.{audio_extension(audio)}"
        response = await self._request(  # type: ignore[attr-defined]
            "POST", "/audio-isolation", data={"format": "wav"},
            files={"audio": (name, audio, "application/octet-stream")})
        return response.content

    async def sfx(self, audio: bytes, step: dict, item: dict, index: int) -> bytes:
        config = step.get("sfx") or {}
        response = await self._request(  # type: ignore[attr-defined]
            "POST", "/api/sfx/generate",
            json={"prompt": config["prompt"].strip(),
                  "duration": float(config.get("seconds", DEFAULT_SECONDS))})
        url = response.json().get("audio_url")
        if not isinstance(url, str) or not url.startswith("/audio/"):
            raise StepFailed(INCOMPLETE)
        effect = (await self._request("GET", url)).content  # type: ignore[attr-defined]
        return await asyncio.to_thread(
            place_effect, audio, effect, config.get("place", DEFAULT_PLACE),
            float(config.get("gainDb", DEFAULT_EFFECT_GAIN_DB)))
