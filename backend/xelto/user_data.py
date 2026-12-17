"""Per-user data endpoints under ``/api/xelto/`` that upstream has no route for.

Served straight from the gate, like the sign-in endpoints, so upstream's route
snapshot is unchanged and the endpoints exist only in multi-user mode. The gate
authenticates first and passes the caller's identity in; everything here acts
for that user alone.

``GET /api/xelto/workflows``  ->  ``{"library": {...} | null, "revision": n}``
``PUT /api/xelto/workflows``  <-  ``{"library": {...}, "base_revision": n}``
                              ->  ``{"revision": n + 1}``, or 409 with the current copy

Workflow runs and webhooks (fork G2) live under the same prefix; see
:mod:`xelto.workflows.endpoints`.
"""
from __future__ import annotations

import asyncio
import json

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import Receive, Scope, Send

from core.auth import CredentialTransport
from core.csrf import cookie_csrf_allowed
from xelto.authn import MASTER_KEY_IDENTITY, AuthResult
from xelto.workflow_store import Conflict, WorkflowStore

PREFIX = "/api/xelto/"
MAX_BODY = 1024 * 1024


class _TooLarge(Exception):
    pass


async def _read_body(request: Request, limit: int) -> bytes:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise _TooLarge
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > limit:
            raise _TooLarge
    return bytes(body)


def _stored_json(data: str | None, revision: int) -> dict:
    return {"library": json.loads(data) if data else None, "revision": revision}


class UserDataEndpoints:
    def __init__(self, workflows: WorkflowStore, gate=None):
        self.workflows = workflows
        self.run_endpoints = None
        if gate is not None:
            from pathlib import Path

            from xelto import store
            from xelto.workflows.assets import AssetStore, ExportStore
            from xelto.workflows.endpoints import RunEndpoints
            from xelto.workflows.mcp_store import McpServerStore
            from xelto.workflows.secrets import SecretStore
            from xelto.workflows.service import WorkflowRunner
            from xelto.workflows.store import RunStore

            self.run_endpoints = RunEndpoints(WorkflowRunner(
                gate.dispatch_as, gate.public_url, RunStore(store.db_path), workflows,
                lambda: Path(store.db_path()).parent / "workflow_runs",
                SecretStore(store.db_path, gate.deployment_secret), gate.deployment_secret,
                McpServerStore(store.db_path),
                AssetStore(store.db_path, lambda: Path(store.db_path()).parent
                           / "workflow_assets"),
                ExportStore(store.db_path, lambda: Path(store.db_path()).parent
                            / "workflow_exports"),
            ))

    async def __call__(self, scope: Scope, receive: Receive, send: Send,
                       result: AuthResult) -> None:
        if scope["type"] != "http":
            await send({"type": "websocket.close", "code": 1008})
            return
        request = Request(scope, receive)
        response = await self._dispatch(request, result)
        response.headers["cache-control"] = "no-store"
        await response(scope, receive, send)

    async def _dispatch(self, request: Request, result: AuthResult) -> Response:
        name = request.url.path[len(PREFIX):]
        method = request.method.upper()
        if self.run_endpoints is not None and name.startswith("hooks/"):
            return await self.run_endpoints.hook(request, name)
        if self.run_endpoints is not None and (
                name.startswith(("workflows/", "runs/", "secrets/", "mcp-servers/",
                                 "workflow-assets/", "exports/"))
                or name in ("secrets", "outbound", "mcp-servers", "workflow-assets", "runs",
                            "step-readiness")):
            return await self.run_endpoints.owner(request, result, name)
        if name != "workflows":
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        identity = result.identity
        if identity is None:
            return JSONResponse({"detail": result.error or "login required"}, status_code=401)
        if identity is MASTER_KEY_IDENTITY:
            return JSONResponse({"detail": "workflows belong to a signed-in user"},
                                status_code=403)
        if method in ("GET", "HEAD"):
            stored = await asyncio.to_thread(self.workflows.get, identity.sub)
            return JSONResponse(_stored_json(stored.data, stored.revision))
        if method != "PUT":
            return JSONResponse({"detail": "Method Not Allowed"}, status_code=405)
        if result.transport is CredentialTransport.COOKIE and not cookie_csrf_allowed(request):
            return JSONResponse({"detail": "CSRF validation failed"}, status_code=403)
        return await self._put(request, identity.sub)

    async def _put(self, request: Request, sub: str) -> Response:
        try:
            body = json.loads(await _read_body(request, MAX_BODY))
        except _TooLarge:
            return JSONResponse({"detail": "workflow library too large"}, status_code=413)
        except ValueError:
            return JSONResponse({"detail": "invalid JSON"}, status_code=422)
        library = body.get("library") if isinstance(body, dict) else None
        base = body.get("base_revision") if isinstance(body, dict) else None
        if (not isinstance(library, dict) or not isinstance(library.get("documents"), list)
                or not isinstance(base, int) or isinstance(base, bool) or base < 0):
            return JSONResponse({"detail": "expected {library: {documents: [...]}, "
                                           "base_revision: int}"}, status_code=422)
        data = json.dumps(library, separators=(",", ":"))
        try:
            revision = await asyncio.to_thread(self.workflows.put, sub, data, base)
        except Conflict as exc:
            return JSONResponse(_stored_json(exc.current.data, exc.current.revision),
                                status_code=409)
        return JSONResponse({"revision": revision})
