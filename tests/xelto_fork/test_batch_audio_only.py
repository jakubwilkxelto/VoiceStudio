"""Batch dubbing of an audio-only file ends in audio, not a failed mux (fork G4.1)."""
from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

import pytest

from test_dub_batch_engine_selection import (  # noqa: F401 - fixtures used by name
    batch_job_env,
    fake_registry,
    no_omnivoice_model_manager,
)
from xelto import batch_audio


@pytest.mark.usefixtures("asr_model_installed")
def test_audio_only_batch_job_finishes_with_an_audio_output(
    batch_job_env, fake_registry, no_omnivoice_model_manager, monkeypatch,  # noqa: F811
):
    b, make_job = batch_job_env
    fake_registry("fake-batch-audio")
    monkeypatch.setenv("OMNIVOICE_TTS_BACKEND", "fake-batch-audio")
    commands: list[list[str]] = []

    def run(cmd, *a, **kw):
        commands.append([str(c) for c in cmd])
        if "0:v" in cmd:  # what ffmpeg does with a picture map on a file with none
            raise subprocess.CalledProcessError(1, cmd)

        class _Result:
            returncode = 0
            stdout = b""
            stderr = b"Duration: 00:00:02.00, start: 0.000000, bitrate: 1000 kb/s\n"

        return _Result()

    monkeypatch.setattr("subprocess.run", run)
    monkeypatch.setattr(batch_audio, "has_video_stream", lambda path: False)

    job = make_job("jobAudio")
    job["video_path"] = job["video_path"].replace(".mp4", ".wav")
    asyncio.run(b._run_batch_pipeline("jobAudio", job))

    output = job.get("outputs", {}).get("en")
    assert output and output.endswith("output_en.wav"), job.get("error")
    assert not any("0:v" in cmd for cmd in commands)


def test_a_source_with_video_keeps_the_upstream_mux(monkeypatch, tmp_path):
    monkeypatch.setattr(batch_audio, "has_video_stream", lambda path: True)
    assert batch_audio.audio_only_output("ffmpeg", "in.mp4", "t.wav", str(tmp_path), "en",
                                         True) is None
    monkeypatch.setattr(batch_audio, "has_video_stream", lambda path: None)
    assert batch_audio.audio_only_output("ffmpeg", "in.mp4", "t.wav", str(tmp_path), "en",
                                         True) is None


def test_without_background_the_dubbed_track_is_the_output(monkeypatch, tmp_path):
    monkeypatch.setattr(batch_audio, "has_video_stream", lambda path: False)
    track = tmp_path / "dubbed_en.wav"
    track.write_bytes(b"RIFFtrack")
    out = batch_audio.audio_only_output("ffmpeg", "in.wav", str(track), str(tmp_path), "en",
                                        False)
    assert Path(out).read_bytes() == b"RIFFtrack"


@pytest.mark.parametrize("path, name, expected", [
    ("/x/output_en.mp4", "talk_en.mp4", ("talk_en.mp4", "video/mp4")),
    ("/x/output_en.wav", "talk_en.mp4", ("talk_en.wav", "audio/wav")),
])
def test_download_names_the_file_it_serves(path, name, expected):
    assert batch_audio.download_kind(path, name) == expected


def _ffmpeg():
    from services.ffmpeg_utils import find_ffmpeg

    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        pytest.skip("ffmpeg not available")
    return ffmpeg


def _tone(ffmpeg: str, path: Path, seconds: float, freq: int, video: bool = False) -> None:
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
           "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={seconds}"]
    if video:
        cmd += ["-f", "lavfi", "-i", f"color=size=32x32:duration={seconds}", "-shortest"]
    subprocess.run(cmd + [str(path)], check=True, timeout=60)


def test_real_audio_file_is_mixed_to_wav(tmp_path):
    ffmpeg = _ffmpeg()
    source, track = tmp_path / "talk.mp3", tmp_path / "dubbed_en.wav"
    _tone(ffmpeg, source, 1.0, 220)
    _tone(ffmpeg, track, 0.5, 440)
    assert batch_audio.has_video_stream(str(source)) is False
    out = batch_audio.audio_only_output(ffmpeg, str(source), str(track), str(tmp_path), "en",
                                        True)
    assert out and Path(out).read_bytes()[:4] == b"RIFF"


@pytest.mark.parametrize("probe", ["ffprobe", "ffmpeg"])
def test_real_video_is_detected(tmp_path, monkeypatch, probe):
    ffmpeg = _ffmpeg()
    video = tmp_path / "clip.mp4"
    _tone(ffmpeg, video, 0.5, 220, video=True)
    audio = tmp_path / "clip.mp3"
    _tone(ffmpeg, audio, 0.5, 220)
    if probe == "ffmpeg":
        monkeypatch.setattr("services.ffmpeg_utils.find_ffprobe", lambda: None)
    assert batch_audio.has_video_stream(str(video)) is True
    assert batch_audio.has_video_stream(str(audio)) is False
