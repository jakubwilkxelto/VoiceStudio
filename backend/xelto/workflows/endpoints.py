"""Start and follow workflow runs, by the owner or through a webhook (fork G2).

Served from the gate under ``/api/xelto/`` like the workflow library
(:mod:`xelto.user_data`), so upstream's route snapshot is unchanged and none of
this exists outside multi-user mode.

Signed in (session cookie with the CSRF marker, or a Keycloak bearer token)::

    POST   workflows/{id}/run         {"text": "..."} or multipart text / audio files; the owner
                                      may add mode, step, base_run (fork G6.1)
    GET    workflows/{id}/runs        the newest runs of that workflow
    GET    workflows/{id}/hook        {"active": bool, "created_at": ...}
    POST   workflows/{id}/hook        a new webhook token (shown once); the old one stops working
    DELETE workflows/{id}/hook        turn the webhook off
    GET    runs                       every run of the user's, newest first (fork G5.3):
                                      ?status=&workflow=&before=<created_at>&limit=<=100
    GET    runs/{run}                 state, per-clip progress, step trace and outputs
    DELETE runs/{run}                 forget a finished run and its files (409 while live)
    POST   runs/{run}/cancel
    GET    runs/{run}/items/{n}/audio
    GET    runs/{run}/items/{n}/outputs/{k}   one of several results (fork G6.3)
    GET    runs/{run}/items/{n}/steps/{step}  what a step produced, for the owner (fork G6.1)
    GET    step-readiness             what steps need and this server lacks (fork G6.4)

Secrets for HTTP tool steps and the outbound policy (fork G2.2)::

    GET    secrets                    names only; a value never comes back
    PUT    secrets/{NAME}             {"value": "..."}
    DELETE secrets/{NAME}
    GET    outbound                   {"enabled", "agent": {ready, reason}, "hosts" (admins)}

The user's MCP servers for MCP tool steps and agents (fork G2.3)::

    GET    mcp-servers                {"servers": [{id, name, url, headers}]}
    PUT    mcp-servers/{id}           {"name", "url", "headers": [{name, value}]}
    DELETE mcp-servers/{id}
    GET    mcp-servers/{id}/tools     the server's tools, asked live through the gate

Media steps (fork G4): background beds for the Mix step and the Export step's copies::

    GET    workflow-assets            {"assets": [{id, name, size, created_at}]}
    POST   workflow-assets            multipart ``file`` (audio, <= 50 MB) -> 201 the asset
    DELETE workflow-assets/{id}
    GET    exports/{id}               the copy behind an Exports row (``workflow://`` path)

A run's body may also carry ``callback_url`` (receives the result when the run
ends) and, for a workflow that starts from audio, ``audio_url`` /
``audio_urls`` instead of uploaded files; one that starts from text may take
``document`` files (txt, md, epub, pdf) whose text becomes the clips. Each must be allowed by the
operator's outbound policy (:mod:`xelto.workflows.outbound`), else 422.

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
from dataclasses import replace

from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response

from core.auth import CredentialTransport
from core.csrf import cookie_csrf_allowed
from xelto.authn import MASTER_KEY_IDENTITY, AuthResult
from xelto.identity import Identity
from xelto.workflows.assets import MAX_ASSET_BYTES, AssetLimit
from xelto.workflows.compile import WorkflowValidationError
from xelto.workflows.media import MEDIA_TYPES
from xelto.workflows.outbound import OutboundRefused, Policy
from xelto.workflows.mcp_client import McpError, McpServer, valid_server
from xelto.workflows.mcp_store import SERVER_ID, TooManyServers
from xelto.workflows.readiness import CHECKS, check
from xelto.workflows.secrets import MAX_VALUE, NAME as SECRET_NAME, TooManySecrets
from xelto.workflows.service import (
    BaseRunGone,
    RunInput,
    TooManyRuns,
    WorkflowNotFound,
    WorkflowRunner,
    public_view,
)
from xelto.workflows.store import MAX_LIST, Run, token_hash
from xelto.workflows.values import MODES, STEPS_DIR, value_file

PREFIX = "/api/xelto/"
MAX_TEXT_BODY = 1024 * 1024
MAX_AUDIO_BODY = 50 * 1024 * 1024
RUN_STATES = ("queued", "running", "done", "failed", "cancelled")
HOOK_RATE = 10  # requests per token per window
HOOK_WINDOW = 60.0
_ID = r"[A-Za-z0-9_-]{1,128}"
_TOKEN = r"[A-Za-z0-9_-]{16,256}"

_OWNER_ROUTES = [
    (re.compile(rf"workflows/({_ID})/run"), "run"),
    (re.compile(rf"workflows/({_ID})/runs"), "runs"),
    (re.compile(rf"workflows/({_ID})/hook"), "hook"),
    (re.compile(r"runs"), "history"),
    (re.compile(rf"runs/({_ID})"), "status"),
    (re.compile(rf"runs/({_ID})/cancel"), "cancel"),
    (re.compile(rf"runs/({_ID})/items/(\d{{1,3}})/audio"), "audio"),
    (re.compile(rf"runs/({_ID})/items/(\d{{1,3}})/outputs/(\d{{1,3}})"), "output"),
    (re.compile(rf"runs/({_ID})/items/(\d{{1,3}})/steps/({_ID})"), "step_value"),
    (re.compile(r"secrets"), "secrets"),
    (re.compile(r"secrets/([A-Z0-9_]{1,64})"), "secret"),
    (re.compile(r"outbound"), "outbound"),
    (re.compile(r"step-readiness"), "readiness"),
    (re.compile(r"mcp-servers"), "mcp_servers"),
    (re.compile(r"mcp-servers/([a-z0-9_-]{1,40})"), "mcp_server"),
    (re.compile(r"mcp-servers/([a-z0-9_-]{1,40})/tools"), "mcp_tools"),
    (re.compile(r"workflow-assets"), "assets"),
    (re.compile(r"workflow-assets/([A-Za-z0-9_-]{1,64})"), "asset"),
    (re.compile(r"exports/([A-Za-z0-9_-]{1,64})"), "export"),
]
_HOOK_ROUTES = [
    (re.compile(rf"hooks/({_TOKEN})"), "start"),
    (re.compile(rf"hooks/({_TOKEN})/runs/({_ID})"), "status"),
    (re.compile(rf"hooks/({_TOKEN})/runs/({_ID})/items/(\d{{1,3}})/audio"), "audio"),
    (re.compile(rf"hooks/({_TOKEN})/runs/({_ID})/items/(\d{{1,3}})/outputs/(\d{{1,3}})"),
     "output"),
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
    """JSON ``{text, callback_url, audio_url, audio_urls}``, or a multipart form with the
    same fields and/or ``audio`` files."""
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
        if not isinstance(data, dict):
            return JSONResponse({"detail": 'expected {"text": "..."}'}, status_code=422)
        listed = data.get("audio_urls", [])
        audio_urls = None if not isinstance(listed, list) else (
            ([data["audio_url"]] if "audio_url" in data else []) + listed)
        return _input(data.get("text"), data.get("callback_url"), audio_urls, (), (), data)

    replayed = False

    async def replay():
        nonlocal replayed
        if replayed:
            return {"type": "http.disconnect"}
        replayed = True
        return {"type": "http.request", "body": raw, "more_body": False}

    form = await Request(request.scope, replay).form(max_files=50, max_fields=60)
    try:
        text = form.get("text")
        callback_url = form.get("callback_url")
        audio_urls = form.getlist("audio_url") + form.getlist("audio_urls")
        audio, documents = [], []
        for field, target in (("audio", audio), ("document", documents)):
            for upload in form.getlist(field):
                if isinstance(upload, str):
                    return JSONResponse({"detail": f"{field} must be a file"}, status_code=422)
                target.append((upload.filename or field, await upload.read()))
    finally:
        await form.close()
    return _input(text, callback_url, audio_urls, tuple(audio), tuple(documents), form)


def _input(text, callback_url, audio_urls, audio, documents, scope) -> RunInput | JSONResponse:
    """``scope`` holds what only the workflow's owner may ask for: ``mode``, ``step`` and
    ``base_run`` (fork G6.1); a webhook's are dropped in :meth:`RunEndpoints.hook`."""
    if text is not None and not isinstance(text, str):
        return JSONResponse({"detail": "text must be a string"}, status_code=422)
    if callback_url is not None and not isinstance(callback_url, str):
        return JSONResponse({"detail": "callback_url must be a string"}, status_code=422)
    if audio_urls is None or not all(isinstance(u, str) for u in audio_urls):
        return JSONResponse({"detail": "audio_url must be a string"}, status_code=422)
    mode, step, base_run = (scope.get(key) or None for key in ("mode", "step", "base_run"))
    if mode is not None and mode not in MODES:
        return JSONResponse({"detail": "mode must be one of: " + ", ".join(MODES)},
                            status_code=422)
    if not all(value is None or isinstance(value, str) for value in (step, base_run)):
        return JSONResponse({"detail": "step and base_run must be strings"}, status_code=422)
    return RunInput(text=text, audio=audio, audio_urls=tuple(audio_urls),
                    callback_url=callback_url or None, documents=documents,
                    mode=mode or "all", step=step, base_run=base_run)


