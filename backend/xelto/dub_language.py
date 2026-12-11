"""XELTO fork: spoken-language detection for dubbing (fork plan A1, A2).

Upstream took the language of the FIRST transcribed chunk. A long recording
that opens with music or an English intro was then labelled English even when
the rest was Polish; source == target skipped translation and the "English"
track came out in Polish. Here every chunk votes, weighted by the ASR's
language confidence and by how much speech the chunk holds.
"""
from __future__ import annotations

import logging

from fastapi import HTTPException

logger = logging.getLogger(__name__)

#: Below this share of the vote the detection is reported as uncertain.
CONFIDENT_SHARE = 0.6


def _base(code) -> str:
    return str(code or "").split("-")[0].strip().lower()


def _speech_seconds(part: dict, t0: float, t1: float) -> float:
    total = 0.0
    for item in part.get("chunks") or []:
        try:
            start, end = item["timestamp"]
            total += max(0.0, float(end) - float(start))
        except (KeyError, TypeError, ValueError):
            continue
    return total if total > 0 else max(0.0, float(t1) - float(t0))


class LanguageVotes:
    """Confidence- and speech-weighted vote over transcribed chunks."""

    def __init__(self) -> None:
        self.weights: dict[str, float] = {}
        self.first: str | None = None

    def add(self, part: dict, t0: float = 0.0, t1: float = 0.0) -> None:
        language = part.get("language")
        if not language or str(language).lower() in ("auto", "und"):
            return
        language = str(language)
        if self.first is None:
            self.first = language
        try:
            confidence = float(part.get("language_probability"))
        except (TypeError, ValueError):
            confidence = 1.0
        weight = max(confidence, 0.0) * _speech_seconds(part, t0, t1)
        self.weights[language] = self.weights.get(language, 0.0) + weight

    def result(self) -> tuple[str | None, float, str | None]:
        """(winning language, its share of the vote, first chunk's language)."""
        if not self.weights:
            return self.first, 0.0, self.first
        total = sum(self.weights.values())
        language = max(self.weights, key=self.weights.__getitem__)
        if total <= 0:
            return self.first, 0.0, self.first
        return language, self.weights[language] / total, self.first


def record(job: dict, result: tuple[str | None, float, str | None]) -> str | None:
    """Store the transcript language on the job; warn when it is doubtful."""
    language, share, first = result
    if not language:
        return None
    job["transcript_language"] = language
    # Always written, so a later detection clears an older warning even when
    # *job* is a dict of updates merged into the job afterwards.
    job["source_lang_warning"] = None
    if (first and _base(first) != _base(language)) or share < CONFIDENT_SHARE:
        job["source_lang_warning"] = {
            "language": language, "share": round(share, 3), "first_chunk": first,
        }
        logger.warning(
            "Spoken language vote: %s (share %.2f), first chunk said %s",
            language, share, first,
        )
    return language


def remember_source_language(job_id, code, get_job, save_job) -> bool:
    """Store the source language the editor translated from on the job (A4).

    The editor sends its source language with every translation. When the
    user changed it after preparation (wrong detection), the job must follow,
    or the generate-time check above would still judge the old language.
    Saves only on a real change; returns whether it changed.
    """
    language = str(code or "").strip()
    if not job_id or _base(language) in ("", "auto", "und", "unknown", "none"):
        return False
    job = get_job(job_id)
    if not job:
        return False
    # Auto keeps sending the detected language: that is no choice, so the job
    # (and its ASR hint) stays unpinned and its warning stays visible.
    if _base(job.get("source_lang_override") or job.get("source_lang")) == _base(language):
        return False
    job["source_lang_override"] = language
    job["source_lang"] = language
    job["source_lang_warning"] = None
    save_job(job_id, job)
    return True


def check_source_language(job: dict, lang_code: str) -> None:
    """Refuse a "translated" track whose speech is still the source language (A2).

    When the job's source language equals the track's target, no translation
    runs. If the transcript itself is in another language (vote from A1, or
    the platform's metadata for link imports), the track would be spoken in
    that other language, so stop with a reason the editor can show.
    """
    target = _base(lang_code)
    if not target or target == "und":
        return
    source = _base(job.get("source_lang_override") or job.get("source_lang"))
    if source != target:
        return
    detected = _base(job.get("transcript_language") or job.get("media_language"))
    if not detected or detected in ("auto", "und") or detected == target:
        return
    raise HTTPException(status_code=409, detail={
        "code": "dub_source_language_mismatch",
        "detected": detected,
        "target": target,
        "message": (
            f"The recording is spoken in '{detected}', but the source language is set to "
            f"'{target}', the same as this track. Set the source language, translate, "
            "then generate again."
        ),
    })
