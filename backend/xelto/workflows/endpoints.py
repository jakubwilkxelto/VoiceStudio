"""Start and follow workflow runs, by the owner or through a webhook (fork G2).

Served from the gate under ``/api/xelto/`` like the workflow library
(:mod:`xelto.user_data`), so upstream's route snapshot is unchanged and none of
this exists outside multi-user mode.

Signed in (session cookie with the CSRF marker, or a Keycloak bearer token)::

    POST   workflows/{id}/run         {"text": "..."} or multipart text / audio files
    GET    workflows/{id}/runs        the newest runs of that workflow
    GET    workflows/{id}/hook        {"active": bool, "created_at": ...}
    POST   workflows/{id}/hook        a new webhook token (shown once); the old one stops working
    DELETE workflows/{id}/hook        turn the webhook off
    GET    runs/{run}                 state, per-clip progress and outputs
    POST   runs/{run}/cancel
    GET    runs/{run}/items/{n}/audio

Webhook (the token in the path is the only credential)::

    POST   hooks/{token}              same body as /run  ->  202 {run_id, status_url}
    GET    hooks/{token}/runs/{run}
    GET    hooks/{token}/runs/{run}/items/{n}/audio

An unknown or revoked token, and another user's run, are 404.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from collections import defaultdict, deque

from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response

from core.auth import CredentialTransport
from core.csrf import cookie_csrf_allowed
from xelto.authn import MASTER_KEY_IDENTITY, AuthResult
from xelto.identity import Identity
from xelto.workflows.compile import WorkflowValidationError
from xelto.workflows.service import RunInput, TooManyRuns, WorkflowNotFound, WorkflowRunner
from xelto.workflows.store import Run, token_hash

PREFIX = "/api/xelto/"
MAX_TEXT_BODY = 1024 * 1024
MAX_AUDIO_BODY = 50 * 1024 * 1024
HOOK_RATE = 10  # requests per token per window
HOOK_WINDOW = 60.0
_ID = r"[A-Za-z0-9_-]{1,128}"
_TOKEN = r"[A-Za-z0-9_-]{16,256}"

_OWNER_ROUTES = [
    (re.compile(rf"workflows/({_ID})/run"), "run"),
    (re.compile(rf"workflows/({_ID})/runs"), "runs"),
    (re.compile(rf"workflows/({_ID})/hook"), "hook"),
    (re.compile(rf"runs/({_ID})"), "status"),
    (re.compile(rf"runs/({_ID})/cancel"), "cancel"),
    (re.compile(rf"runs/({_ID})/items/(\d{{1,3}})/audio"), "audio"),
]
_HOOK_ROUTES = [
    (re.compile(rf"hooks/({_TOKEN})"), "start"),
    (re.compile(rf"hooks/({_TOKEN})/runs/({_ID})"), "status"),
    (re.compile(rf"hooks/({_TOKEN})/runs/({_ID})/items/(\d{{1,3}})/audio"), "audio"),
]


def _match(routes, name: str):
    for pattern, action in routes:
        found = pattern.fullmatch(name)
        if found:
            return action, found.groups()
    return None, ()


def _not_found() -> JSONResponse:
    return JSONResponse({"detail": "Not Found"}, status_code=404)


def _method_not_allowed() -> JSONResponse:
    return JSONResponse({"detail": "Method Not Allowed"}, status_code=405)


class _TooLarge(Exception):
    pass


async def _body(request: Request, limit: int) -> bytes:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise _TooLarge
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > limit:
            raise _TooLarge
    return bytes(body)


async def read_input(request: Request) -> RunInput | JSONResponse:
    """``{"text"}`` as JSON, or a multipart form with ``text`` and/or ``audio`` files."""
    kind = request.headers.get("content-type", "").split(";")[0].strip().lower()
    multipart = kind == "multipart/form-data"
    try:
        raw = await _body(request, MAX_AUDIO_BODY if multipart else MAX_TEXT_BODY)
    except _TooLarge:
        return JSONResponse({"detail": "request body too large"}, status_code=413)
    if not multipart:
        if not raw.strip():
            return RunInput()
        try:
            data = json.loads(raw)
        except ValueError:
            return JSONResponse({"detail": "invalid JSON"}, status_code=422)
        text = data.get("text") if isinstance(data, dict) else None
        if not isinstance(data, dict) or (text is not None and not isinstance(text, str)):
            return JSONResponse({"detail": 'expected {"text": "..."}'}, status_code=422)
        return RunInput(text=text)

    replayed = False

    async def replay():
        nonlocal replayed
        if replayed:
            return {"type": "http.disconnect"}
        replayed = True
        return {"type": "http.request", "body": raw, "more_body": False}

    form = await Request(request.scope, replay).form(max_files=50, max_fields=10)
    try:
        text = form.get("text")
        audio = []
        for upload in form.getlist("audio"):
            if isinstance(upload, str):
                return JSONResponse({"detail": "audio must be a file"}, status_code=422)
            audio.append((upload.filename or "audio", await upload.read()))
    finally:
        await form.close()
    if text is not None and not isinstance(text, str):
        return JSONResponse({"detail": "text must be a form field"}, status_code=422)
    return RunInput(text=text, audio=tuple(audio))


class RunEndpoints:
    def __init__(self, runner: WorkflowRunner):
        self.runner = runner
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    # ── helpers

    def _view(self, run: Run, base: str) -> dict:
        view = run.public()
        items = []
        for index, item in enumerate(view["items"]):
            item = dict(item)
            output = item.get("output")
            if isinstance(output, dict) and output.get("kind") == "audio":
                item["output"] = {"kind": "audio", "url": f"{base}/items/{index}/audio"}
            items.append(item)
        view["items"] = items
        return view

    def _audio(self, run: Run | None, index: str) -> Response:
        path = self.runner.output_file(run, int(index)) if run is not None else None
        if path is None:
            return _not_found()
        return FileResponse(path, media_type="audio/wav")

    async def _start(self, request: Request, owner: Identity, doc_id: str,
                     hook: str | None) -> Response:
        given = await read_input(request)
        if isinstance(given, Response):
            return given
        try:
            run = await self.runner.submit(owner, doc_id, given, hook)
        except WorkflowNotFound:
            return _not_found()
        except WorkflowValidationError as exc:
            return JSONResponse({"detail": f"workflowRun.invalid_{exc.code}",
                                 "code": exc.code}, status_code=422)
        except TooManyRuns:
            return JSONResponse({"detail": "too many workflow runs waiting; try again later"},
                                status_code=429, headers={"retry-after": "30"})
        return JSONResponse({"run_id": run.id, "status": run.status}, status_code=202)

    def _rate_limited(self, key: str) -> bool:
        now = time.monotonic()
        hits = self._hits[key]
        while hits and now - hits[0] > HOOK_WINDOW:
            hits.popleft()
        if len(hits) >= HOOK_RATE:
            return True
        hits.append(now)
        if len(self._hits) > 10_000:  # forget idle tokens
            for stale in [k for k, v in self._hits.items() if not v]:
                del self._hits[stale]
        return False

    # ── signed-in owner

    async def owner(self, request: Request, result: AuthResult, name: str) -> Response:
        action, params = _match(_OWNER_ROUTES, name)
        if action is None:
            return _not_found()
        identity = result.identity
        if identity is None:
            return JSONResponse({"detail": result.error or "login required"}, status_code=401)
        if identity is MASTER_KEY_IDENTITY:
            return JSONResponse({"detail": "workflows belong to a signed-in user"},
                                status_code=403)
        method = request.method.upper()
        writes = method not in ("GET", "HEAD")
        if (writes and result.transport is CredentialTransport.COOKIE
                and not cookie_csrf_allowed(request)):
            return JSONResponse({"detail": "CSRF validation failed"}, status_code=403)
        sub = identity.sub
        runs = self.runner.runs

        if action == "run":
            if method != "POST":
                return _method_not_allowed()
            return await self._start(request, identity, params[0], None)
        if action == "runs":
            if writes:
                return _method_not_allowed()
            recent = await asyncio.to_thread(runs.recent, sub, params[0])
            return JSONResponse({"runs": [self._view(r, f"{PREFIX}runs/{r.id}")
                                          for r in recent]})
        if action == "hook":
            doc_id = params[0]
            if method in ("GET", "HEAD"):
                created = await asyncio.to_thread(runs.hook_created, sub, doc_id)
                return JSONResponse({"active": created is not None, "created_at": created})
            if method == "POST":
                try:
                    await asyncio.to_thread(self.runner.document_exists, sub, doc_id)
                except WorkflowNotFound:
                    return _not_found()
                token = await asyncio.to_thread(runs.issue_hook, identity, doc_id)
                return JSONResponse({"token": token, "url": f"{PREFIX}hooks/{token}"},
                                    status_code=201)
            if method == "DELETE":
                await asyncio.to_thread(runs.revoke_hook, sub, doc_id)
                return Response(status_code=204)
            return _method_not_allowed()

        run = await asyncio.to_thread(runs.get, sub, params[0])
        if run is None:
            return _not_found()
        if action == "status":
            if writes:
                return _method_not_allowed()
            return JSONResponse(self._view(run, f"{PREFIX}runs/{run.id}"))
        if action == "cancel":
            if method != "POST":
                return _method_not_allowed()
            cancelled = await self.runner.cancel(run)
            return JSONResponse({"cancelled": cancelled})
        if writes:
            return _method_not_allowed()
        return self._audio(run, params[1])

    # ── webhook

    async def hook(self, request: Request, name: str) -> Response:
        action, params = _match(_HOOK_ROUTES, name)
        if action is None:
            return _not_found()
        token = params[0]
        hook = await asyncio.to_thread(self.runner.runs.resolve_hook, token)
        if hook is None:
            return _not_found()
        method = request.method.upper()
        digest = token_hash(token)
        if action == "start":
            if method != "POST":
                return _method_not_allowed()
            if self._rate_limited(digest):
                return JSONResponse({"detail": "too many requests"}, status_code=429,
                                    headers={"retry-after": str(int(HOOK_WINDOW))})
            response = await self._start(request, hook.owner, hook.doc_id, digest)
            if response.status_code == 202:
                run_id = json.loads(response.body)["run_id"]
                return JSONResponse({"run_id": run_id, "status": "queued",
                                     "status_url": f"{PREFIX}hooks/{token}/runs/{run_id}"},
                                    status_code=202)
            return response
        if method not in ("GET", "HEAD"):
            return _method_not_allowed()
        run = await asyncio.to_thread(self.runner.runs.get_for_hook, digest, params[1])
        if run is None:
            return _not_found()
        if action == "status":
            return JSONResponse(self._view(run, f"{PREFIX}hooks/{token}/runs/{run.id}"))
        return self._audio(run, params[2])
