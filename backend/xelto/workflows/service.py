"""Queue and run saved workflows on the server, each as its owner (fork G2).

Runs go through their own single-lane queue, not ``core.tasks.task_manager``:
a long workflow must not hold up dubbing behind it on that one worker, and a
later dubbing step inside a workflow would wait on itself there. The GPU is
still shared fairly, because every step goes through the same routes (and so
the same GPU pool) as the editor's requests.

Calls out of the server (HTTP tool steps, audio from a URL, the result
callback) all go through :mod:`xelto.workflows.outbound` (fork G2.2).
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from core.job_queue import Job, JobQueue
from xelto.identity import Identity, use_identity
from xelto.workflow_store import WorkflowStore
from xelto.workflows.compile import WorkflowValidationError, compile_workflow, text_scripts
from xelto.workflows.compile import MAX_SCRIPTS
from xelto.workflows.executor import RunCancelled, StepFailed, execute
from xelto.workflows.operations import ServerOperations
from xelto.workflows.outbound import MAX_AUDIO, Outbound, OutboundRefused
from xelto.workflows.assets import AssetStore, ExportStore
from xelto.workflows.mcp_store import McpServerStore
from xelto.workflows.media import DOCUMENT_SUFFIXES, MediaContext, audio_extension
from xelto.workflows.readiness import first_missing
from xelto.workflows.secrets import SecretStore
from xelto.workflows.store import Run, RunStore
from xelto.workflows.values import (
    MODES,
    StepValues,
    descendants,
    earlier_values,
    kept_input,
    part_before,
    prune_values,
)

logger = logging.getLogger("omnivoice.xelto")

MAX_LIVE_RUNS = 5  # queued or running, per user
KEEP_RUNS = 50  # per user and workflow; older runs and their files are removed
KEEP_STEP_RUNS = 10  # the same for runs of a single step
CALLBACK_DELAYS = (1.0, 5.0, 25.0)  # waits before each retry of a failed delivery


class WorkflowNotFound(Exception):
    pass


class TooManyRuns(Exception):
    pass


class BaseRunGone(Exception):
    """The run whose input was to be used again no longer has it."""


@dataclass(frozen=True)
class RunInput:
    text: str | None = None
    audio: tuple[tuple[str, bytes], ...] = ()
    audio_urls: tuple[str, ...] = ()
    callback_url: str | None = None
    # Files whose text becomes the clips (fork G4.2): txt, md, epub, pdf.
    documents: tuple[tuple[str, bytes], ...] = ()
    # Fork G6.1: how much to run ("all", "changed", "step", "from"), the step the last
    # two name, and an earlier run whose input to use instead of a new one.
    mode: str = "all"
    step: str | None = None
    base_run: str | None = None


@dataclass(frozen=True)
class DocumentInput:
    """A clip read from a document when the run starts (``/audiobook/import``)."""
    name: str
    data: bytes


def _stem(name: str) -> str:
    base = Path(name or "audio").name
    return base.rsplit(".", 1)[0] if "." in base else base


def _url_stem(url: str) -> str:
    from urllib.parse import unquote, urlsplit

    return _stem(unquote(urlsplit(url).path.rsplit("/", 1)[-1])) or "audio"


def signing_key(deployment_secret: str, hook_digest: str) -> bytes:
    """The key a webhook's callbacks are signed with; derived, so nothing is stored."""
    return hmac.new(deployment_secret.encode("utf-8"), f"callback:{hook_digest}".encode(),
                    hashlib.sha256).digest()


def signature(key: bytes, body: bytes) -> str:
    return "sha256=" + hmac.new(key, body, hashlib.sha256).hexdigest()


