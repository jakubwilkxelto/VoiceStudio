"""Voice isolator: the speech of a recording without its music and noise.

Dubbing separates vocals with Demucs, and upstream offers the same on its
ElevenLabs-compatible API, which stays admin-only here. These routes give the
page ``/voice-isolator`` the function for every signed-in user:

* ``GET  /audio-isolation/status``: can it run, is the model here, may the caller fetch it;
* ``POST /audio-isolation``: form ``audio`` (audio or video), ``format`` (wav/mp3),
  ``download_model``; answers with the file.

Nothing is kept on the server: upload, stems and result live in one temporary
directory that goes away once the answer is sent. The model is fetched only when
the caller asked for it, and in multi-user mode only by an administrator.
Registered in single- and multi-user mode alike (``xelto.install``).
"""
from __future__ import annotations

import asyncio
import logging
import os
import shutil
import tempfile

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from api.dependencies import consumer_generation, require_consumer_reads_admin_writes

logger = logging.getLogger("omnivoice.xelto")

router = APIRouter(dependencies=[Depends(require_consumer_reads_admin_writes)])
ROUTE = "/audio-isolation"

#: Demucs holds the whole decoded recording in memory.
MAX_SECONDS = 30 * 60
DECODE_TIMEOUT_S = 600.0
CHUNK = 1024 * 1024
FORMATS = {"wav": "audio/wav", "mp3": "audio/mpeg"}

_running: asyncio.Lock | None = None


def _one_at_a_time() -> asyncio.Lock:
    global _running
    if _running is None:
        _running = asyncio.Lock()
    return _running


def _fail(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _may_download() -> bool:
    """The owner of a single-user install, or a multi-user administrator."""
    from xelto.config import multiuser_enabled
    from xelto.identity import current_identity

    if not multiuser_enabled():
        return True
    identity = current_identity.get()
    return bool(identity and identity.is_admin)


async def _model_ready() -> bool:
    from api.routers.elevenlabs_compat import isolation_weights_cached

    return await asyncio.to_thread(isolation_weights_cached)


@router.get(ROUTE + "/status")
async def isolation_status():
    from services.video_voice_swap import separation_available

    available = separation_available()
    return {
        "available": available,
        "model_ready": available and await _model_ready(),
        "can_download": _may_download(),
        "max_seconds": MAX_SECONDS,
    }


async def _store(upload: UploadFile, directory: str) -> str:
    from core.media_types import media_upload_suffix

    suffix = media_upload_suffix(upload.filename, ".wav")
    if suffix is None:
        raise _fail(415, "isolation_unsupported", "Choose an audio or video file.")
    path = os.path.join(directory, f"upload{suffix}")
    with open(path, "wb") as target:
        while chunk := await upload.read(CHUNK):
            await asyncio.to_thread(target.write, chunk)
    return path


async def _ffmpeg(arguments: list[str]) -> tuple[int, bytes]:
    from services.ffmpeg_utils import find_ffmpeg, run_ffmpeg

    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise _fail(409, "isolation_ffmpeg_missing", "ffmpeg is not installed on this server.")
    code, _out, err = await run_ffmpeg(
        [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *arguments],
        timeout=DECODE_TIMEOUT_S)
    return code, err or b""


async def _decode(source: str, directory: str) -> str:
    """The recording as stereo WAV; refuses what has no speech to find or is too long."""
    import soundfile as sf

    from services.ffmpeg_utils import require_audio_stream, validate_media_source

    track = os.path.join(directory, "track.wav")
    try:
        await asyncio.to_thread(validate_media_source, source)
        await asyncio.to_thread(require_audio_stream, source)
        code, _err = await _ffmpeg(["-i", source, "-t", str(MAX_SECONDS + 1), "-vn",
                                    "-acodec", "pcm_s16le", "-ar", "44100", "-ac", "2", track])
        seconds = (await asyncio.to_thread(sf.info, track)).duration if code == 0 else 0.0
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 — unreadable media, whatever the probe calls it
        logger.info("voice isolator could not read an upload: %s", type(exc).__name__)
        seconds = 0.0
    if seconds <= 0:
        raise _fail(422, "isolation_unreadable",
                    "This file has no playable audio. Try another recording.")
    if seconds > MAX_SECONDS:
        raise _fail(413, "isolation_too_long",
                    f"The recording is longer than {MAX_SECONDS // 60} minutes. Split it first.")
    return track


def _download_name(filename: str | None, extension: str) -> str:
    from core.path_security import portable_filename

    stem = os.path.splitext(os.path.basename(filename or ""))[0] or "recording"
    return portable_filename(f"{stem}_voice.{extension}", f"voice.{extension}")


@router.post(ROUTE)
@consumer_generation
async def isolate_voice(
    audio: UploadFile = File(...),
    format: str = Form("wav"),
    download_model: bool = Form(False),
):
    from services.video_voice_swap import separate_vocals, separation_available

    if format not in FORMATS:
        raise _fail(422, "isolation_format", "The format must be wav or mp3.")
    if not separation_available():
        raise _fail(409, "isolation_unavailable", "Voice isolation is missing from this install.")
    if not await _model_ready():
        if not _may_download():
            raise _fail(403, "isolation_ask_admin",
                        "An administrator has to download the voice isolation model first.")
        if not download_model:
            raise _fail(409, "isolation_model_missing",
                        "The voice isolation model is not downloaded yet.")
    directory = tempfile.mkdtemp(prefix="xelto-isolate-")
    try:
        track = await _decode(await _store(audio, directory), directory)
        async with _one_at_a_time():
            stems = await separate_vocals(track, directory, offline=not download_model)
        if stems is None:
            raise _fail(500, "isolation_failed",
                        "The voice could not be separated. Try again or use another recording.")
        result = stems[0]
        if format == "mp3":
            result = os.path.join(directory, "voice.mp3")
            code, _err = await _ffmpeg(["-i", stems[0], "-codec:a", "libmp3lame",
                                        "-b:a", "192k", result])
            if code != 0:
                raise _fail(500, "isolation_failed", "The result could not be saved as MP3.")
    except BaseException:
        shutil.rmtree(directory, ignore_errors=True)
        raise
    return FileResponse(result, media_type=FORMATS[format],
                        filename=_download_name(audio.filename, format),
                        background=BackgroundTask(shutil.rmtree, directory, ignore_errors=True))
