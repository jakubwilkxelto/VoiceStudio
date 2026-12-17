"""Server-only media steps of a workflow: dubbing, audiobook, mix, export (fork G4).

Like the other steps (:mod:`xelto.workflows.operations`), each one calls the
routes the app's own pages use, in-process and as the run's owner, so the
gate's policy and ownership checks apply:

- **dub** queues the clip on the batch dubbing queue (``/batch/enqueue``: ASR,
  translation, cloned voice, mix) and returns the dubbed audio track;
- **audiobook** renders a text clip as a chaptered book (``/audiobook``), mp3
  or m4b;
- **mix** lays the speech over one of the owner's uploaded beds
  (:class:`~xelto.workflows.assets.AssetStore`) with ffmpeg, here: upstream has no route for it;
- **export** records the value on the owner's Exports list (``/export/record``,
  shown under Projects) and keeps a copy to download
  (:class:`~xelto.workflows.assets.ExportStore`); the value passes on unchanged.

A run's document input (``document`` files) becomes its text clips through
``/audiobook/import`` before the first step.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from xelto.workflows.compile import MAX_BOOK_CHARS
from xelto.workflows.executor import INCOMPLETE, StepFailed
from xelto.workflows.languages import language_code

logger = logging.getLogger("omnivoice.xelto")

BOOK_FORMATS = ("mp3", "m4b")
MIN_GAIN_DB, MAX_GAIN_DB, DEFAULT_GAIN_DB = -40.0, 0.0, -18.0
MAX_EXPORT_NAME = 100
DOCUMENT_SUFFIXES = (".txt", ".md", ".epub", ".pdf")
DUB_POLL_S = 2.0
MIX_TIMEOUT_S = 600

DUB_FAILED = "workflowRun.dub_failed"
MIX_MISSING = "workflowRun.mix_missing"
DOCUMENT_TOO_LONG = "workflowRun.document_too_long"


# ── validation (shared by the compiler and the editor's inspector)

def _str(value, limit: int) -> str | None:
    return value if isinstance(value, str) and len(value) <= limit else None


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _dub_ok(config) -> bool:
    if not isinstance(config, dict):
        return False
    language = _str(config.get("language"), 100)
    if not language or not language.strip() or language == "Auto":
        return False
    if config.get("voiceId") is not None and _str(config.get("voiceId"), 200) is None:
        return False
    if config.get("provider") is not None and _str(config.get("provider"), 40) is None:
        return False
    try:
        _dub_options(config)
    except ValueError:
        return False
    return config.get("preserveBackground") in (None, True, False)


def _dub_options(config: dict) -> dict | None:
    """The step's spoken language and quality as batch options (fork B5)."""
    from xelto.batch_dub import clean_options

    return clean_options({"source_lang": config.get("sourceLang"),
                          "quality": config.get("quality")})


def _book_ok(config) -> bool:
    if not isinstance(config, dict) or config.get("format", "mp3") not in BOOK_FORMATS:
        return False
    if config.get("voiceId") is not None and _str(config.get("voiceId"), 200) is None:
        return False
    return config.get("language") is None or _str(config.get("language"), 100) is not None


def _mix_ok(config) -> bool:
    if not isinstance(config, dict):
        return False
    asset = _str(config.get("assetId"), 64)
    if not asset or not asset.strip():
        return False
    gain = config.get("gainDb", DEFAULT_GAIN_DB)
    return (_number(gain) and MIN_GAIN_DB <= gain <= MAX_GAIN_DB
            and config.get("loop") in (None, True, False))


def _export_ok(config) -> bool:
    if config is None:
        return True
    return isinstance(config, dict) and (
        config.get("name") is None or _str(config.get("name"), MAX_EXPORT_NAME) is not None)


_VALIDATORS = {"dub": ("dub", _dub_ok), "audiobook": ("book", _book_ok),
               "mix": ("mix", _mix_ok), "export": ("export", _export_ok)}


def valid_media_step(step: dict) -> bool:
    if step.get("kind") == "isolate":
        return True
    if step.get("kind") == "sfx":
        from xelto.workflows.sound import valid_sfx_config

        return valid_sfx_config(step)
    field, check = _VALIDATORS[step.get("kind")]
    return check(step.get(field))


def forward_type(kind: str, value_type: str) -> str:
    if kind == "dub":
        return "speech"
    if kind == "audiobook":
        return "book"
    return value_type  # mix, export, isolate and sfx keep what came in


