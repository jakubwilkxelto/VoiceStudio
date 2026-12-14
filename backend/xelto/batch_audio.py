"""Batch dubbing of an audio-only file (fork G4.1).

Upstream's batch queue accepts audio uploads (``media_upload_suffix``) but its
last stage always muxes the dub into the source's picture (``-map 0:v``), so
a wav or mp3 fails there after all the ASR and synthesis work. For a source
without a video stream this writes the result as audio instead:
``output_{lang}.wav``, the dubbed track laid over the original audio when the
job keeps the background, else the dubbed track alone. ``download_batch_output``
then serves it as audio. Workflow dubbing steps rely on it; the Batch page gets
the same fix.
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess

logger = logging.getLogger("omnivoice.xelto")

MEDIA_TYPES = {".wav": "audio/wav", ".mp4": "video/mp4"}


def has_video_stream(path: str) -> bool | None:
    """Whether ``path`` holds a real video stream (cover art does not count);
    ``None`` when no probe could tell, and the upstream mux then runs as before.
    Never raises: a probe must not replace the pipeline's own error."""
    try:
        return _probe_video_stream(path)
    except Exception:  # noqa: BLE001
        logger.debug("video-stream probe failed", exc_info=True)
        return None


def _probe_video_stream(path: str) -> bool | None:
    from services.ffmpeg_utils import find_ffmpeg, find_ffprobe, local_inputs_only

    if not os.path.isfile(path):
        return None
    ffprobe = find_ffprobe()
    if ffprobe:
        try:
            proc = subprocess.run(
                local_inputs_only([ffprobe, "-v", "error", "-select_streams", "V",
                                   "-show_entries", "stream=index", "-of", "csv=p=0", path],
                                  tool="ffprobe"),
                capture_output=True, timeout=60, check=False,
            )
            if proc.returncode == 0:
                return bool(proc.stdout.strip())
        except (OSError, subprocess.SubprocessError):
            pass
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return None
    # No ffprobe: ``ffmpeg -i`` lists the streams on stderr, as upstream's
    # ``has_audio_stream`` reads them.
    try:
        proc = subprocess.run(
            local_inputs_only([ffmpeg, "-hide_banner", "-nostdin", "-i", path], tool="ffmpeg"),
            capture_output=True, timeout=60, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    streams = [line for line in proc.stderr.decode("utf-8", errors="replace").splitlines()
               if line.strip().startswith("Stream #")]
    if not streams:
        return None
    return any(": Video:" in line and "attached pic" not in line for line in streams)


def audio_only_output(ffmpeg: str, source: str, track: str, batch_dir: str, lang: str,
                      preserve_bg: bool) -> str | None:
    """Write the audio result for a source without video; ``None`` for any other source.

    Blocking (ffmpeg); call it from a worker thread.
    """
    if has_video_stream(source) is not False:
        return None
    from services.ffmpeg_utils import bed_mix_filter, local_inputs_only

    output = os.path.join(batch_dir, f"output_{lang}.wav")
    if not preserve_bg:
        shutil.copyfile(track, output)
        return output
    subprocess.run(
        local_inputs_only([ffmpeg, "-y", "-i", source, "-i", track, "-filter_complex",
                           bed_mix_filter("0:a", "1:a", out="out", duration="first"),
                           "-map", "[out]", "-c:a", "pcm_s16le", output]),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=600, check=True,
    )
    return output


def download_kind(path: str, filename: str) -> tuple[str, str]:
    """The download's name and media type, from the output actually written."""
    extension = os.path.splitext(path)[1].lower()
    if extension == ".mp4":
        return filename, "video/mp4"
    return os.path.splitext(filename)[0] + extension, MEDIA_TYPES.get(extension,
                                                                      "application/octet-stream")
