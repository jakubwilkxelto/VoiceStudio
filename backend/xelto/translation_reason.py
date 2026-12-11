"""XELTO fork: why the LLM translation engine is not ready (fork plan C1).

Upstream's engine list only says "not configured", and the dub menu showed
"Not installed" for the LLM engine even when a provider was set up and the
real cause was the disabled "Dub translation" skill. This adds the skill's
own reason (``disabled`` / ``no_provider`` / ``unconfigured``) so the menu
can say what to turn on.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

LLM_ENGINE = "openai"


def llm_reason(entry: dict, configured: bool) -> dict:
    """Extra engine-list fields: ``{"xelto_reason": ...}`` for an LLM engine that is not ready."""
    if entry.get("id") != LLM_ENGINE or configured:
        return {}
    try:
        from services import llm_skills

        reason = llm_skills.resolve_skill("dub_translation").reason
    except Exception:  # noqa: BLE001 — a probe must never break list_engines()
        logger.debug("dub_translation reason probe failed", exc_info=True)
        reason = None
    return {"xelto_reason": reason or "unconfigured"}
