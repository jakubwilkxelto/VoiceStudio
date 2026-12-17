"""Per-language reference clips for a voice profile (fork plan V3).

A profile has one reference clip, and every cloning engine speaks other
languages from it cross-lingually. The accent of that clip leaks into the other
languages, so a voice that must sound native in Polish, English and Czech can
carry an extra recording per language. Generation in that language conditions
on the variant instead of the base clip; every other language keeps the base.

Storage lives next to the profile's own files in ``VOICES_DIR``, not in a
table, so it works in single-user mode too (the fork's migration chain only runs
in multi-user mode) and needs no upstream schema change:

* ``{profile_id}.variants.json``: ``{"cs": {"file": ..., "ref_text": ..., "created_at": ...}}``
* ``{profile_id}-var-{lang}-{hex8}{ext}``: the clips.

The ``{profile_id}`` prefix makes the multi-user file guard and the profile
resolver treat every file as the profile owner's. The routes sit under
``/profiles*`` (USER) and ``{profile_id}`` is checked against its owner by the
gate; rows of other users are invisible through the scoped views, so the
existence check here also answers 404 for them.

Routes (registered in every mode by ``xelto.install``):

* ``GET    /profiles/{profile_id}/variants``
* ``POST   /profiles/{profile_id}/variants``             form: language, ref_audio, ref_text?
* ``GET    /profiles/{profile_id}/variants/{language}/audio``
* ``DELETE /profiles/{profile_id}/variants/{language}``
* ``GET    /profiles-variants``                          {profile_id: [languages]} of visible profiles
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import threading
import time
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from api.dependencies import consumer_generation, require_consumer_reads_admin_writes

logger = logging.getLogger("omnivoice.xelto.variants")

router = APIRouter(dependencies=[Depends(require_consumer_reads_admin_writes)])

ROUTES = (
    "/profiles/{profile_id}/variants",
    "/profiles/{profile_id}/variants/{language}",
    "/profiles/{profile_id}/variants/{language}/audio",
    "/profiles-variants",
)

_PROFILE_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
_LANG_RE = re.compile(r"[a-z]{2,3}")
_INDEX_SUFFIX = ".variants.json"
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()

_NOT_FOUND = "That voice profile doesn't exist. It may have been deleted from another tab."


# ── storage ────────────────────────────────────────────────────────────────

def _voices_dir() -> str:
    from core.config import VOICES_DIR

    return VOICES_DIR


def _lock(profile_id: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(profile_id, threading.Lock())


def _index_path(profile_id: str) -> str:
    return os.path.join(_voices_dir(), f"{profile_id}{_INDEX_SUFFIX}")


def _read(profile_id: str) -> dict[str, dict]:
    if not _PROFILE_ID_RE.fullmatch(profile_id or ""):
        return {}
    try:
        with open(_index_path(profile_id), encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        logger.warning("unreadable voice variants for %s: %s", profile_id, exc)
        return {}
    if not isinstance(data, dict):
        return {}
    return {
        lang: entry for lang, entry in data.items()
        if _LANG_RE.fullmatch(str(lang)) and isinstance(entry, dict) and entry.get("file")
    }


def _write(profile_id: str, data: dict[str, dict]) -> None:
    path = _index_path(profile_id)
    if not data:
        with contextlib.suppress(FileNotFoundError):
            os.remove(path)
        return
    tmp = f"{path}.part"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, path)


def _clip_path(profile_id: str, filename: str) -> Optional[str]:
    """A variant clip strictly inside VOICES_DIR and named for its profile."""
    if not filename or os.path.basename(filename) != filename:
        return None
    if not filename.startswith(f"{profile_id}-var-"):
        return None
    root = os.path.realpath(_voices_dir())
    path = os.path.realpath(os.path.join(root, filename))
    return path if path.startswith(root + os.sep) else None


def _remove_clip(profile_id: str, filename: str) -> None:
    path = _clip_path(profile_id, filename)
    if path:
        with contextlib.suppress(FileNotFoundError):
            os.remove(path)


# ── language ───────────────────────────────────────────────────────────────

def normalize_language(language: object) -> Optional[str]:
    """ISO code for a picker name, tag or code (``"Czech"``, ``"cs-CZ"`` → ``cs``); None for Auto."""
    if not isinstance(language, str) or not language.strip():
        return None
    from services.tts_backend import TTSBackend

    # The engines' own normalizer (picker names, region tags, aliases). It
    # reads no instance state, so it runs unbound.
    code = TTSBackend._normalize_language_code(None, language)  # type: ignore[arg-type]
    if not code:
        return None
    head = code.replace("_", "-").split("-", 1)[0].lower()
    return head if _LANG_RE.fullmatch(head) else None


# ── lookup used by every synthesis path ────────────────────────────────────

def variant_for(profile_id: object, language: object) -> Optional[tuple[str, str]]:
    """``(clip path, transcript)`` of the profile's variant for ``language``, else None."""
    if not isinstance(profile_id, str) or not _PROFILE_ID_RE.fullmatch(profile_id):
        return None
    code = normalize_language(language)
    if not code:
        return None
    entry = _read(profile_id).get(code)
    if not entry:
        return None
    path = _clip_path(profile_id, str(entry["file"]))
    if not path or not os.path.isfile(path):
        return None
    return path, str(entry.get("ref_text") or "")


