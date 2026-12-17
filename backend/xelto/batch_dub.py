"""Batch dubbing on par with the Dubbing editor (fork plan batch-and-elevenlabs-ui).

Upstream's batch queue runs its own pipeline (``api.routers.batch``), so fixes
made for the editor never reached it, nor the workflow "Dubbing" step that uses
the same queue. The hooks here add:

- the spoken language from a vote over samples of the whole recording, or the
  one the user chose, and a stop when an uncertain detection would leave a track
  untranslated (same idea as :mod:`xelto.dub_language`);
- the voice's per-language reference clip (:mod:`xelto.profile_variants`);
- lines longer than their slot sped up instead of cut off;
- translation quality, style instructions and glossary per job.

A job without options behaves as before except for the fixes themselves. The
options travel as one JSON form field (``xelto_options``) and are kept in the
job's queue record, so a restart does not lose them.
"""
from __future__ import annotations

import json
import logging
import math
import os
import shutil

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.dependencies import consumer_generation, require_consumer_reads_admin_writes
from xelto.dub_language import CONFIDENT_SHARE, LanguageVotes, _base, record

logger = logging.getLogger("omnivoice.xelto")

router = APIRouter(dependencies=[Depends(require_consumer_reads_admin_writes)])
ROUTE = "/batch/source-language/{job_id}"

#: The job key holding the validated options.
KEY = "xelto_options"

QUALITIES = ("fast", "autofit", "cinematic")
MAX_OPTIONS_CHARS = 200_000
MAX_INSTRUCTIONS = 5000
MAX_TERMS = 200
MAX_TERM_CHARS = 300

#: Language samples: how many, how long, and the shortest recording worth it
#: (Whisper already hears the first 30 s of a short one).
PROBES = 5
PROBE_S = 20.0
PROBE_MIN_DURATION_S = 90.0

#: A line may run into the pause after it, but never closer than this to the
#: next line and by no more than this much.
NEXT_LINE_GAP_S = 0.05
MAX_BORROW_S = 1.0
#: Faster than this is audibly rushed: the job says so.
RUSHED = 1.5

UNCERTAIN_MESSAGE = (
    "The spoken language could not be recognized reliably ({detected} is only a guess), and it is "
    "the same as a target language, so that track could come out untranslated. Choose the spoken "
    "language and run the job again."
)


class SourceLanguageUncertain(ValueError):
    """The detected language equals a target, but the detection is a guess."""


# ── options ────────────────────────────────────────────────────────────────

def _text(value, limit: int, what: str) -> str:
    if not isinstance(value, str) or len(value.strip()) > limit:
        raise ValueError(f"{what} must be text of at most {limit} characters.")
    return value.strip()


def source_language(value) -> str:
    from services.dub_language import DUB_SOURCE_LANG_CODES

    code = value.strip().lower() if isinstance(value, str) else ""
    if code not in DUB_SOURCE_LANG_CODES:
        raise ValueError("Choose a supported spoken language.")
    return code


def _glossary(value) -> list[dict]:
    if not isinstance(value, list) or len(value) > MAX_TERMS:
        raise ValueError(f"A glossary is a list of at most {MAX_TERMS} terms.")
    terms = []
    for item in value:
        if not isinstance(item, dict):
            raise ValueError("A glossary term needs a source and a target.")
        term = {key: _text(item.get(key) or "", MAX_TERM_CHARS, "A glossary term")
                for key in ("source", "target", "note", "lang")}
        if not term["source"] or not term["target"]:
            raise ValueError("A glossary term needs a source and a target.")
        terms.append({key: text for key, text in term.items() if text})
    return terms


def clean_options(data) -> dict | None:
    """Validated options without the defaults; ``None`` when nothing is set."""
    if data is None:
        return None
    if not isinstance(data, dict):
        raise ValueError("Batch options must be an object.")
    out: dict = {}
    if data.get("source_lang"):
        out["source_lang"] = source_language(data["source_lang"])
    quality = data.get("quality") or "fast"
    if quality not in QUALITIES:
        raise ValueError("Unknown translation quality.")
    if quality != "fast":
        out["quality"] = quality
    if data.get("instructions"):
        out["instructions"] = _text(data["instructions"], MAX_INSTRUCTIONS, "Instructions")
    if data.get("glossary"):
        out["glossary"] = _glossary(data["glossary"])
    for key in ("auto_glossary", "reflect"):
        if data.get(key) is not None:
            if not isinstance(data[key], bool):
                raise ValueError(f"{key} must be true or false.")
            out[key] = data[key]
    return {key: value for key, value in out.items() if value != ""} or None