# ── files

def audio_extension(data: bytes) -> str:
    """The container a step's audio is in, from its first bytes; ``wav`` if unknown."""
    head = data[:16]
    if head[:4] == b"RIFF":
        return "wav"
    if head[:3] == b"ID3" or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0):
        return "mp3"
    if head[4:8] == b"ftyp":
        return "m4b" if head[8:12] == b"M4B " else "m4a"
    if head[:4] == b"OggS":
        return "ogg"
    if head[:4] == b"fLaC":
        return "flac"
    if head[:4] == b"\x1aE\xdf\xa3":
        return "webm"
    return "wav"


MEDIA_TYPES = {"wav": "audio/wav", "mp3": "audio/mpeg", "m4a": "audio/mp4", "m4b": "audio/mp4",
               "ogg": "audio/ogg", "flac": "audio/flac", "webm": "audio/webm",
               "txt": "text/plain; charset=utf-8"}

_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def _safe(value: str) -> str:
    return re.sub(r"[. ]+$", "", _UNSAFE.sub("_", value or ""))[:70]


def output_name(workflow: str, item: str, index: int, extension: str) -> str:
    """The editor's ``outputName``: ``<workflow>-<nn>-<clip>.<ext>``."""
    return f"{_safe(workflow) or 'workflow'}-{index + 1:02d}-{_safe(item) or 'audio'}.{extension}"


@dataclass
class MediaContext:
    """What the media steps of one run need besides the routes: who and where."""
    owner: str
    workflow: str
    assets: object | None = None  # xelto.workflows.assets.AssetStore
    exports: object | None = None  # xelto.workflows.assets.ExportStore


def _sse_events(body: str):
    for line in body.splitlines():
        if line.startswith("data:"):
            with contextlib.suppress(ValueError):
                event = json.loads(line[5:].strip())
                if isinstance(event, dict):
                    yield event


def _mix_with_bed(voice: bytes, bed: Path, gain_db: float, loop: bool) -> bytes:
    from services.ffmpeg_utils import bed_mix_filter, find_ffmpeg, local_inputs_only

    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise StepFailed("workflowRun.ffmpeg_missing")
    with tempfile.TemporaryDirectory(prefix="xelto-mix-") as tmp:
        voice_path = Path(tmp) / f"voice.{audio_extension(voice)}"
        out_path = Path(tmp) / "mix.wav"
        voice_path.write_bytes(voice)
        # The bed comes first in ``bed_mix_filter``'s amix, so its length cannot
        # set the output's: it is padded with silence (or looped forever) and the
        # mix stops with the speech, the shortest input.
        graph = "[1:a]apad[xbed];" + bed_mix_filter(
            "xbed", "0:a", out="out", duration="shortest", bed_gain=10 ** (gain_db / 20))
        cmd = [ffmpeg, "-hide_banner", "-nostdin", "-y", "-i", str(voice_path),
               *(["-stream_loop", "-1"] if loop else []), "-i", str(bed),
               "-filter_complex", graph, "-map", "[out]", "-c:a", "pcm_s16le", str(out_path)]
        try:
            subprocess.run(local_inputs_only(cmd), stdout=subprocess.DEVNULL,
                           stderr=subprocess.PIPE, timeout=MIX_TIMEOUT_S, check=True)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            logger.info("workflow mix failed: %s", type(exc).__name__)
            raise StepFailed("workflowRun.mix_failed") from None
        return out_path.read_bytes()


