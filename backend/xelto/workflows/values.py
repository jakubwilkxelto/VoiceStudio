"""What each step of a run produced, kept so the next run need not repeat it (fork G6.1).

Every finished step's value is a file in ``<run>/steps/`` and an entry in the
clip's ``steps``: its state, time, and for text the first characters. The
entry's ``key`` says what the value depends on: the step's settings, its
input, and what lies outside the workflow (the active engine, the voice's
recording). A later run finds a value by that key, so a changed step is done
again and so is everything that receives a different input from it.

The run's own input is kept the same way under the input step, so running one
more step does not mean uploading the recordings again.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from xelto.workflows.compile import WorkflowValidationError
from xelto.workflows.media import audio_extension

logger = logging.getLogger("omnivoice.xelto")

STEPS_DIR = "steps"
PREVIEW_CHARS = 2000
KEEP_VALUE_RUNS = 5  # runs per workflow whose step values stay on disk
MAX_VALUE_BYTES = 2 * 1024 ** 3  # per user, over all workflows

#: Steps that act outside the server: a full run always does them again.
EXTERNAL = frozenset({"http", "mcp", "agent", "export"})
MODES = ("all", "changed", "step", "from")
#: Fields that say how a step looks, not what it does.
_COSMETIC = ("id", "position", "title")
_DEFAULTS = {"language": "Auto", "speed": 1, "provider": "argos", "match": "contains",
             "targetDb": -2}

Value = str | bytes


def digest(value: Value) -> str:
    data = value.encode("utf-8") if isinstance(value, str) else value
    return ("t:" if isinstance(value, str) else "b:") + hashlib.sha256(data).hexdigest()


def _without_blanks(value):
    if isinstance(value, dict):
        return {k: _without_blanks(v) for k, v in value.items()
                if v is not None and v != "" and v is not False}
    return value


def settings(step: dict) -> dict:
    """What a step is set to do; equal settings on an equal input give a reusable value.

    The editor writes every field's default into a workflow it loads, so a default
    counts as not set, and so does a nested switch that is off."""
    return {key: _without_blanks(value) for key, value in step.items()
            if key not in _COSMETIC and value not in (None, "", [])
            and _DEFAULTS.get(key) != value}


def _voice_version(profile_id: str) -> str:
    """Changes when the voice would sound different: another recording, take or design."""
    from core.db import db_conn
    from xelto.profile_variants import _read

    with db_conn() as conn:
        row = conn.execute("SELECT * FROM voice_profiles WHERE id = ?", (profile_id,)).fetchone()
    if row is None:
        return "missing"
    names = set(row.keys())
    parts = {name: row[name] for name in
             ("kind", "ref_audio_path", "locked_audio_path", "is_locked", "ref_text",
              "instruct", "seed", "vd_states") if name in names}
    return json.dumps([parts, _read(profile_id)], sort_keys=True, default=str)


def _voice_of(step: dict) -> str | None:
    nested = step.get("dub") or step.get("book") or {}
    voice = step.get("voiceId") or (nested.get("voiceId") if isinstance(nested, dict) else None)
    return voice if isinstance(voice, str) and voice else None


def _llm(skill: str) -> str:
    from services import llm_skills

    resolved = llm_skills.resolve_skill(skill)
    provider = resolved.provider
    return json.dumps([getattr(provider, "id", None), getattr(provider, "model", None)],
                      default=str)


def environment(step: dict) -> list[str]:
    """What outside the workflow decides the step's value (worker thread, as the owner).

    A part that cannot be read is left out: at worst a value is reused that an
    unreadable setting would have changed, and "Run everything again" is there."""
    kind = step.get("kind")
    out: list[str] = []

    def add(read) -> None:
        try:
            out.append(str(read()))
        except Exception:  # noqa: BLE001
            logger.debug("workflow value key: a part could not be read", exc_info=True)

    if kind in ("speak", "convert", "dub", "audiobook"):
        from xelto.dub_engine import dub_engine_key

        add(dub_engine_key)
        voice = _voice_of(step)
        if voice:
            add(lambda: _voice_version(voice))
    if kind in ("transcribe", "dub"):
        from services.asr_backend import active_backend_id

        add(active_backend_id)
    if kind == "llm":
        from xelto.workflows.agent import SKILL

        add(lambda: _llm(SKILL))
    if kind == "translate" and step.get("provider") == "openai":
        add(lambda: _llm("dub_translation"))
    return out


def value_key(step: dict, value: Value) -> str:
    payload = json.dumps([settings(step), digest(value), environment(step)], sort_keys=True,
                         ensure_ascii=False, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _file_name(index: int, step_id: str, value: Value) -> str:
    extension = "txt" if isinstance(value, str) else audio_extension(value)
    return f"{index + 1:02d}-{hashlib.sha256(step_id.encode('utf-8')).hexdigest()[:16]}.{extension}"


def describe(value: Value, name: str) -> dict:
    if isinstance(value, str):
        return {"kind": "text", "text": value[:PREVIEW_CHARS], "chars": len(value), "file": name}
    return {"kind": "audio", "file": name}


def value_file(directory: Path, item: dict, step_id: str) -> Path | None:
    """The kept value of a step, if it is still on disk."""
    entry = (item.get("steps") or {}).get(step_id) or {}
    name = (entry.get("value") or {}).get("file")
    if not isinstance(name, str) or Path(name).name != name or name.startswith("."):
        return None
    path = directory / STEPS_DIR / name
    return path if path.is_file() else None


def read_value(path: Path) -> Value:
    return path.read_text("utf-8") if path.suffix == ".txt" else path.read_bytes()


def kept_input(directory: Path, item: dict, step_id: str) -> Value | None:
    path = value_file(directory, item, step_id)
    return read_value(path) if path is not None else None


@dataclass
class StepValues:
    """The values of one run, and those of earlier runs it may reuse."""

    directory: Path
    mode: str = "all"
    target: str | None = None
    #: The target and every step after it: never taken from an earlier run.
    forced: frozenset[str] = frozenset()
    #: key -> file of an earlier run
    earlier: dict[str, Path] = field(default_factory=dict)

    def reusable(self, step: dict) -> bool:
        if self.mode == "all" or step["id"] in self.forced:
            return False
        # Up to the step being run, an earlier answer stands in for the outside
        # world too; a whole run is expected to act on it.
        return self.mode in ("step", "from") or step.get("kind") not in EXTERNAL

    def find(self, step: dict, value: Value) -> tuple[str, Value | None]:
        """The key, and the value an earlier run already made for it (worker thread)."""
        key = value_key(step, value)
        path = self.earlier.get(key) if self.reusable(step) else None
        if path is None:
            return key, None
        try:
            return key, read_value(path)
        except OSError:
            return key, None

    def keep(self, index: int, step_id: str, value: Value) -> dict:
        """Write a value to disk (worker thread); returns how the clip describes it."""
        name = _file_name(index, step_id, value)
        folder = self.directory / STEPS_DIR
        folder.mkdir(parents=True, exist_ok=True)
        data = value.encode("utf-8") if isinstance(value, str) else value
        (folder / name).write_bytes(data)
        return describe(value, name)


def earlier_values(runs, output_dir) -> dict[str, Path]:
    """Every value the given runs (newest first) still hold, by key."""
    found: dict[str, Path] = {}
    for run in runs:
        directory = output_dir(run.id)
        if not (directory / STEPS_DIR).is_dir():
            continue
        for item in run.items:
            for step_id, entry in (item.get("steps") or {}).items():
                key = entry.get("key")
                if entry.get("state") != "done" or not isinstance(key, str) or key in found:
                    continue
                path = value_file(directory, item, step_id)
                if path is not None:
                    found[key] = path
    return found


def descendants(document: dict, step_id: str) -> frozenset[str]:
    """``step_id`` and every step its value can reach."""
    edges = [e for e in document.get("connections") or [] if isinstance(e, dict)]
    reached = {step_id}
    waiting = [step_id]
    while waiting:
        current = waiting.pop()
        for edge in edges:
            target = edge.get("target")
            if edge.get("source") == current and target not in reached:
                reached.add(target)
                waiting.append(target)
    return frozenset(reached)


SYNTHETIC_END = "xelto-end"  # ids of the ends added where the cut leaves one out


def part_before(document: dict, step_id: str) -> dict:
    """The workflow cut down to the way from its input to ``step_id``.

    Running one step must work while the rest is unfinished, so steps after it
    and beside it are dropped and an end is put where the cut leaves one out."""
    steps = [s for s in document.get("steps") or [] if isinstance(s, dict)]
    edges = [e for e in document.get("connections") or [] if isinstance(e, dict)]
    target = next((s for s in steps if s.get("id") == step_id), None)
    if target is None or target.get("kind") in ("start", "audio", "end", "condition", "call"):
        raise WorkflowValidationError("graph")
    kept = {step_id}
    waiting = [step_id]
    while waiting:
        current = waiting.pop()
        for edge in edges:
            source = edge.get("source")
            if edge.get("target") == current and source not in kept:
                kept.add(source)
                waiting.append(source)
    inside = [e for e in edges if e.get("source") in kept and e.get("target") in kept
              and e.get("source") != step_id]
    ends: list[dict] = []
    cut: list[dict] = []

    def end_after(source: str, branch: str | None = None) -> None:
        # One for each cut: a condition may send text one way and speech the other.
        end = f"{SYNTHETIC_END}-{len(ends)}"
        ends.append({"id": end, "kind": "end"})
        cut.append({"id": f"{end}-edge", "source": source, "target": end,
                    **({"sourceHandle": branch} if branch else {})})

    end_after(step_id)
    for step in steps:
        if step.get("id") not in kept or step.get("kind") != "condition":
            continue
        for branch in ("yes", "no"):
            if not any(e.get("source") == step["id"] and e.get("sourceHandle") == branch
                       for e in inside):
                end_after(step["id"], branch)
    return {**document, "steps": [s for s in steps if s.get("id") in kept]
            + ends, "connections": inside + cut}


def _size(folder: Path) -> int:
    total = 0
    with os.scandir(folder) as entries:
        for entry in entries:
            total += entry.stat().st_size
    return total


def prune_values(runs, output_dir) -> int:
    """Drop old step values of one user's finished runs (newest first); results stay."""
    per_workflow: dict[str, int] = {}
    used = removed = 0
    for run in runs:
        folder = output_dir(run.id) / STEPS_DIR
        if not folder.is_dir():
            continue
        rank = per_workflow[run.doc_id] = per_workflow.get(run.doc_id, 0) + 1
        used += _size(folder)
        live = run.status in ("queued", "running")
        # The newest of a workflow stays whatever its size: the canvas is showing it.
        if live or rank == 1 or (rank <= KEEP_VALUE_RUNS and used <= MAX_VALUE_BYTES):
            continue
        shutil.rmtree(folder, ignore_errors=True)
        removed += 1
    return removed
