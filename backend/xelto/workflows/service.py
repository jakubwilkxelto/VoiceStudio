"""Queue and run saved workflows on the server, each as its owner (fork G2).

Runs go through their own single-lane queue, not ``core.tasks.task_manager``:
a long workflow must not hold up dubbing behind it on that one worker, and a
later dubbing step inside a workflow would wait on itself there. The GPU is
still shared fairly, because every step goes through the same routes (and so
the same GPU pool) as the editor's requests.
"""
from __future__ import annotations

import asyncio
import json
import logging
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from core.job_queue import Job, JobQueue
from xelto.identity import Identity
from xelto.workflow_store import WorkflowStore
from xelto.workflows.compile import WorkflowValidationError, compile_workflow, text_scripts
from xelto.workflows.compile import MAX_SCRIPTS
from xelto.workflows.executor import RunCancelled, StepFailed, execute
from xelto.workflows.operations import InProcessOperations
from xelto.workflows.store import Run, RunStore

logger = logging.getLogger("omnivoice.xelto")

MAX_LIVE_RUNS = 5  # queued or running, per user
KEEP_RUNS = 50  # per user and workflow; older runs and their files are removed


class WorkflowNotFound(Exception):
    pass


class TooManyRuns(Exception):
    pass


@dataclass(frozen=True)
class RunInput:
    text: str | None = None
    audio: tuple[tuple[str, bytes], ...] = ()


def _stem(name: str) -> str:
    base = Path(name or "audio").name
    return base.rsplit(".", 1)[0] if "." in base else base


class WorkflowRunner:
    def __init__(self, dispatch_as: Callable[[Identity], object], base_url: str,
                 runs: RunStore, library: WorkflowStore, root: Callable[[], Path]):
        self._dispatch_as = dispatch_as
        self._base_url = base_url
        self.runs = runs
        self._library = library
        self._root = root
        self._queue = JobQueue(name="xelto-workflows", concurrency=1)
        self._swept = False

    def output_dir(self, run_id: str) -> Path:
        return self._root() / run_id

    def output_file(self, run: Run, index: int) -> Path | None:
        if not 0 <= index < len(run.items):
            return None
        output = run.items[index].get("output") or {}
        name = output.get("file") if output.get("kind") == "audio" else None
        if not isinstance(name, str) or "/" in name or "\\" in name or name.startswith("."):
            return None
        path = self.output_dir(run.id) / name
        return path if path.is_file() else None

    def sweep(self) -> None:
        """Once per process: runs an earlier process left unfinished are failed."""
        if not self._swept:
            self._swept = True
            swept = self.runs.sweep_interrupted()
            if swept:
                logger.info("workflow runs: %d interrupted by a restart marked failed", swept)

    def _document(self, sub: str, doc_id: str) -> dict:
        stored = self._library.get(sub)
        library = json.loads(stored.data) if stored.data else {}
        for document in library.get("documents") or []:
            if isinstance(document, dict) and document.get("id") == doc_id:
                return document
        raise WorkflowNotFound(doc_id)

    def document_exists(self, sub: str, doc_id: str) -> None:
        self._document(sub, doc_id)

    def prepare(self, owner: Identity, doc_id: str, given: RunInput,
                hook: str | None) -> tuple[Run, object, list]:
        """Validate and record a run (worker thread); refuses before anything is queued."""
        self.sweep()
        plan = compile_workflow(self._document(owner.sub, doc_id))
        if plan.takes_audio:
            if not given.audio or len(given.audio) > MAX_SCRIPTS:
                raise WorkflowValidationError("media")
            items = [{"name": _stem(name), "state": "ready"} for name, _ in given.audio]
            inputs: list = [data for _, data in given.audio]
        else:
            if given.audio:
                raise WorkflowValidationError("scripts")
            scripts = text_scripts(plan, given.text)
            items = [{"name": s["name"], "state": "ready"} for s in scripts]
            inputs = [s["text"] for s in scripts]
        if self.runs.live_count(owner.sub) >= MAX_LIVE_RUNS:
            raise TooManyRuns
        run = self.runs.create(owner.sub, doc_id, items, hook)
        for old in self.runs.prune(owner.sub, doc_id, KEEP_RUNS):
            shutil.rmtree(self.output_dir(old), ignore_errors=True)
        return run, plan, inputs

    async def submit(self, owner: Identity, doc_id: str, given: RunInput,
                     hook: str | None = None) -> Run:
        run, plan, inputs = await asyncio.to_thread(self.prepare, owner, doc_id, given, hook)
        await self._queue.start()

        async def work(job: Job) -> None:
            await self._run(job, owner, run, plan, inputs)

        await self._queue.submit(f"workflow:{doc_id}", work, job_id=run.id)
        return run

    async def cancel(self, run: Run) -> bool:
        if run.status not in ("queued", "running"):
            return False
        if not await self._queue.cancel(run.id):
            # Not in this process's queue (cannot happen after the restart sweep),
            # so nothing will ever pick it up.
            await asyncio.to_thread(self.runs.update, run.id, status="cancelled",
                                    items=run.items)
            return True
        if run.status == "queued":
            items = [{**item, "state": "cancelled"} for item in run.items]
            await asyncio.to_thread(self.runs.update, run.id, status="cancelled", items=items)
        return True

    async def _run(self, job: Job, owner: Identity, run: Run, plan, inputs: list) -> None:
        items = [dict(item) for item in run.items]
        directory = self.output_dir(run.id)
        ops = InProcessOperations(self._dispatch_as(owner), self._base_url)

        async def checkpoint(status: str = "running", error: str | None = None) -> None:
            await asyncio.to_thread(self.runs.update, run.id, status=status, items=items,
                                    error=error)

        async def save_audio(index: int, data: bytes) -> str:
            name = f"{index + 1:02d}.wav"

            def write() -> None:
                directory.mkdir(parents=True, exist_ok=True)
                (directory / name).write_bytes(data)

            await asyncio.to_thread(write)
            return name

        try:
            await execute(plan, items, inputs, ops, job.cancel_event, checkpoint, save_audio)
            await checkpoint("done")
        except RunCancelled:
            for item in items:
                if item.get("state") in ("ready", "running"):
                    item["state"] = "cancelled"
            await checkpoint("cancelled")
        except StepFailed as exc:
            await checkpoint("failed", str(exc))
        except Exception:  # noqa: BLE001 - a run must always end in a final state
            logger.exception("workflow run %s failed", run.id)
            await checkpoint("failed", "workflowRun.step_failed")
        finally:
            await ops.aclose()
