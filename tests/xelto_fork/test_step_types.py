"""``step_types.json`` says what the server compiler accepts (fork G5.1).

The editor draws connections and the "Step map" from that table
(``xelto/workflow-types.ts``); this test builds a small graph for every step
kind and input type and checks that ``compile_workflow`` agrees with it, so
the table cannot drift from the real rules.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from xelto.workflows.compile import WorkflowValidationError, compile_workflow

TABLE = json.loads((Path(__file__).resolve().parents[2] / "backend" / "xelto" / "workflows"
                    / "step_types.json").read_text("utf-8"))
STEPS = TABLE["steps"]
TYPES = TABLE["types"]

# Settings that make each kind valid on its own, so only the types decide.
CONFIG = {
    "speak": {"voiceId": "v"},
    "convert": {"voiceId": "v"},
    "translate": {"sourceLanguage": "Polish", "language": "English"},
    "condition": {"text": "yes"},
    "http": {"http": {"method": "POST", "url": "https://api.test"}},
    "mcp": {"mcp": {"server": "kb", "tool": "search", "arguments": "{}"}},
    "agent": {"text": "Summarise."},
    "dub": {"dub": {"language": "English"}},
    "audiobook": {"book": {"format": "mp3"}},
    "mix": {"mix": {"assetId": "bed"}},
    "llm": {"llm": {"preset": "summarize"}},
    "sfx": {"sfx": {"prompt": "A bell"}},
}

# How to make a value of each type before the step under test.
PRODUCERS = {
    "text": [("start", {"text": "Hi"})],
    "audio": [("audio", {"media": []})],
    "speech": [("start", {"text": "Hi"}), ("speak", CONFIG["speak"])],
    "book": [("start", {"text": "Hi"}), ("audiobook", CONFIG["audiobook"])],
}

# Steps that tell the output types apart by which of them accept it.
PROBES = ["translate", "normalize", "transcribe", "export"]


def _step(sid, kind, extra):
    return {"id": sid, "kind": kind, "position": {"x": 0, "y": 0}, "title": "", "text": "",
            "phone": "", **extra}


def _graph(chain: list[tuple[str, dict]]) -> dict:
    steps = [_step(f"s{i}", kind, extra) for i, (kind, extra) in enumerate(chain)]
    edges = []
    for a, b in zip(steps, steps[1:]):
        if a["kind"] == "condition":
            edges.append({"id": f"{a['id']}y", "source": a["id"], "target": b["id"],
                          "sourceHandle": "yes"})
            other = _step(f"{a['id']}n", "end", {})
            steps.append(other)
            edges.append({"id": f"{a['id']}n", "source": a["id"], "target": other["id"],
                          "sourceHandle": "no"})
        else:
            edges.append({"id": f"{a['id']}-{b['id']}", "source": a["id"], "target": b["id"]})
    return {"id": "w", "name": "W", "updatedAt": 0, "steps": steps, "connections": edges}


def _compiles(chain) -> bool:
    try:
        compile_workflow(_graph(chain))
    except WorkflowValidationError as exc:
        assert exc.code == "unsupported", exc.code
        return False
    return True


TESTED = [k for k, v in STEPS.items() if v["accepts"] and k != "end"]


@pytest.mark.parametrize("kind", TESTED + ["call"])
@pytest.mark.parametrize("value", TYPES)
def test_accepts_matches_the_compiler(kind, value):
    chain = PRODUCERS[value] + [(kind, CONFIG.get(kind, {})), ("end", {})]
    assert _compiles(chain) is (value in STEPS[kind]["accepts"])


def _signature(prefix) -> tuple[bool, ...]:
    return tuple(_compiles(prefix + [(probe, CONFIG.get(probe, {})), ("end", {})])
                 for probe in PROBES)


@pytest.mark.parametrize("kind", TESTED)
def test_output_matches_the_compiler(kind):
    spec = STEPS[kind]
    for value in spec["accepts"]:
        expected = value if spec["output"] == "same" else spec["output"]
        prefix = PRODUCERS[value] + [(kind, CONFIG.get(kind, {}))]
        assert _signature(prefix) == _signature(PRODUCERS[expected]), (kind, value)


def test_every_kind_the_editor_knows_is_in_the_table():
    editor = (Path(__file__).resolve().parents[2] / "electron" / "src" / "renderer" / "src"
              / "features" / "workflows" / "workflow-model.ts").read_text("utf-8")
    block = editor[editor.index("export const STEP_KINDS"):]
    block = block[:block.index("];")]
    import re

    kinds = set(re.findall(r"'([a-z]+)'", block))
    assert kinds == set(STEPS)


def test_inputs_and_the_end_are_where_they_belong():
    assert STEPS["start"]["output"] == "text" and STEPS["audio"]["output"] == "audio"
    assert set(STEPS["end"]["accepts"]) == set(TYPES)
    assert _compiles(PRODUCERS["book"] + [("end", {})])