def public_view(run: Run, link: str, base: str, *, steps: bool = False) -> dict:
    """A run as its caller sees it: files as addresses (``link`` is their field's name)
    under ``base``. What the steps in between produced is the owner's alone (``steps``):
    whoever holds a webhook address gets the results it was made for."""
    view = run.public()
    items = []
    for index, item in enumerate(view["items"]):
        item = dict(item)
        kept = item.pop("steps", None)
        output = item.get("output")
        if isinstance(output, dict) and output.get("kind") == "audio":
            item["output"] = {"kind": "audio", link: f"{base}items/{index}/audio"}
        if item.get("outputs"):
            item["outputs"] = [
                {**{k: v for k, v in result.items() if k != "file"},
                 **({link: f"{base}items/{index}/outputs/{place}"}
                    if result.get("kind") == "audio" else {})}
                for place, result in enumerate(item["outputs"])]
        if steps:
            item["steps"] = {
                step_id: {**{k: v for k, v in entry.items() if k not in ("key", "value")},
                          **({"value": {
                              **{k: v for k, v in entry["value"].items() if k != "file"},
                              link: f"{base}items/{index}/steps/{step_id}"}}
                             if entry.get("value") else {})}
                for step_id, entry in (kept or {}).items()}
        items.append(item)
    view["items"] = items
    return view


