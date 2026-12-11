"""Fork C1: the engine list says why the LLM translator is not ready."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services import llm_skills, translation_engines
from xelto.translation_reason import llm_reason


@pytest.mark.parametrize("reason", ["disabled", "no_provider", "unconfigured"])
def test_reason_comes_from_the_dub_translation_skill(monkeypatch, reason):
    monkeypatch.setattr(llm_skills, "resolve_skill", lambda _id: SimpleNamespace(reason=reason))
    assert llm_reason({"id": "openai"}, configured=False) == {"xelto_reason": reason}


def test_ready_or_other_engines_get_nothing():
    assert llm_reason({"id": "openai"}, configured=True) == {}
    assert llm_reason({"id": "argos"}, configured=False) == {}


def test_probe_failure_still_explains(monkeypatch):
    def boom(_id):
        raise RuntimeError("db")

    monkeypatch.setattr(llm_skills, "resolve_skill", boom)
    assert llm_reason({"id": "openai"}, configured=False) == {"xelto_reason": "unconfigured"}


def test_engine_list_carries_the_reason(monkeypatch):
    monkeypatch.setattr(translation_engines, "_llm_configured", lambda: (False, None))
    monkeypatch.setattr(llm_skills, "resolve_skill", lambda _id: SimpleNamespace(reason="disabled"))
    monkeypatch.delenv("TRANSLATE_BASE_URL", raising=False)
    monkeypatch.delenv("TRANSLATE_API_KEY", raising=False)
    llm = next(e for e in translation_engines.list_engines() if e["id"] == "openai")
    assert llm["xelto_reason"] == "disabled"
    assert llm["ready"] is False