def apply_to_conditioning(row, out: dict) -> dict:
    """Hook for ``_resolve_profile_conditioning``: the variant replaces the reference.

    It beats a locked take and a rendered design sample for its language. A
    design request that diverges from its profile designs anew and has no
    reference, so it is left alone.
    """
    if out.get("diverged"):
        return out
    try:
        profile_id = row["id"]
    except (KeyError, IndexError, TypeError):
        return out
    found = variant_for(profile_id, out.get("language"))
    if not found:
        return out
    path, ref_text = found
    out["ref_audio_path"] = path
    out["ref_text"] = ref_text or None
    # A transcript worked out for the variant must not be cached onto the
    # profile row, which describes the base clip.
    out["persist_ref_text"] = False
    out.pop("replace_ref_text", None)
    out.pop("ref_audio_file", None)
    out["xelto_variant"] = normalize_language(out.get("language"))
    return out


def apply_to_ref(profile_id: object, language: object, ref_audio, ref_text):
    """Hook for paths that resolve ``(ref_audio, ref_text)`` themselves (dubbing)."""
    found = variant_for(profile_id, language)
    if not found:
        return ref_audio, ref_text
    path, text = found
    return path, (text or None)


def apply_to_kwargs(profile_id: object, kw: dict) -> dict:
    """Hook for paths that build engine kwargs (``/v1/audio/speech``, ``/ws/tts``)."""
    found = variant_for(profile_id, kw.get("language"))
    if found:
        kw["ref_audio"], text = found
        if text:
            kw["ref_text"] = text
        else:
            kw.pop("ref_text", None)
    return kw


def remove_all(profile_id: str) -> None:
    """Delete a profile's variant clips and index (the profile was deleted)."""
    if not _PROFILE_ID_RE.fullmatch(profile_id or ""):
        return
    with _lock(profile_id):
        for entry in _read(profile_id).values():
            _remove_clip(profile_id, str(entry["file"]))
        _write(profile_id, {})
        # Clips an interrupted write left without an index entry.
        with contextlib.suppress(OSError):
            for name in os.listdir(_voices_dir()):
                if name.startswith(f"{profile_id}-var-"):
                    _remove_clip(profile_id, name)


def install_delete_cleanup() -> None:
    """Remove variants when upstream deletes a profile.

    ``DELETE /profiles/{id}`` emits ``("profiles", {"action": "deleted"})``
    after its commit; ``core.event_bus.emit`` is looked up at call time, so
    wrapping it reaches the route without a hook in upstream code.
    """
    from core import event_bus

    original = event_bus.emit
    if getattr(original, "__xelto_wrapped__", False):
        return

    def emit(kind, payload=None):
        original(kind, payload)
        if kind == "profiles" and isinstance(payload, dict) and payload.get("action") == "deleted":
            try:
                remove_all(str(payload.get("id") or ""))
            except Exception:  # noqa: BLE001 - cleanup must never fail the delete
                logger.warning("could not remove voice variants", exc_info=True)

    emit.__xelto_wrapped__ = True  # type: ignore[attr-defined]
    emit.__wrapped__ = original  # type: ignore[attr-defined]
    event_bus.emit = emit


# ── routes ─────────────────────────────────────────────────────────────────

