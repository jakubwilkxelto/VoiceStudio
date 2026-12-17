"""Run a compiled workflow on the server: a port of ``executeWorkflow``.

Same order and rules as the editor: clips run one after another (no competing
model loads), each clip walks the graph itself (a condition can send two clips
of one run down different branches), an empty result fails the clip, and a
failed clip stops the run rather than being skipped silently. Every finished
step is a checkpoint, so the status a caller polls is never behind the work.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Protocol

from xelto.workflows.compile import ExecutionPlan, WorkflowValidationError, matches_condition

if TYPE_CHECKING:
    from xelto.workflows.values import StepValues

logger = logging.getLogger("omnivoice.xelto")

Value = str | bytes
INCOMPLETE = "workflowRun.incomplete"


class StepFailed(Exception):
    """A step could not produce its value; ``str()`` is safe to show the caller."""


class RunCancelled(Exception):
    pass


class Operations(Protocol):
    async def speak(self, text: str, step: dict) -> bytes: ...
    async def normalize(self, audio: bytes, step: dict) -> bytes: ...
    async def transcribe(self, audio: bytes, step: dict) -> str: ...
    async def translate(self, text: str, step: dict) -> str: ...
    async def convert(self, audio: bytes, step: dict) -> bytes: ...
    async def http(self, text: str, step: dict, item: dict) -> str: ...
    async def mcp(self, text: str, step: dict, item: dict) -> str: ...
    async def agent(self, text: str, step: dict, item: dict) -> str: ...
    # Fork G4 (xelto.workflows.media); ``index`` is the clip's place in the run.
    async def dub(self, audio: bytes, step: dict, item: dict, index: int) -> bytes: ...
    async def audiobook(self, text: str, step: dict, item: dict, index: int) -> bytes: ...
    async def mix(self, audio: bytes, step: dict, item: dict, index: int) -> bytes: ...
    async def export(self, value: Value, step: dict, item: dict, index: int) -> Value: ...
    # Fork G6.4 (xelto.workflows.llm_step, xelto.workflows.sound).
    async def llm(self, text: str, step: dict) -> str: ...
    async def isolate(self, audio: bytes, step: dict, item: dict, index: int) -> bytes: ...
    async def sfx(self, audio: bytes, step: dict, item: dict, index: int) -> bytes: ...


async def _unless_cancelled(work: Awaitable, cancelled: asyncio.Event):
    task = asyncio.ensure_future(work)
    waiter = asyncio.ensure_future(cancelled.wait())
    try:
        done, _ = await asyncio.wait({task, waiter}, return_when=asyncio.FIRST_COMPLETED)
    except BaseException:
        task.cancel()
        waiter.cancel()
        raise
    if task in done:
        waiter.cancel()
        return task.result()
    task.cancel()
    with contextlib.suppress(BaseException):
        await task
    raise RunCancelled


MEDIA_STEPS = ("dub", "audiobook", "mix", "export", "isolate", "sfx")


async def _run_step(step: dict, value: Value, ops: Operations, item: dict,
                    index: int) -> Value:
    kind = step.get("kind")
    if kind in MEDIA_STEPS:
        return await getattr(ops, kind)(value, step, item, index)
    if kind == "http":
        return await ops.http(value, step, item)  # type: ignore[arg-type]
    if kind == "mcp":
        return await ops.mcp(value, step, item)  # type: ignore[arg-type]
    if kind == "llm":
        return await ops.llm(value, step)  # type: ignore[arg-type]
    if kind == "agent":
        return await ops.agent(value, step, item)  # type: ignore[arg-type]
    if kind == "speak":
        return await ops.speak(value, step)  # type: ignore[arg-type]
    if kind == "normalize":
        return await ops.normalize(value, step)  # type: ignore[arg-type]
    if kind == "transcribe":
        return await ops.transcribe(value, step)  # type: ignore[arg-type]
    if kind == "translate":
        return await ops.translate(value, step)  # type: ignore[arg-type]
    if kind == "convert":
        return await ops.convert(value, step)  # type: ignore[arg-type]
    raise WorkflowValidationError("unsupported")


def _traced(item: dict, step: dict) -> dict:
    """Open a trace entry for ``step`` on the clip (fork G5.3: the run history's timeline)."""
    entry = {"step": step["id"], "kind": step.get("kind"), "started": time.time(),
             "state": "running"}
    item.setdefault("trace", []).append(entry)
    return entry


def _close(entry: dict | None, state: str) -> None:
    if entry is not None and entry.get("state") == "running":
        entry["state"] = state
        entry["ms"] = int((time.time() - entry["started"]) * 1000)


async def execute(
    plan: ExecutionPlan,
    items: list[dict],
    inputs: list[Value],
    ops: Operations,
    cancelled: asyncio.Event,
    checkpoint: Callable[[], Awaitable[None]],
    save_audio: Callable[[int, int, bytes], Awaitable[str]],
    values: StepValues,
) -> None:
    """Run every item; ``items`` is updated in place and saved through ``checkpoint``.

    ``inputs[i]`` is item ``i``'s value at the input step (text, or uploaded
    audio), or a coroutine function that fetches it when the item starts.
    ``save_audio(i, n, data)`` stores the item's ``n``-th audio result and returns
    the name its output records. ``values`` keeps what each step produced, and may
    already hold it from an earlier run (fork G6.1).

    A step that feeds several others starts a branch for each, walked one after
    another (fork G6.3). A branch that fails does not stop the clip's others; the
    clip fails once they are through.
    """
    by_id = {step["id"]: step for step in plan.steps}
    start = plan.input

    async def keep_input(index: int, value: Value) -> None:
        items[index].setdefault("steps", {})[start["id"]] = {
            "state": "done", "kind": start.get("kind"),
            "value": await asyncio.to_thread(values.keep, index, start["id"], value)}

    # All of them first: a run that stops early can still be continued without its
    # recordings being uploaded again.
    for index, value in enumerate(inputs):
        if not callable(value):
            await keep_input(index, value)
    for index, item in enumerate(items):
        entry = None
        try:
            if cancelled.is_set():
                raise RunCancelled
            item["started"] = time.time()
            value = inputs[index]
            if callable(value):  # fetched when the clip starts (audio from a URL)
                item["state"] = "running"
                item["step_id"] = start["id"]
                await checkpoint()
                value = await _unless_cancelled(value(), cancelled)
                await keep_input(index, value)
            done = item["steps"]
            results: list[dict] = []
            failure: tuple[str, str, Exception] | None = None
            finished = start["id"]
            # Depth first, in the order the branches were drawn.
            waiting = [(target, value, start) for target in reversed(plan.next[start["id"]])]
            while waiting:
                if cancelled.is_set():
                    raise RunCancelled
                cursor, value, source = waiting.pop()
                step = by_id[cursor]
                if step.get("kind") == "end":
                    finished = cursor
                    results.append({"step": source["id"], "title": source.get("title") or "",
                                    "step_kind": source.get("kind"),
                                    **await _output(index, len(results), value, save_audio)})
                    item["output"] = _first(results)
                    if len(results) > 1:
                        item["outputs"] = results
                    await checkpoint()
                    continue
                if step.get("kind") == "condition":
                    branch = "yes" if matches_condition(step, value) else "no"  # type: ignore[arg-type]
                    done[cursor] = {"state": "done", "kind": "condition", "branch": branch}
                    waiting.append((plan.branches[cursor][branch], value, step))
                    continue
                item["state"] = "running"
                item["step_id"] = cursor
                entry = _traced(item, step)
                record = done[cursor] = {"state": "running", "kind": step.get("kind"),
                                         "started": entry["started"]}
                await checkpoint()
                try:
                    key, ready = await asyncio.to_thread(values.find, step, value)
                    if ready is None:
                        value = await _unless_cancelled(
                            _run_step(step, value, ops, item, index), cancelled)
                    else:
                        value = ready
                        entry["reused"] = record["reused"] = True
                    if not value or (isinstance(value, str) and not value.strip()):
                        raise StepFailed(INCOMPLETE)
                    record["value"] = await asyncio.to_thread(values.keep, index, cursor, value)
                    record["key"] = key
                except RunCancelled:
                    raise
                except Exception as exc:  # noqa: BLE001 - this branch ends, the others go on
                    _close(entry, "failed")
                    record.update(state="failed", ms=entry["ms"], error=_reason(exc))
                    failure = failure or (cursor, record["error"], exc)
                    continue
                _close(entry, "done")
                record.update(state="done", ms=entry["ms"])
                waiting.extend((target, value, step) for target in reversed(plan.next[cursor]))
            if failure is not None:
                item["step_id"], reason, cause = failure
                raise StepFailed(reason) from cause
            item["state"] = "done"
            item["step_id"] = finished
            item["finished"] = time.time()
            await checkpoint()
        except RunCancelled:
            item["state"] = "cancelled"
            _close(entry, "cancelled")
            for record in (item.get("steps") or {}).values():
                if record.get("state") == "running":
                    record["state"] = "cancelled"
            item["finished"] = time.time()
            await checkpoint()
            raise
        except Exception as exc:  # noqa: BLE001 - reported on the item, then the run stops
            item["state"] = "failed"
            _close(entry, "failed")
            item["finished"] = time.time()
            item["error"] = _reason(exc)
            await checkpoint()
            raise StepFailed(item["error"]) from exc


async def _output(index: int, place: int, value: Value, save_audio) -> dict:
    if isinstance(value, str):
        return {"kind": "text", "text": value}
    return {"kind": "audio", "file": await save_audio(index, place, value)}


def _first(results: list[dict]) -> dict:
    """The clip's ``output``: its first result, in the shape it has always had."""
    return {key: value for key, value in results[0].items() if key in ("kind", "text", "file")}


def _reason(exc: Exception) -> str:
    """What a caller may read about a failure; anything unexpected stays in the log."""
    from xelto.workflows.agent import AgentError
    from xelto.workflows.mcp_client import McpError
    from xelto.workflows.outbound import OutboundRefused

    known = (StepFailed, WorkflowValidationError, OutboundRefused, McpError, AgentError)
    if isinstance(exc, known):
        return str(exc)
    logger.warning("workflow step failed", exc_info=exc)
    return "workflowRun.step_failed"