def parse_options(raw: str | None) -> dict | None:
    """The ``xelto_options`` form field; a bad one is refused before the upload is kept."""
    if not raw or not raw.strip():
        return None
    try:
        if len(raw) > MAX_OPTIONS_CHARS:
            raise ValueError("The batch options are too long.")
        return clean_options(json.loads(raw))
    except ValueError as exc:  # json.JSONDecodeError included
        message = "The batch options are not valid JSON." if isinstance(
            exc, json.JSONDecodeError) else str(exc)
        raise HTTPException(status_code=422, detail=message) from None


def restored_options(saved) -> dict | None:
    """Options from a queue record. Unreadable ones must not drop the job."""
    try:
        return clean_options(saved)
    except ValueError:
        logger.warning("Ignored unreadable options of a restored batch job")
        return None


def _options(job: dict) -> dict:
    return job.get(KEY) or {}


# ── spoken language ────────────────────────────────────────────────────────

def _probe_starts(duration: float) -> list[float]:
    if not math.isfinite(duration) or duration < PROBE_MIN_DURATION_S:
        return []
    step = (duration - PROBE_S) / (PROBES - 1)
    return [index * step for index in range(PROBES)]


def _vote(backend, audio_path: str, duration: float) -> LanguageVotes:
    """Ask the recognizer for the language of samples spread over the recording."""
    import soundfile as sf

    votes = LanguageVotes()
    sample = os.path.join(os.path.dirname(audio_path), "language-probe.wav")
    try:
        for start in _probe_starts(duration):
            with sf.SoundFile(audio_path) as source:
                rate = source.samplerate
                source.seek(min(int(start * rate), len(source)))
                audio = source.read(int(PROBE_S * rate))
            if not len(audio):
                continue
            sf.write(sample, audio, rate)
            result = backend.transcribe(sample, word_timestamps=False)
            # A silent or music-only sample has no text, so nothing to vote on.
            if result.get("chunks") or result.get("segments"):
                votes.add(result, 0.0, len(audio) / rate)
    except Exception:  # noqa: BLE001 — samples only improve detection
        logger.warning("Language samples failed; using the whole-file detection", exc_info=True)
    finally:
        if os.path.exists(sample):
            os.remove(sample)
    return votes


def transcribe(backend, audio_path: str, duration: float, job: dict) -> dict:
    """``backend.transcribe`` of the whole file in the right language.

    The language is the user's choice, else the winner of the sample vote. It is
    passed to recognizers that take one; the returned ``language`` is always the
    one chosen here. Blocking: runs on the batch job's recognition worker.
    """
    from services.asr_backend import transcribe_request_kwargs
    from services.dub_language import asr_source_language

    chosen = _options(job).get("source_lang")
    votes = LanguageVotes() if chosen else _vote(backend, audio_path, float(duration or 0.0))
    voted, share, _first = votes.result()
    language = chosen or voted
    kwargs = transcribe_request_kwargs(
        backend, {"language": asr_source_language(language, getattr(backend, "id", None))}
    ) if language else {}
    result = dict(backend.transcribe(audio_path, word_timestamps=True, **kwargs))
    job["xelto_language_uncertain"] = False
    if chosen:
        result["language"] = chosen
        return result
    if voted and share > 0:
        result["language"] = voted
        record(job, votes.result())
        job["xelto_language_uncertain"] = share < CONFIDENT_SHARE
    else:
        probability = result.get("language_probability")
        job["xelto_language_uncertain"] = (
            isinstance(probability, (int, float)) and probability < CONFIDENT_SHARE)
    return result


def check_source_language(job: dict, source_lang: str | None) -> None:
    """Stop a job whose language is unknown, or a guess that skips a translation.

    ``setup_required`` lets the page offer a language picker next to Retry.
    """
    targets = {_base(lang) for lang in job.get("langs") or []}
    uncertain = bool(
        source_lang and job.get("xelto_language_uncertain") and _base(source_lang) in targets)
    if source_lang and not uncertain:
        return
    job["setup_required"] = {"kind": "source_language", "detected": source_lang or None}
    if uncertain:
        raise SourceLanguageUncertain(UNCERTAIN_MESSAGE.format(detected=source_lang))


# ── voice and translation ──────────────────────────────────────────────────

