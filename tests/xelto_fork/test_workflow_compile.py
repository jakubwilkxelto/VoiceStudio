"""The server's workflow validation matches the editor's (fork G2).

A case with ``browser_error`` holds a server-only step (fork G2.2): the
editor refuses it with that code, the server judges it by ``error`` /
``steps`` like any other case.

``fixtures/workflow_compile.json`` is shared with
``electron/src/renderer/src/xelto/workflow-server-parity.test.ts``.
"""
import json
from pathlib import Path

import pytest

from xelto.workflows.compile import (
    WorkflowValidationError,
    compile_workflow,
    matches_condition,
    split_scripts,
    text_scripts,
)
from xelto.workflows.languages import language_code

FIXTURES = json.loads((Path(__file__).parent / "fixtures" / "workflow_compile.json")
                      .read_text("utf-8"))


def _compile(case):
    plan = compile_workflow(case["document"])
    scripts = None if plan.takes_audio else text_scripts(plan, None)
    return plan, scripts


@pytest.mark.parametrize("case", FIXTURES["cases"], ids=lambda c: c["name"])
def test_same_verdict_as_the_editor(case):
    if "error" in case:
        with pytest.raises(WorkflowValidationError) as caught:
            _compile(case)
        assert caught.value.code == case["error"]
        return
    plan, scripts = _compile(case)
    assert [s["id"] for s in plan.steps] == case["steps"]
    if "scripts" in case:
        assert len(scripts) == case["scripts"]


@pytest.mark.parametrize("case", FIXTURES["conditions"], ids=lambda c: f"{c['match']}:{c['value']}")
def test_conditions_match_like_the_editor(case):
    step = {"text": case["phrase"], "match": case["match"]}
    assert matches_condition(step, case["value"]) is case["result"]


def test_run_text_replaces_the_saved_clips():
    plan = compile_workflow(FIXTURES["cases"][0]["document"])
    assert [s["text"] for s in text_scripts(plan, "A\n---\nB\n---\nC")] == ["A", "B", "C"]
    with pytest.raises(WorkflowValidationError):
        text_scripts(plan, "   ")


def test_split_scripts_keeps_dashes_inside_a_line():
    assert [s["text"] for s in split_scripts("a --- b\n  ---  \nc")] == ["a --- b", "c"]


@pytest.mark.parametrize("document", [None, [], {"steps": "x", "connections": []},
                                      {"steps": [{"kind": "start"}], "connections": []},
                                      {"steps": [], "connections": ["x"]}])
def test_malformed_documents_are_a_graph_error(document):
    with pytest.raises(WorkflowValidationError) as caught:
        compile_workflow(document)
    assert caught.value.code == "graph"


@pytest.mark.parametrize("name, regional, code", [
    ("Polish", False, "pl"),
    ("English", True, "en"),
    ("Portuguese (Portugal)", True, "pt-PT"),
    ("Portuguese (Portugal)", False, "pt"),
    ("Uyghur", True, "ug"),
    ("xx-custom", False, "xx-custom"),
    (None, False, None),
])
def test_language_codes_match_the_editor(name, regional, code):
    assert language_code(name, regional) == code
