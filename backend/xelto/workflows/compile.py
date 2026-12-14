"""Validate a saved workflow before any side effect: a port of ``compileWorkflow``.

The editor (``features/workflows/workflow-runtime.ts``) validates a draft the
same way before a run in the browser; a server run must accept and refuse
exactly the same drafts, with the same codes, or a workflow that runs from the
editor would fail from a webhook. ``tests/xelto_fork/fixtures/workflow_compile``
holds shared cases that both test suites run.

Unlike the editor, the server never sees the browser's recordings, so the
input of a run (text or uploaded audio) is passed in rather than read from the
start step's ``media``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

CONDITION_BRANCHES = ("yes", "no")
# Server-only media steps (fork G4) and the value types each accepts. ``book`` is
# an audiobook file: only an export or the end takes it.
MEDIA_KINDS = {
    "dub": ("audio", "speech"),
    "audiobook": ("text",),
    "mix": ("audio", "speech"),
    "export": ("text", "audio", "speech", "book"),
}
INPUT_KINDS = ("start", "audio")
MAX_SCRIPTS = 50
MAX_SCRIPT_CHARS = 20_000
# A clip read from a document, or any clip of a workflow with an audiobook step
# (fork G4.2): a whole book, not a line to speak. Server only.
MAX_BOOK_CHARS = 2_000_000


class WorkflowValidationError(ValueError):
    """``code`` is one of the editor's (graph, unsupported, scripts, voice, media, language,
    condition) or a server-only step's own: ``http``, ``mcp``, ``agent``, ``dub``,
    ``audiobook``, ``mix``, ``export``, or ``document`` (a run's document input)."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass
class ExecutionPlan:
    steps: list[dict]  # every reachable step, the input node first, in walk order
    next: dict[str, str] = field(default_factory=dict)
    branches: dict[str, dict[str, str]] = field(default_factory=dict)

    @property
    def input(self) -> dict:
        return self.steps[0]

    @property
    def takes_audio(self) -> bool:
        return self.steps[0].get("kind") == "audio"

    def has(self, kind: str) -> bool:
        return any(step.get("kind") == kind for step in self.steps)


def _text(step: dict, key: str = "text") -> str:
    value = step.get(key)
    return value if isinstance(value, str) else ""


def matches_condition(step: dict, value: str) -> bool:
    """Case-insensitive, like the editor's ``toLowerCase`` (never locale-aware)."""
    phrase = _text(step).strip().lower()
    text = value.strip().lower()
    match = step.get("match")
    if match == "equals":
        return text == phrase
    if match == "starts":
        return text.startswith(phrase)
    if match == "ends":
        return text.endswith(phrase)
    return phrase in text


def compile_workflow(document: Any) -> ExecutionPlan:
    if not isinstance(document, dict):
        raise WorkflowValidationError("graph")
    raw_steps = document.get("steps")
    raw_edges = document.get("connections")
    if not isinstance(raw_steps, list) or not isinstance(raw_edges, list):
        raise WorkflowValidationError("graph")
    if not all(isinstance(s, dict) and isinstance(s.get("id"), str) for s in raw_steps):
        raise WorkflowValidationError("graph")
    if not all(isinstance(e, dict) for e in raw_edges):
        raise WorkflowValidationError("graph")
    steps: list[dict] = raw_steps
    edges: list[dict] = raw_edges
    starts = [s for s in steps if s.get("kind") in INPUT_KINDS]
    ids = {s["id"] for s in steps}
    if (len(starts) != 1 or len(ids) != len(steps)
            or any(e.get("source") not in ids or e.get("target") not in ids for e in edges)):
        raise WorkflowValidationError("graph")
    by_id = {s["id"]: s for s in steps}

    def leaving(step_id: str) -> list[dict]:
        return [e for e in edges if e.get("source") == step_id]

    for step in steps:
        entering = sum(1 for e in edges if e.get("target") == step["id"])
        if (entering != 0) if step.get("kind") in INPUT_KINDS else (entering == 0):
            raise WorkflowValidationError("graph")

    plan = ExecutionPlan(steps=[])
    entered: dict[str, str] = {}

    def walk(step: dict, value_type: str, path: frozenset[str]) -> None:
        # Iterative depth is bounded by the graph, which the editor caps far
        # below Python's recursion limit; a hostile document is cut off below.
        if len(path) > 500:
            raise WorkflowValidationError("graph")
        if step["id"] in path:
            raise WorkflowValidationError("graph")
        seen = entered.get(step["id"])
        if seen is not None:
            if seen != value_type:
                raise WorkflowValidationError("unsupported")
            return
        entered[step["id"]] = value_type
        plan.steps.append(step)
        out = leaving(step["id"])
        kind = step.get("kind")
        if kind == "end":
            if out:
                raise WorkflowValidationError("graph")
            return
        onward = path | {step["id"]}
        if kind == "condition":
            if value_type != "text":
                raise WorkflowValidationError("unsupported")
            if not _text(step).strip():
                raise WorkflowValidationError("condition")
            if len(out) != 2 or any(
                    sum(1 for e in out if e.get("sourceHandle") == branch) != 1
                    for branch in CONDITION_BRANCHES):
                raise WorkflowValidationError("graph")
            plan.branches[step["id"]] = {
                branch: next(e["target"] for e in out if e.get("sourceHandle") == branch)
                for branch in CONDITION_BRANCHES
            }
            for branch in CONDITION_BRANCHES:
                walk(by_id[plan.branches[step["id"]][branch]], value_type, onward)
            return
        if len(out) != 1 or out[0].get("sourceHandle"):
            raise WorkflowValidationError("graph")
        forward = value_type
        if kind in INPUT_KINDS:
            pass
        elif kind == "speak" and value_type == "text":
            forward = "speech"
        elif kind == "convert" and value_type in ("audio", "speech"):
            forward = "speech"
        elif kind == "transcribe" and value_type in ("audio", "speech"):
            forward = "text"
        elif kind == "translate" and value_type == "text":
            if (not step.get("sourceLanguage") or not step.get("language")
                    or step.get("language") == "Auto"):
                raise WorkflowValidationError("language")
        elif kind == "http" and value_type == "text":
            # Server only (fork G2.2): the editor's own runtime refuses this kind.
            from xelto.workflows.outbound import valid_http_config

            if not valid_http_config(step.get("http")):
                raise WorkflowValidationError("http")
        elif kind == "mcp" and value_type == "text":
            from xelto.workflows.mcp_client import valid_mcp_config

            if not valid_mcp_config(step.get("mcp")):
                raise WorkflowValidationError("mcp")
        elif kind == "agent" and value_type == "text":
            # Fork G2.3: the editor keeps this kind a draft; only the server runs it.
            from xelto.workflows.agent import valid_agent_config

            if not valid_agent_config(step):
                raise WorkflowValidationError("agent")
        elif kind in MEDIA_KINDS and value_type in MEDIA_KINDS[kind]:
            # Fork G4: dubbing, audiobook, mix and export run only on the server.
            from xelto.workflows.media import forward_type, valid_media_step

            if not valid_media_step(step):
                raise WorkflowValidationError(kind)
            forward = forward_type(kind, value_type)
        elif kind != "normalize" or value_type != "speech":
            raise WorkflowValidationError("unsupported")
        if kind in ("speak", "convert") and not _text(step, "voiceId").strip():
            raise WorkflowValidationError("voice")
        plan.next[step["id"]] = out[0]["target"]
        walk(by_id[out[0]["target"]], forward, onward)

    walk(starts[0], "audio" if starts[0].get("kind") == "audio" else "text", frozenset())
    if len(plan.steps) != len(steps):
        raise WorkflowValidationError("graph")
    if len(plan.steps) < 3:
        raise WorkflowValidationError("unsupported")
    return plan


def split_scripts(text: str) -> list[dict]:
    """The editor's text input: clips separated by a line holding only ``---``."""
    import re

    parts = re.split(r"^\s*---\s*$", text, flags=re.MULTILINE)
    return [{"name": str(i + 1), "text": part.strip()} for i, part in enumerate(parts)]


def text_scripts(plan: ExecutionPlan, override: str | None) -> list[dict]:
    """The clips a text workflow runs: the run's input, else the saved start step's.

    A workflow with an audiobook step takes a book per clip (``MAX_BOOK_CHARS``)."""
    limit = MAX_BOOK_CHARS if plan.has("audiobook") else MAX_SCRIPT_CHARS
    start = plan.input
    if override is not None:
        scripts = split_scripts(override)
    elif isinstance(start.get("scripts"), list) and start["scripts"]:
        scripts = [{"name": str(s.get("name", i + 1)), "text": _text(s)}
                   for i, s in enumerate(start["scripts"]) if isinstance(s, dict)]
    else:
        scripts = split_scripts(_text(start))
    if (not scripts or len(scripts) > MAX_SCRIPTS
            or any(not s["text"].strip() or len(s["text"]) > limit for s in scripts)):
        raise WorkflowValidationError("scripts")
    return scripts
