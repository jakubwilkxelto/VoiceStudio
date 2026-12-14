"""Picker language names to the codes ``/dub/translate`` takes.

Workflow steps save the picker's label ("Polish", "Portuguese (Portugal)"), and
the editor converts it when it calls the route (``workflow-operations.ts``
``languageCode``). ``languages.json`` is generated from the editor's tables;
``xelto/workflow-languages.test.ts`` fails when they drift apart.
"""
from __future__ import annotations

import json
from functools import cache
from pathlib import Path


@cache
def _tables() -> tuple[dict[str, str], dict[str, str]]:
    data = json.loads((Path(__file__).with_name("languages.json")).read_text("utf-8"))
    return data["targets"], data["variants"]


def language_code(language: str | None, regional: bool = False) -> str | None:
    """A regional choice is its BCP-47 tag as a target and its base code as a source."""
    if not language:
        return language
    targets, variants = _tables()
    dialect = variants.get(language)
    if dialect:
        return dialect if regional else dialect.split("-")[0]
    return targets.get(language) or language