class MediaSteps:
    """Mixed into :class:`~xelto.workflows.operations.ServerOperations`."""

    _media: MediaContext

    async def dub(self, audio: bytes, step: dict, item: dict, index: int) -> bytes:
        config = step.get("dub") or {}
        lang = language_code(config.get("language"))
        data = {"langs": lang, "preserve_bg": "true" if config.get("preserveBackground") else
                "false"}
        if config.get("voiceId"):
            data["voice_id"] = config["voiceId"]
        if config.get("provider"):
            data["translation_provider"] = config["provider"]
        options = _dub_options(config)
        if options:
            data["xelto_options"] = json.dumps(options)
        name = f"{_safe(str(item.get('name', ''))) or 'clip'}.{audio_extension(audio)}"
        response = await self._request(  # type: ignore[attr-defined]
            "POST", "/batch/enqueue", data=data,
            files={"video": (name, audio, "application/octet-stream")})
        job_id = response.json().get("job_id")
        if not isinstance(job_id, str) or not job_id:
            raise StepFailed(INCOMPLETE)
        settled = False
        try:
            while True:
                job = (await self._request("GET", f"/batch/jobs/{job_id}")).json()  # type: ignore[attr-defined]
                status = job.get("status")
                if status == "done":
                    break
                if status in ("failed", "cancelled"):
                    settled = True
                    raise StepFailed(job.get("error") or DUB_FAILED)
                await asyncio.sleep(DUB_POLL_S)
            settled = True
            track = await self._request("GET", f"/batch/download/{job_id}/{lang}")  # type: ignore[attr-defined]
            return track.content
        finally:
            await self._release_batch(job_id, cancel=not settled)

    async def _release_batch(self, job_id: str, cancel: bool) -> None:
        """Stop the batch job if the step did not finish, then remove its files."""
        with contextlib.suppress(Exception):
            if cancel:
                await self._request("POST", f"/batch/jobs/{job_id}/cancel")  # type: ignore[attr-defined]
            await self._request("DELETE", f"/batch/jobs/{job_id}")  # type: ignore[attr-defined]

    async def audiobook(self, text: str, step: dict, item: dict, index: int) -> bytes:
        config = step.get("book") or {}
        language = config.get("language")
        body = {"text": text, "format": config.get("format", "mp3"),
                "language": None if not language or language == "Auto" else language,
                "default_voice": config.get("voiceId") or None}
        response = await self._request("POST", "/audiobook", json=body)  # type: ignore[attr-defined]
        done = None
        for event in _sse_events(response.text):
            if event.get("type") == "error":
                raise StepFailed(str(event.get("error") or INCOMPLETE)[:500])
            if event.get("type") == "done":
                done = event
        output = (done or {}).get("output")
        if not isinstance(output, str) or not output or (done or {}).get("failed_chapters"):
            raise StepFailed(INCOMPLETE)
        return (await self._request("GET", "/audio/" + quote(output))).content  # type: ignore[attr-defined]

    async def mix(self, audio: bytes, step: dict, item: dict, index: int) -> bytes:
        config = step.get("mix") or {}
        store = self._media.assets
        bed = await asyncio.to_thread(store.path, self._media.owner, config.get("assetId", "")) \
            if store is not None else None
        if bed is None:
            raise StepFailed(MIX_MISSING)
        gain = config.get("gainDb", DEFAULT_GAIN_DB)
        return await asyncio.to_thread(_mix_with_bed, audio, bed, float(gain),
                                       config.get("loop", True) is not False)

    async def export(self, value: str | bytes, step: dict, item: dict,
                     index: int) -> str | bytes:
        config = step.get("export") or {}
        if isinstance(value, str):
            data, extension, mode = value.encode("utf-8"), "txt", "file"
        else:
            data, extension, mode = value, audio_extension(value), "audio"
        base = (config.get("name") or "").strip() or self._media.workflow
        filename = output_name(base, str(item.get("name", "")), index,
                               extension)
        recorded = await self._request("POST", "/export/record", json={  # type: ignore[attr-defined]
            "filename": filename, "destination_path": f"workflow://{filename}", "mode": mode})
        export_id = recorded.json().get("id")
        store = self._media.exports
        if not isinstance(export_id, str) or store is None:
            raise StepFailed(INCOMPLETE)
        removed = await asyncio.to_thread(store.put, self._media.owner, export_id, filename, data)
        if removed:
            await asyncio.to_thread(_forget_exports, removed)
        return value

    async def import_document(self, name: str, data: bytes) -> str:
        response = await self._request(  # type: ignore[attr-defined]
            "POST", "/audiobook/import",
            files={"file": (name, data, "application/octet-stream")})
        text = response.json().get("text")
        if not isinstance(text, str) or not text.strip():
            raise StepFailed(INCOMPLETE)
        if len(text) > MAX_BOOK_CHARS:
            raise StepFailed(DOCUMENT_TOO_LONG)
        return text


def _forget_exports(export_ids: list[str]) -> None:
    """Drop the Exports rows of copies the size limit removed (the run's owner's rows:
    this runs under their identity, so the connection only reaches their rows)."""
    from core.db import db_conn

    with db_conn() as conn:
        conn.executemany("DELETE FROM export_history WHERE id = ?", [(i,) for i in export_ids])