def _require_profile(profile_id: str) -> None:
    from core.db import db_conn

    if not _PROFILE_ID_RE.fullmatch(profile_id or ""):
        raise HTTPException(status_code=404, detail=_NOT_FOUND)
    with db_conn() as conn:
        row = conn.execute("SELECT 1 FROM voice_profiles WHERE id=?", (profile_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail=_NOT_FOUND)


def _language_or_422(language: str) -> str:
    code = normalize_language(language)
    if not code:
        raise HTTPException(status_code=422, detail="Choose the language this recording is in.")
    return code


def _entry_out(profile_id: str, lang: str, entry: dict) -> dict:
    return {
        "language": lang,
        "ref_text": entry.get("ref_text") or "",
        "created_at": entry.get("created_at"),
        "audio_url": f"/profiles/{profile_id}/variants/{lang}/audio?v={entry.get('file')}",
    }


@router.get("/profiles/{profile_id}/variants")
async def list_variants(profile_id: str):
    _require_profile(profile_id)
    data = _read(profile_id)
    return [_entry_out(profile_id, lang, data[lang]) for lang in sorted(data)]


@router.get("/profiles-variants")
async def variant_index():
    """Variant languages of every profile the caller can see (one request for a list)."""
    from core.db import db_conn

    with db_conn() as conn:
        ids = [row["id"] for row in conn.execute("SELECT id FROM voice_profiles")]
    index = {}
    for profile_id in ids:
        langs = sorted(_read(profile_id))
        if langs:
            index[profile_id] = langs
    return index


@router.post("/profiles/{profile_id}/variants")
@consumer_generation
async def add_variant(
    profile_id: str,
    language: str = Form(...),
    ref_audio: UploadFile = File(...),
    ref_text: Optional[str] = Form(None),
):
    from api.routers import profiles as upstream

    _require_profile(profile_id)
    code = _language_or_422(language)
    ext = os.path.splitext(ref_audio.filename or "")[1].lower()
    if ext not in upstream._REF_AUDIO_EXTS:
        raise HTTPException(
            status_code=415,
            detail="Choose a supported audio file: WAV, MP3, M4A, FLAC, OGG, Opus, AAC, or WebM.",
        )
    filename = f"{profile_id}-var-{code}-{uuid.uuid4().hex[:8]}{ext}"
    path = _clip_path(profile_id, filename)
    if path is None:
        raise HTTPException(status_code=404, detail=_NOT_FOUND)
    os.makedirs(_voices_dir(), exist_ok=True)
    tmp = f"{path}.part"
    try:
        if await upstream._save_upload(ref_audio, tmp) < upstream._MIN_REF_AUDIO_BYTES:
            raise HTTPException(status_code=422, detail="The recording is empty or too short.")
        os.replace(tmp, path)
        if not await upstream._is_decodable_audio(path):
            from services.ffmpeg_utils import require_audio_stream

            await asyncio.to_thread(require_audio_stream, path)
            raise HTTPException(
                status_code=422,
                detail="That file could not be read as audio. Choose another recording.",
            )
        text = (ref_text or "").strip() or await upstream._auto_transcribe_reference(path)
    except BaseException:
        for leftover in (tmp, path):
            with contextlib.suppress(OSError):
                os.remove(leftover)
        raise
    with _lock(profile_id):
        # The profile may have been deleted while the clip uploaded.
        try:
            _require_profile(profile_id)
        except HTTPException:
            _remove_clip(profile_id, filename)
            raise
        data = _read(profile_id)
        previous = data.get(code)
        data[code] = {"file": filename, "ref_text": text, "created_at": time.time()}
        _write(profile_id, data)
    if previous:
        _remove_clip(profile_id, str(previous["file"]))
    from core import event_bus

    event_bus.emit("profiles", {"action": "updated", "id": profile_id})
    return _entry_out(profile_id, code, data[code])


@router.get("/profiles/{profile_id}/variants/{language}/audio")
async def variant_audio(profile_id: str, language: str):
    _require_profile(profile_id)
    entry = _read(profile_id).get(normalize_language(language) or "")
    path = _clip_path(profile_id, str(entry["file"])) if entry else None
    if not path or not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="This voice has no recording for that language.")
    return FileResponse(path)


@router.delete("/profiles/{profile_id}/variants/{language}")
@consumer_generation
async def delete_variant(profile_id: str, language: str):
    _require_profile(profile_id)
    code = _language_or_422(language)
    with _lock(profile_id):
        data = _read(profile_id)
        entry = data.pop(code, None)
        if entry is None:
            raise HTTPException(status_code=404, detail="This voice has no recording for that language.")
        _write(profile_id, data)
    _remove_clip(profile_id, str(entry["file"]))
    from core import event_bus

    event_bus.emit("profiles", {"action": "updated", "id": profile_id})
    return {"deleted": code}