class RunEndpoints:
    def __init__(self, runner: WorkflowRunner):
        self.runner = runner
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    # ── helpers

    def _view(self, run: Run, base: str, *, steps: bool = False) -> dict:
        return public_view(run, "url", f"{base}/", steps=steps)

    def _detail(self, run: Run) -> dict:
        """One run of the owner's, with every step's value and the workflow it ran."""
        view = self._view(run, f"{PREFIX}runs/{run.id}", steps=True)
        view["document"] = run.document
        # Old values are cleared to save space; the canvas then offers to run again.
        view["values_kept"] = (self.runner.output_dir(run.id) / STEPS_DIR).is_dir()
        return view

    def _step_value(self, run: Run, index: str, step_id: str) -> Response:
        place = int(index)
        path = (value_file(self.runner.output_dir(run.id), run.items[place], step_id)
                if place < len(run.items) else None)
        if path is None:
            return _not_found()
        return FileResponse(path, media_type=MEDIA_TYPES.get(path.suffix[1:], "audio/wav"))

    def _audio(self, run: Run | None, index: str, place: str = "0") -> Response:
        path = (self.runner.output_file(run, int(index), int(place))
                if run is not None else None)
        if path is None:
            return _not_found()
        return FileResponse(path, media_type=MEDIA_TYPES.get(path.suffix[1:], "audio/wav"))

    async def _start(self, request: Request, owner: Identity, doc_id: str,
                     hook: str | None, trigger: str | None = None) -> Response:
        given = await read_input(request)
        if isinstance(given, Response):
            return given
        if hook is not None:
            given = replace(given, mode="all", step=None, base_run=None)
        try:
            run = await self.runner.submit(owner, doc_id, given, hook, trigger)
        except WorkflowNotFound:
            return _not_found()
        except WorkflowValidationError as exc:
            return JSONResponse({"detail": f"workflowRun.invalid_{exc.code}",
                                 "code": exc.code}, status_code=422)
        except OutboundRefused as exc:
            return JSONResponse({"detail": str(exc), "code": f"outbound_{exc.code}"},
                                status_code=422)
        except BaseRunGone:
            return JSONResponse({"detail": "that run's input is no longer kept; send it again",
                                 "code": "base_run"}, status_code=409)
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

        if action in ("secrets", "secret", "outbound"):
            return await self._settings(request, identity, action, params)
        if action in ("mcp_servers", "mcp_server", "mcp_tools"):
            return await self._mcp(request, identity, action, params)
        if action == "readiness":
            if writes:
                return _method_not_allowed()
            found = {need: await asyncio.to_thread(check, need) for need in CHECKS}
            return JSONResponse(found)
        if action in ("assets", "asset", "export"):
            return await self._media(request, identity, action, params)
        if action == "run":
            if method != "POST":
                return _method_not_allowed()
            trigger = ("editor" if result.transport is CredentialTransport.COOKIE
                       else "api")
            return await self._start(request, identity, params[0], None, trigger)
        if action == "history":
            if writes:
                return _method_not_allowed()
            return await self._history(request, sub)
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
                key = self.runner.signing_key(token_hash(token)).hex()
                return JSONResponse({"token": token, "url": f"{PREFIX}hooks/{token}",
                                     "signing_secret": key}, status_code=201)
            if method == "DELETE":
                await asyncio.to_thread(runs.revoke_hook, sub, doc_id)
                return Response(status_code=204)
            return _method_not_allowed()

        run = await asyncio.to_thread(runs.get, sub, params[0])
        if run is None:
            return _not_found()
        if action == "status":
            if method == "DELETE":
                if run.status in ("queued", "running"):
                    return JSONResponse({"detail": "cancel the run before deleting it"},
                                        status_code=409)
                await asyncio.to_thread(self.runner.delete, sub, run.id)
                return Response(status_code=204)
            if writes:
                return _method_not_allowed()
            return JSONResponse(await asyncio.to_thread(self._detail, run))
        if action == "cancel":
            if method != "POST":
                return _method_not_allowed()
            cancelled = await self.runner.cancel(run)
            return JSONResponse({"cancelled": cancelled})
        if writes:
            return _method_not_allowed()
        if action == "step_value":
            return self._step_value(run, params[1], params[2])
        return self._audio(run, *params[1:])

    async def _history(self, request: Request, sub: str) -> Response:
        query = request.query_params
        status = query.get("status") or None
        if status is not None and status not in RUN_STATES:
            return JSONResponse({"detail": "unknown status"}, status_code=422)
        try:
            before = float(query["before"]) if query.get("before") else None
            limit = max(1, min(int(query.get("limit") or 50), MAX_LIST))
        except ValueError:
            return JSONResponse({"detail": "before and limit must be numbers"},
                                status_code=422)
        workflow = query.get("workflow") or None
        listed = await asyncio.to_thread(self.runner.runs.history, sub, status=status,
                                         doc_id=workflow, before=before, limit=limit)
        return JSONResponse({"runs": [self._view(r, f"{PREFIX}runs/{r.id}") for r in listed],
                             "next": listed[-1].created_at if len(listed) == limit else None})

    async def _settings(self, request: Request, identity: Identity, action: str,
                        params: tuple) -> Response:
        method = request.method.upper()
        secrets = self.runner.secrets
        if action == "outbound":
            if method not in ("GET", "HEAD"):
                return _method_not_allowed()
            policy = Policy.from_env()
            from xelto.workflows.agent import skill_state

            view: dict = {"enabled": policy.enabled,
                          "agent": await asyncio.to_thread(skill_state)}
            if identity.is_admin:
                view["hosts"] = list(policy.public)
                view["private_hosts"] = list(policy.private)
            return JSONResponse(view)
        if action == "secrets":
            if method not in ("GET", "HEAD"):
                return _method_not_allowed()
            names = await asyncio.to_thread(secrets.names, identity.sub)
            return JSONResponse({"secrets": names})
        name = params[0]
        if not SECRET_NAME.match(name):
            return _not_found()
        if method == "DELETE":
            await asyncio.to_thread(secrets.delete, identity.sub, name)
            return Response(status_code=204)
        if method != "PUT":
            return _method_not_allowed()
        try:
            body = json.loads(await _body(request, MAX_VALUE * 2))
        except _TooLarge:
            return JSONResponse({"detail": "secret too large"}, status_code=413)
        except ValueError:
            return JSONResponse({"detail": "invalid JSON"}, status_code=422)
        value = body.get("value") if isinstance(body, dict) else None
        if not isinstance(value, str) or not value or len(value) > MAX_VALUE:
            return JSONResponse({"detail": f"expected {{value: 1..{MAX_VALUE} chars}}"},
                                status_code=422)
        try:
            await asyncio.to_thread(secrets.put, identity.sub, name, value)
        except TooManySecrets:
            return JSONResponse({"detail": "too many secrets"}, status_code=409)
        return Response(status_code=204)

    async def _mcp(self, request: Request, identity: Identity, action: str,
                   params: tuple) -> Response:
        method = request.method.upper()
        store = self.runner.mcp_servers
        if action == "mcp_servers":
            if method not in ("GET", "HEAD"):
                return _method_not_allowed()
            servers = await asyncio.to_thread(store.all, identity.sub)
            return JSONResponse({"servers": [s.public() for s in servers.values()]})
        server_id = params[0]
        if action == "mcp_tools":
            if method not in ("GET", "HEAD"):
                return _method_not_allowed()
            server = await asyncio.to_thread(store.get, identity.sub, server_id)
            if server is None:
                return _not_found()
            secrets = await asyncio.to_thread(self.runner.secrets.values, identity.sub)
            from xelto.workflows import mcp_client

            try:
                async with mcp_client.connect(server, secrets) as conn:
                    tools = await conn.list_tools()
            except (McpError, OutboundRefused) as exc:
                return JSONResponse({"detail": str(exc)}, status_code=502)
            return JSONResponse({"tools": tools})
        if method == "DELETE":
            await asyncio.to_thread(store.delete, identity.sub, server_id)
            return Response(status_code=204)
        if method != "PUT":
            return _method_not_allowed()
        try:
            body = json.loads(await _body(request, 64 * 1024))
        except _TooLarge:
            return JSONResponse({"detail": "request body too large"}, status_code=413)
        except ValueError:
            return JSONResponse({"detail": "invalid JSON"}, status_code=422)
        if not isinstance(body, dict):
            return JSONResponse({"detail": "expected an object"}, status_code=422)
        name, url, headers = body.get("name"), body.get("url"), body.get("headers", [])
        if not SERVER_ID.match(server_id) or not valid_server(name, url, headers):
            return JSONResponse({"detail": "expected {name, url, headers: [{name, value}]}"},
                                status_code=422)
        try:
            Policy.from_env().check(url)
        except OutboundRefused as exc:
            return JSONResponse({"detail": str(exc), "code": f"outbound_{exc.code}"},
                                status_code=422)
        try:
            await asyncio.to_thread(store.put, identity.sub,
                                    McpServer(server_id, name.strip(), url, headers))
        except TooManyServers:
            return JSONResponse({"detail": "too many MCP servers"}, status_code=409)
        return Response(status_code=204)

    async def _media(self, request: Request, identity: Identity, action: str,
                     params: tuple) -> Response:
        method = request.method.upper()
        assets, exports = self.runner.assets, self.runner.exports
        if assets is None or exports is None:
            return _not_found()
        if action == "export":
            if method not in ("GET", "HEAD"):
                return _method_not_allowed()
            path = await asyncio.to_thread(exports.path, identity.sub, params[0])
            filename = await asyncio.to_thread(exports.filename, identity.sub, params[0])
            if path is None or filename is None:
                return _not_found()
            return FileResponse(path, filename=filename,
                                media_type=MEDIA_TYPES.get(filename.rsplit(".", 1)[-1],
                                                           "application/octet-stream"))
        if action == "asset":
            if method != "DELETE":
                return _method_not_allowed()
            await asyncio.to_thread(assets.delete, identity.sub, params[0])
            return Response(status_code=204)
        if method in ("GET", "HEAD"):
            listed = await asyncio.to_thread(assets.list, identity.sub)
            return JSONResponse({"assets": [a.public() for a in listed]})
        if method != "POST":
            return _method_not_allowed()
        return await self._upload_asset(request, identity)

    async def _upload_asset(self, request: Request, identity: Identity) -> Response:
        kind = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if kind != "multipart/form-data":
            return JSONResponse({"detail": "expected a multipart file"}, status_code=422)
        try:
            raw = await _body(request, MAX_ASSET_BYTES + 64 * 1024)
        except _TooLarge:
            return JSONResponse({"detail": "file too large"}, status_code=413)
        replayed = False

        async def replay():
            nonlocal replayed
            if replayed:
                return {"type": "http.disconnect"}
            replayed = True
            return {"type": "http.request", "body": raw, "more_body": False}

        form = await Request(request.scope, replay).form(max_files=1, max_fields=2)
        try:
            upload = form.get("file")
            if upload is None or isinstance(upload, str):
                return JSONResponse({"detail": "expected a file field"}, status_code=422)
            name, data = upload.filename or "audio", await upload.read()
        finally:
            await form.close()
        try:
            asset = await asyncio.to_thread(_store_asset, self.runner.assets, identity.sub,
                                            name, data)
        except AssetLimit:
            return JSONResponse({"detail": "background file limit reached"}, status_code=409)
        except ValueError:
            return JSONResponse({"detail": "not an audio file"}, status_code=415)
        return JSONResponse(asset.public(), status_code=201)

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
            response = await self._start(request, hook.owner, hook.doc_id, digest, "webhook")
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
        return self._audio(run, *params[2:])


def _store_asset(store, sub: str, name: str, data: bytes):
    """Check an uploaded bed is audio ffmpeg can read, then hand it to the store."""
    import os
    import tempfile
    from pathlib import Path

    from services.ffmpeg_utils import has_audio_stream, validate_media_source

    if not data or len(data) > MAX_ASSET_BYTES:
        raise ValueError("empty or too large")
    handle, temp = tempfile.mkstemp(prefix="xelto-asset-")
    path = Path(temp)
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
        try:
            validate_media_source(str(path))
        except Exception as exc:  # noqa: BLE001 - any refusal means "not usable audio"
            raise ValueError("not media") from exc
        if has_audio_stream(str(path)) is not True:
            raise ValueError("no audio stream")
        return store.add(sub, name, path)
    finally:
        path.unlink(missing_ok=True)
