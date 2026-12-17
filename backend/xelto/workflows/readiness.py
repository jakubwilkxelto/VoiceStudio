"""Whether what a step needs is set up on this server (fork G6.4).

Asked by the canvas, which marks such steps, and before a run is queued, so a
missing model or provider is said at once instead of after an hour of dubbing.
"""
from __future__ import annotations

import logging

logger = logging.getLogger("omnivoice.xelto")

READY = {"ready": True, "reason": None}


def _llm() -> dict:
    from xelto.workflows.agent import skill_state

    return skill_state()


def _translate_llm() -> dict:
    from services.llm_skills import resolve_skill

    resolved = resolve_skill("dub_translation")
    return {"ready": resolved.ready, "reason": resolved.reason}


def _isolate() -> dict:
    from api.routers.elevenlabs_compat import isolation_weights_cached
    from services.video_voice_swap import separation_available

    if not separation_available():
        return {"ready": False, "reason": "unavailable"}
    return READY if isolation_weights_cached() else {"ready": False, "reason": "model_missing"}


def _sfx() -> dict:
    from api.routers.sfx import _status

    status = _status()
    return READY if status["available"] else {"ready": False, "reason": status["reason_code"]}


CHECKS = {"llm": _llm, "translate_llm": _translate_llm, "isolate": _isolate, "sfx": _sfx}


def check(need: str) -> dict:
    try:
        return CHECKS[need]()
    except Exception:  # noqa: BLE001 - a check that breaks must not block the step
        logger.warning("workflow readiness check %s failed", need, exc_info=True)
        return READY


def needs(step: dict) -> str | None:
    kind = step.get("kind")
    if kind == "translate" and step.get("provider") == "openai":
        return "translate_llm"
    return kind if kind in ("llm", "isolate", "sfx") else None


def first_missing(steps: list[dict]) -> str | None:
    """The need of the first step this server cannot serve (worker thread)."""
    seen: set[str] = set()
    for step in steps:
        need = needs(step)
        if need is None or need in seen:
            continue
        seen.add(need)
        if not check(need)["ready"]:
            return need
    return None
