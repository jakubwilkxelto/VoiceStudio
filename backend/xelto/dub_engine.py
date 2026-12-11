"""XELTO fork: the TTS engine as part of a dub segment's fingerprint (fork plan D1).

Upstream's fingerprint covered text, voice and settings but not the engine,
so after switching engines a partial regen ("Regen changed") judged every
line fresh and spliced audio rendered by the previous engine into the mix.
"""
from __future__ import annotations

#: Engine whose hashes stay unchanged, so existing projects of the default
#: engine are not re-rendered after this fix.
DEFAULT_ENGINE = "omnivoice"


def dub_engine_key() -> str:
    """Active engine id, plus the model it would load when that is a preference."""
    from services.tts_backend import active_backend_id, get_backend_class

    engine_id = active_backend_id()
    try:
        identity = get_backend_class(engine_id).configured_identity()
    except Exception:  # noqa: BLE001 — unknown engine: its id alone still separates it
        identity = None
    return f"{engine_id}:{identity}" if identity else engine_id


def engine_payload(engine: str | None) -> dict:
    """Fingerprint fields for *engine*; empty for the default engine."""
    if not engine or engine == DEFAULT_ENGINE:
        return {}
    return {"engine": str(engine)}