def voice_for_language(voice: dict, profile_id, language: str, backend, batch_dir: str) -> dict:
    """The job's voice with the profile's recording in ``language``, when it has one."""
    from xelto.profile_variants import variant_for

    if not getattr(backend, "supports_cloning", False):
        return voice
    found = variant_for(profile_id, language)
    if not found:
        return voice
    path, text = found
    # Every line reads the clip again; a copy keeps a long job going when the
    # user replaces or deletes the variant meanwhile.
    copy = os.path.join(batch_dir, f"voice_{_base(language)}{os.path.splitext(path)[1]}")
    shutil.copyfile(path, copy)
    return {**voice, "ref_audio": copy, "ref_text": text or None}


def translate_options(job: dict, target_lang: str) -> dict:
    """``TranslateRequest`` fields for this job: upstream's ``fast`` without options."""
    options = _options(job)
    fields: dict = {"quality": options.get("quality", "fast")}
    if options.get("instructions"):
        fields["translation_instructions"] = options["instructions"]
    terms = [{"source": term["source"], "target": term["target"], "note": term.get("note", "")}
             for term in options.get("glossary") or []
             if not term.get("lang") or term["lang"].lower() == target_lang.lower()]
    if terms:
        fields["glossary"] = terms
    for key in ("auto_glossary", "reflect"):
        if key in options:
            fields[key] = options[key]
    return fields


def slot_fields(job: dict, segment: dict) -> dict:
    """The line's time slot, which the Autofit and Cinematic passes fit the text to."""
    if _options(job).get("quality", "fast") == "fast":
        return {}
    slot = float(segment.get("end") or 0.0) - float(segment.get("start") or 0.0)
    return {"slot_seconds": round(slot, 3)} if slot > 0 else {}


# ── fitting a line to its slot ─────────────────────────────────────────────

def _room_s(segments: list[dict], index: int, duration: float) -> float:
    """Seconds line ``index`` may take: its slot plus part of the pause after it."""
    start = float(segments[index].get("start") or 0.0)
    end = float(segments[index].get("end") or 0.0)
    following = [float(segment.get("start") or 0.0) for segment in segments[index + 1:]]
    limit = min(following) - NEXT_LINE_GAP_S if following else float(duration or end)
    return max(end, min(limit, end + MAX_BORROW_S)) - start


async def fit_speech(audio, sr: int, segments: list[dict], index: int, duration: float,
                     job: dict, lang: str) -> tuple:
    """``(audio, samples)`` for the mix: the whole line within the samples it may use.

    Upstream cut whatever ran past the slot, losing the end of the sentence.
    Here trailing silence goes first, then the pause before the next line is
    used, and only then is the speech sped up at the same pitch.
    """
    import torch

    from services.audio_dsp import trim_trailing_silence

    segment = segments[index]
    slot = int((segment.get("end", 0) - segment.get("start", 0)) * sr)
    if audio.shape[-1] <= slot:
        return audio, slot
    audio = trim_trailing_silence(audio, sr, keep_tail_s=0.1)
    room = max(slot, int(_room_s(segments, index, duration) * sr))
    length = audio.shape[-1]
    if length <= room:
        return audio, max(slot, length)
    from services.ffmpeg_utils import _pitch_preserving_stretch

    try:
        fitted = await _pitch_preserving_stretch(audio, room, sr)
    except Exception:  # noqa: BLE001 — as in dub_generate: pitch shifts, words stay
        logger.warning("Pitch-preserving stretch failed; resampling the line", exc_info=True)
        fitted = torch.nn.functional.interpolate(
            audio.unsqueeze(0), size=room, mode="linear", align_corners=False).squeeze(0)
    if length / room > RUSHED:
        job.setdefault("warnings", []).append(
            f"Segment {index + 1} of the {lang} track is {length / room:.1f}x faster than "
            "natural to fit its time slot."
        )
    return fitted, room


# ── choosing the language after a failure ──────────────────────────────────

class SourceLanguageChoice(BaseModel):
    language: str = Field(..., min_length=1, max_length=40)


@router.post(ROUTE)
@consumer_generation
def choose_source_language(job_id: str, body: SourceLanguageChoice):
    """Set the spoken language of a stopped job; the client then retries it."""
    from api.routers import batch

    job = batch._jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    if job["status"] not in ("failed", "cancelled"):
        raise HTTPException(409, f"Job is {job['status']}, its language cannot change now")
    try:
        language = source_language(body.language)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    job[KEY] = {**_options(job), "source_lang": language}
    return {"source_lang": language}
