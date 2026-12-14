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
import time
from collections.abc import Awaitable, Callable
from typing import Protocol

from xelto.workflows.compile import ExecutionPlan, WorkflowValidationError, matches_condition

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


MEDIA_STEPS = ("dub", "audiobook", "mix", "export")


async def _run_step(step: dict, value: Value, ops: Operations, item: dict,
                    index: int) -> Value:
    kind = step.get("kind")
    if kind in MEDIA_STEPS:
        return await getattr(ops, kind)(value, step, item, index)
    if kind == "http":
        return await ops.http(value, step, item)  # type: ignore[arg-type]
    if kind == "mcp":
        return await ops.mcp(value, step, item)  # type: ignore[arg-type]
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
    save_audio: Callable[[int, bytes], Awaitable[str]],
) -> None:
    """Run every item; ``items`` is updated in place and saved through ``checkpoint``.

    ``inputs[i]`` is item ``i``'s value at the input step (text, or uploaded
    audio), or a coroutine function that fetches it when the item starts. ``save_audio(i, data)`` stores an audio result and returns the
    name the item's ``output`` records.
    """
    by_id = {step["id"]: step for step in plan.steps}
    start = plan.input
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
            finished = start
            cursor = plan.next.get(start["id"])
            while cursor:
                step = by_id[cursor]
                if step.get("kind") == "end":
                    finished = step
                    break
                if step.get("kind") == "condition":
                    branch = "yes" if matches_condition(step, value) else "no"  # type: ignore[arg-type]
                    cursor = plan.branches[step["id"]][branch]
                    continue
                item["state"] = "running"
                item["step_id"] = step["id"]
                entry = _traced(item, step)
                await checkpoint()
                value = await _unless_cancelled(_run_step(step, value, ops, item, index),
                                                 cancelled)
                _close(entry, "done")
                if not value or (isinstance(value, str) and not value.strip()):
                    raise StepFailed(INCOMPLETE)
                cursor = plan.next.get(step["id"])
            if cancelled.is_set():
                raise RunCancelled
            if isinstance(value, str):
                item["output"] = {"kind": "text", "text": value}
            else:
                item["output"] = {"kind": "audio", "file": await save_audio(index, value)}
            item["state"] = "done"
            item["step_id"] = finished["id"]
            item["finished"] = time.time()
            await checkpoint()
        except RunCancelled:
            item["state"] = "cancelled"
            _close(entry, "cancelled")
            item["finished"] = time.time()
            await checkpoint()
            raise
        except Exception as exc:  # noqa: BLE001 - reported on the item, then the run stops
            item["state"] = "failed"
            _close(entry, "failed")
            item["finished"] = time.time()
            from xelto.workflows.agent import AgentError
            from xelto.workflows.mcp_client import McpError
            from xelto.workflows.outbound import OutboundRefused

            known = (StepFailed, WorkflowValidationError, OutboundRefused, McpError, AgentError)
            item["error"] = str(exc) if isinstance(exc, known) else "workflowRun.step_failed"
            await checkpoint()
            raise StepFailed(item["error"]) from exc