class WorkflowRunner:
    def __init__(self, dispatch_as: Callable[[Identity], object], base_url: str,
                 runs: RunStore, library: WorkflowStore, root: Callable[[], Path],
                 secrets: SecretStore, deployment_secret: str,
                 mcp_servers: McpServerStore | None = None,
                 assets: AssetStore | None = None, exports: ExportStore | None = None):
        self._dispatch_as = dispatch_as
        self._base_url = base_url
        self.runs = runs
        self.secrets = secrets
        self.mcp_servers = mcp_servers
        self.assets = assets
        self.exports = exports
        self._deployment_secret = deployment_secret
        self._library = library
        self._root = root
        self._queue = JobQueue(name="xelto-workflows", concurrency=1)
        # One step at a time from the canvas, so it need not wait behind someone's
        # hour of dubbing. The GPU pool still decides whose step computes.
        self._quick = JobQueue(name="xelto-workflow-steps", concurrency=1)
        self._swept = False
        self._deliveries: set[asyncio.Task] = set()

    def signing_key(self, hook_digest: str) -> bytes:
        return signing_key(self._deployment_secret, hook_digest)

    def output_dir(self, run_id: str) -> Path:
        return self._root() / run_id

    def output_file(self, run: Run, index: int, place: int = 0) -> Path | None:
        if not 0 <= index < len(run.items):
            return None
        item = run.items[index]
        outputs = item.get("outputs") or [item.get("output") or {}]
        if not 0 <= place < len(outputs):
            return None
        output = outputs[place] or {}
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
                hook: str | None, trigger: str | None = None) -> tuple[Run, object, list]:
        """Validate and record a run (worker thread); refuses before anything is queued."""
        self.sweep()
        document = self._document(owner.sub, doc_id)
        mode, target = given.mode, given.step
        if mode not in MODES or (mode in ("step", "from")) != bool(target):
            raise WorkflowValidationError("graph")
        plan = compile_workflow(part_before(document, target) if mode == "step" else document)
        if target and all(step["id"] != target for step in plan.steps):
            raise WorkflowValidationError("graph")
        self._check_assets(owner.sub, plan)
        missing = first_missing(plan.steps)
        if missing is not None:
            raise WorkflowValidationError(f"unready_{missing}")
        # Every destination is checked before the run exists (OutboundRefused).
        policy = Outbound().policy
        if given.callback_url is not None:
            policy.check(given.callback_url)
        for url in given.audio_urls:
            policy.check(url)
        if given.base_run is not None:
            items, inputs = self._input_again(owner.sub, doc_id, given.base_run, plan)
        elif plan.takes_audio:
            if given.documents:
                raise WorkflowValidationError("document")
            count = len(given.audio) + len(given.audio_urls)
            if not count or count > MAX_SCRIPTS:
                raise WorkflowValidationError("media")
            items = [{"name": _stem(name), "state": "ready"} for name, _ in given.audio]
            inputs = [data for _, data in given.audio]
            items += [{"name": _url_stem(url), "state": "ready"} for url in given.audio_urls]
            inputs += [self._fetcher(url) for url in given.audio_urls]
        elif given.documents:
            if given.audio or given.audio_urls or given.text is not None:
                raise WorkflowValidationError("document")
            if len(given.documents) > MAX_SCRIPTS or not all(
                    name.lower().endswith(DOCUMENT_SUFFIXES) and data
                    for name, data in given.documents):
                raise WorkflowValidationError("document")
            items = [{"name": _stem(name), "state": "ready"} for name, _ in given.documents]
            inputs = [DocumentInput(name, data) for name, data in given.documents]
        else:
            if given.audio or given.audio_urls:
                raise WorkflowValidationError("scripts")
            scripts = text_scripts(plan, given.text)
            items = [{"name": s["name"], "state": "ready"} for s in scripts]
            inputs = [s["text"] for s in scripts]
        if self.runs.live_count(owner.sub) >= MAX_LIVE_RUNS:
            raise TooManyRuns
        name = str(document.get("name") or "")[:200]
        earlier = {} if mode == "all" else earlier_values(
            self.runs.recent(owner.sub, doc_id), self.output_dir)
        run = self.runs.create(
            owner.sub, doc_id, items, hook, given.callback_url, trigger=trigger,
            workflow_name=name, mode=mode, target=target,
            document={key: document.get(key) for key in ("steps", "connections")})
        for old in (*self.runs.prune(owner.sub, doc_id, KEEP_RUNS),
                    *self.runs.prune(owner.sub, doc_id, KEEP_STEP_RUNS, steps=True)):
            shutil.rmtree(self.output_dir(old), ignore_errors=True)
        forced = (frozenset({target}) if mode == "step"
                  else descendants(document, target) if mode == "from" else frozenset())
        values = StepValues(self.output_dir(run.id), mode, target, forced, earlier)
        return run, (plan, name, values), inputs

    def _input_again(self, sub: str, doc_id: str, run_id: str, plan) -> tuple[list, list]:
        """The clips and inputs of an earlier run of the same workflow (fork G6.1)."""
        base = self.runs.get(sub, run_id)
        if base is None or base.doc_id != doc_id:
            raise BaseRunGone
        directory = self.output_dir(base.id)
        inputs = [kept_input(directory, item, plan.input["id"]) for item in base.items]
        wanted = bytes if plan.takes_audio else str
        if not inputs or not all(isinstance(value, wanted) for value in inputs):
            raise BaseRunGone
        return [{"name": item.get("name", ""), "state": "ready"} for item in base.items], inputs

    def _check_assets(self, sub: str, plan) -> None:
        """A Mix step's bed must exist when the run is queued, not fail it later."""
        for step in plan.steps:
            if step.get("kind") != "mix":
                continue
            asset = (step.get("mix") or {}).get("assetId", "")
            if self.assets is None or self.assets.path(sub, asset) is None:
                raise WorkflowValidationError("mix")

    @staticmethod
    def _fetcher(url: str):
        async def fetch() -> bytes:
            return (await Outbound().request("GET", url, limit=MAX_AUDIO)).body

        return fetch

    @staticmethod
    def _document_reader(ops: ServerOperations, document: DocumentInput):
        async def read() -> str:
            return await ops.import_document(document.name, document.data)

        return read

    async def submit(self, owner: Identity, doc_id: str, given: RunInput,
                     hook: str | None = None, trigger: str | None = None) -> Run:
        run, plan, inputs = await asyncio.to_thread(self.prepare, owner, doc_id, given, hook,
                                                    trigger)
        queue = self._quick if given.mode == "step" else self._queue
        await queue.start()

        async def work(job: Job) -> None:
            await self._run(job, owner, run, plan, inputs)

        await queue.submit(f"workflow:{doc_id}", work, job_id=run.id)
        return run

    def delete(self, sub: str, run_id: str) -> bool:
        """Forget a finished run and its files (worker thread); a live run stays."""
        if not self.runs.delete(sub, run_id):
            return False
        shutil.rmtree(self.output_dir(run_id), ignore_errors=True)
        return True

    async def cancel(self, run: Run) -> bool:
        if run.status not in ("queued", "running"):
            return False
        if not (await self._queue.cancel(run.id) or await self._quick.cancel(run.id)):
            # Not in this process's queue (cannot happen after the restart sweep),
            # so nothing will ever pick it up.
            await asyncio.to_thread(self.runs.update, run.id, status="cancelled",
                                    items=run.items)
            return True
        if run.status == "queued":
            items = [{**item, "state": "cancelled"} for item in run.items]
            await asyncio.to_thread(self.runs.update, run.id, status="cancelled", items=items)
            self._schedule_callback(run.id)
        return True

    async def _run(self, job: Job, owner: Identity, run: Run, prepared, inputs: list) -> None:
        plan, workflow_name, values = prepared
        items = [dict(item) for item in run.items]
        directory = self.output_dir(run.id)
        secrets = await asyncio.to_thread(self.secrets.values, owner.sub)
        servers = (await asyncio.to_thread(self.mcp_servers.all, owner.sub)
                   if self.mcp_servers is not None else {})
        media = MediaContext(owner=owner.sub, workflow=workflow_name, assets=self.assets,
                             exports=self.exports)
        ops = ServerOperations(self._dispatch_as(owner), self._base_url, Outbound(), secrets,
                               servers, media)
        inputs = [self._document_reader(ops, value) if isinstance(value, DocumentInput)
                  else value for value in inputs]

        async def checkpoint(status: str = "running", error: str | None = None) -> None:
            await asyncio.to_thread(self.runs.update, run.id, status=status, items=items,
                                    error=error)

        async def save_audio(index: int, place: int, data: bytes) -> str:
            suffix = f"-{place + 1}" if place else ""
            name = f"{index + 1:02d}{suffix}.{audio_extension(data)}"

            def write() -> None:
                directory.mkdir(parents=True, exist_ok=True)
                (directory / name).write_bytes(data)

            await asyncio.to_thread(write)
            return name

        try:
            # The owner's identity for what steps read directly (LLM settings for an agent).
            with use_identity(owner):
                await execute(plan, items, inputs, ops, job.cancel_event, checkpoint,
                              save_audio, values)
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
            self._schedule_callback(run.id)
            await asyncio.to_thread(self._clear_old_values, owner.sub)

    def _clear_old_values(self, sub: str) -> None:
        try:
            prune_values(self.runs.newest(sub), self.output_dir)
        except Exception:  # noqa: BLE001 - housekeeping must not fail a finished run
            logger.warning("old workflow step values could not be cleared", exc_info=True)

    # ── result callback

    def _schedule_callback(self, run_id: str) -> None:
        task = asyncio.ensure_future(self._deliver(run_id))
        self._deliveries.add(task)
        task.add_done_callback(self._deliveries.discard)

    def callback_body(self, run: Run) -> dict:
        """What the callback carries: the run, with each audio result's path relative
        to the run's status URL (``{status_url}/items/{n}/audio``)."""
        return public_view(run, "path", "")

    async def _deliver(self, run_id: str) -> None:
        run = await asyncio.to_thread(self.runs.get_any, run_id)
        if run is None or not run.callback_url:
            return
        body = json.dumps(self.callback_body(run), separators=(",", ":")).encode("utf-8")
        headers = {"Content-Type": "application/json", "X-Xelto-Run": run.id}
        if run.hook:
            headers["X-Xelto-Signature"] = signature(self.signing_key(run.hook), body)
        outcome = "failed"
        for attempt, delay in enumerate((0.0, *CALLBACK_DELAYS)):
            if delay:
                await asyncio.sleep(delay)
            try:
                await Outbound().request("POST", run.callback_url, headers=headers, content=body)
            except OutboundRefused as exc:
                if exc.code in ("disabled", "host_not_allowed", "bad_url"):
                    break  # the operator changed the policy: retrying cannot help
                logger.info("workflow run %s: callback attempt %d failed (%s)",
                            run.id, attempt + 1, exc.code)
                continue
            outcome = "sent"
            break
        await asyncio.to_thread(self.runs.set_callback, run.id, outcome)
