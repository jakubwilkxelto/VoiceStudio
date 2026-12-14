"""ASGI gate for multi-user mode.

Sits just inside CORS (see :mod:`xelto.install`), so preflights and its own
refusals keep the CORS and backend-marker headers while every upstream gate
runs after it. For each request it:

1. serves the sign-in endpoints (``/api/auth/oidc/*``) itself;
2. resolves the caller (Keycloak JWT or session cookie; nothing upstream),
   and serves the fork's per-user data (``/api/xelto/*``, :mod:`xelto.user_data`),
   including workflow runs and their webhooks (:mod:`xelto.workflows`);
3. applies the route policy and, for cookie callers, CSRF;
4. checks that what the path names (a dub job, task, batch job, bundle,
   profile or file), and the ids a few routes take in their JSON body, belong
   to the caller, answering 404 otherwise (:mod:`xelto.resolvers`);
5. hands upstream an attached principal and a synthetic client address, so
   upstream gates that look at ``request.client.host`` cannot mistake a
   reverse proxy or an in-process caller for the trusted local machine;
6. runs the request inside the caller's identity context, claims for the
   caller the files the response points to, and trims the lists upstream
   builds outside the database to the caller's items.
"""
from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import time

from starlette.requests import HTTPConnection
from starlette.routing import Match, Mount
from starlette.types import ASGIApp, Receive, Scope, Send

from core.auth import (
    ADMIN_CAPABILITIES,
    CONSUME_CAPABILITIES,
    AuthPrincipal,
    CredentialTransport,
    PrincipalKind,
)
from core.csrf import (
    CSRF_HEADER,
    CSRF_VALUE,
    SAFE_HTTP_METHODS,
    cookie_csrf_allowed,
    origin_allowed,
)
from xelto.authn import Authenticator, AuthResult
from xelto.bff import PREFIX as SIGN_IN_PREFIX
from xelto.bff import SignInEndpoints
from xelto import store
from xelto.user_data import PREFIX as USER_DATA_PREFIX
from xelto.user_data import UserDataEndpoints
from xelto.workflow_store import WorkflowStore
from xelto.config import ADMIN_PEER, USER_PEER
from xelto.db_views import NO_IDENTITY_REFUSAL, OWNERSHIP_REFUSAL
from xelto.engine_install import INSTALL_STATUS_ROUTES, allow_install
from xelto.identity import Identity, system_scope, use_identity
from xelto.navigation import clear_session_header, is_html_navigation, starting_page
from xelto.policy import BODY_OWNERS, Owner, RouteClass, classify, path_owner
from xelto.resolvers import LIST_FILTERS, body_visible, filter_list, visible
from xelto.resources import ResponseTap

logger = logging.getLogger("omnivoice.xelto")

ANONYMOUS_PEER = "192.0.2.30"
SESSION_EXPIRED = "session expired"  # xelto.authn
_STATE_KEY = "auth_principal"  # core.auth._AUTH_STATE_KEY
# Largest JSON body the gate reads to check the ids it names.
MAX_CHECKED_BODY = 1024 * 1024


def match_route(routes, scope: Scope) -> tuple[str | None, dict]:
    """The template and path parameters of the route ``scope`` resolves to.

    Templates use the snapshot's spelling. A method mismatch
    (``Match.PARTIAL``) still names the route; a mount yields its prefix plus
    ``/*`` (``/audio/*``, the SPA's ``/*``), which policy globs match, and its
    remaining path as the ``path`` parameter. Routes are read live: upstream
    adds some after start.
    """
    partial = None
    for route in routes:
        match, child = route.matches(scope)
        if match is Match.NONE:
            continue
        template = f"{route.path}/*" if isinstance(route, Mount) else route.path
        params = dict(child.get("path_params") or {})
        if isinstance(route, Mount):
            # Starlette keeps the mount's remainder out of path_params.
            params["path"] = scope["path"][len(route.path):]
        if match is Match.FULL:
            return template, params
        partial = partial or (template, params)
    return partial or (None, {})


def route_template(routes, scope: Scope) -> str | None:
    return match_route(routes, scope)[0]


def principal_and_peer(result: AuthResult) -> tuple[AuthPrincipal, str]:
    identity = result.identity
    if identity is None:
        return AuthPrincipal(PrincipalKind.ANONYMOUS, frozenset()), ANONYMOUS_PEER
    if identity.is_admin:
        kind = PrincipalKind.API_KEY if result.master_key else PrincipalKind.ADMIN_SESSION
        return (AuthPrincipal(kind, ADMIN_CAPABILITIES, result.credential_id, result.transport),
                ADMIN_PEER)
    return (AuthPrincipal(PrincipalKind.TRUSTED_NETWORK, CONSUME_CAPABILITIES,
                          result.credential_id, result.transport), USER_PEER)


class XeltoMultiUserMiddleware:
    def __init__(self, app: ASGIApp, *, routes_app, auth: Authenticator) -> None:
        self.app = app
        self._routes_app = routes_app
        self._auth = auth
        self._sign_in = SignInEndpoints(auth)
        self._user_data = UserDataEndpoints(WorkflowStore(store.db_path), gate=self)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            # Startup and shutdown act for nobody: sweeps, migrations and the
            # workers started here use plain connections. Each queued task
            # takes its submitter's identity (xelto.hooks, xelto.propagation).
            with system_scope():
                await self.app(scope, receive, send)
            return
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        if scope["path"].startswith(SIGN_IN_PREFIX):
            await self._sign_in(scope, receive, send)
            return

        conn = HTTPConnection(scope)
        result = await self._auth.authenticate(conn)
        if scope["path"].startswith(USER_DATA_PREFIX):
            await self._user_data(scope, receive, send, result)
            return
        await self._gated(scope, receive, send, result, conn)

    @property
    def public_url(self) -> str:
        return self._auth.settings.public_url

    @property
    def deployment_secret(self) -> str:
        return self._auth.settings.secret

    def dispatch_as(self, identity: Identity) -> ASGIApp:
        """An ASGI app that serves upstream routes as ``identity``, inside this gate.

        For work the server does on a user's behalf with no request of theirs
        in flight (fork G2: a workflow run started by a webhook). Each call
        takes exactly the path a request authenticated as ``identity`` takes:
        route policy, ownership of what it names, the attached principal,
        the identity context and the claiming of files the response points
        to. Never the fork's own endpoints or sign-in, so it cannot recurse.
        """
        result = AuthResult(identity, CredentialTransport.HEADER, f"workflow:{identity.sub}")

        async def app(scope: Scope, receive: Receive, send: Send) -> None:
            path = scope.get("path", "")
            if scope["type"] != "http" or path.startswith((USER_DATA_PREFIX, SIGN_IN_PREFIX)):
                await _deny(scope, receive, send, 404, "Not Found")
                return
            # What Starlette.__call__ sets before the middleware a request passes.
            scope.setdefault("app", self._routes_app)
            await self._gated(scope, receive, send, result, HTTPConnection(scope))

        return app

    async def _gated(self, scope: Scope, receive: Receive, send: Send, result: AuthResult,
                     conn: HTTPConnection) -> None:
        method = "WS" if scope["type"] == "websocket" else str(scope["method"]).upper()
        template, params = match_route(self._routes_app.router.routes, scope)
        if template is None and is_html_navigation(scope):
            # A page load before upstream mounts the SPA: the server is starting.
            status, headers, body = starting_page(scope)
            if result.error == SESSION_EXPIRED:
                headers.append(clear_session_header(self._auth.settings))
            await send({"type": "http.response.start", "status": status, "headers": headers})
            await send({"type": "http.response.body",
                        "body": b"" if method == "HEAD" else body})
            return
        template = template or scope["path"]
        policy_method = "GET" if method == "HEAD" else method
        route_class, _ = classify(policy_method, template)

        refusal = self._refusal(route_class, method, result, conn)
        if refusal is not None:
            # A stale cookie would keep failing every request until it expires.
            extra = ([clear_session_header(self._auth.settings)]
                     if result.error == SESSION_EXPIRED and refusal[0] == 401 else [])
            await _deny(scope, receive, send, *refusal, headers=extra)
            return

        identity = result.identity
        if identity is not None and route_class is not RouteClass.PUBLIC:
            owner = path_owner(policy_method, template)
            if owner is not None and not await self._visible(owner, template, params, identity):
                await _deny(scope, receive, send, 404, "Not Found")
                return
            body_owner = BODY_OWNERS.get((policy_method, template))
            if body_owner is not None:
                checked = await self._body_check(receive, body_owner, identity)
                if isinstance(checked, tuple):
                    await _deny(scope, receive, send, *checked)
                    return
                receive = checked

        if result.transport is CredentialTransport.COOKIE and method in SAFE_HTTP_METHODS:
            scope["headers"] = same_origin_get_headers(scope["headers"],
                                                       self._auth.settings.public_url)
        started_at = time.time()
        principal, peer = principal_and_peer(result)
        state = scope.setdefault("state", {})
        state["xelto_peer"] = scope.get("client")
        state[_STATE_KEY] = principal
        scope["client"] = (peer, 0)
        started = False
        out = send
        if scope["type"] == "http" and identity is not None:
            list_filter = LIST_FILTERS.get((policy_method, template))
            if list_filter is not None:
                out = _filtered(send, *list_filter, identity)
            elif route_class is not RouteClass.PUBLIC:
                out = _tapped(send, ResponseTap(identity.sub, started_at))
            if identity.is_admin and template in INSTALL_STATUS_ROUTES:
                out = allow_install(out)

        async def tracked(message) -> None:
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await out(message)

        try:
            with use_identity(result.identity):
                await self.app(scope, receive, tracked)
        except sqlite3.DatabaseError as exc:
            if str(exc).startswith(NO_IDENTITY_REFUSAL):
                # Work inside this request lost the caller's identity: a bug
                # in the fork's propagation, never the caller's fault.
                logger.error("xelto: %s %s wrote without an identity", method, template,
                             exc_info=True)
                if scope["type"] != "http" or started:
                    raise
                await _deny(scope, receive, send, 500, "internal error: request lost its identity")
                return
            # The base-table guard refused a write: in practice a shared demo
            # voice, since other users' rows are not even visible.
            if scope["type"] != "http" or started or not str(exc).startswith(OWNERSHIP_REFUSAL):
                raise
            await _deny(scope, receive, send, 403, "This item is shared and read-only.")

    async def _visible(self, owner: Owner, template: str, params: dict, identity: Identity) -> bool:
        def check() -> bool:
            with use_identity(identity):
                return visible(owner, template, params, identity, self._auth.settings.files_mode)

        return await asyncio.to_thread(check)

    async def _body_check(self, receive: Receive, body_owner: tuple[str, Owner],
                          identity: Identity) -> Receive | tuple[int, str]:
        """Read the body, check the id it names, and hand upstream a replay of it."""
        chunks: list[bytes] = []
        size = 0
        while True:
            message = await receive()
            if message["type"] != "http.request":
                return 400, "request body incomplete"
            chunk = message.get("body", b"")
            size += len(chunk)
            if size > MAX_CHECKED_BODY:
                return 413, "request body too large"
            chunks.append(chunk)
            if not message.get("more_body"):
                break
        body = b"".join(chunks)
        field, owner = body_owner
        try:
            data = json.loads(body) if body.strip() else {}
        except ValueError:
            data = None  # upstream answers malformed JSON itself
        value = data.get(field) if isinstance(data, dict) else None

        def check() -> bool:
            with use_identity(identity):
                return body_visible(owner, field, value, identity, self._auth.settings.files_mode)

        if not await asyncio.to_thread(check):
            return 404, "Not Found"
        replayed = False

        async def replay():
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        return replay

    def _refusal(self, route_class: RouteClass, method: str, result: AuthResult,
                 conn: HTTPConnection) -> tuple[int, str] | None:
        if route_class is RouteClass.PUBLIC:
            return None
        if route_class is RouteClass.DISABLED:
            return 403, "not available in multi-user mode"
        identity = result.identity
        if identity is None:
            return 401, result.error or "login required"
        needs_admin = route_class is RouteClass.ADMIN or (
            route_class is RouteClass.USER_READ_ADMIN_WRITE and method not in SAFE_HTTP_METHODS
        )
        if needs_admin and not identity.is_admin:
            return 403, "admin role required"
        if result.transport is CredentialTransport.COOKIE:
            if method == "WS":
                if not origin_allowed(conn):
                    return 403, "browser origin rejected"
            elif method not in SAFE_HTTP_METHODS and not cookie_csrf_allowed(conn):
                return 403, "CSRF validation failed"
        return None


def same_origin_get_headers(headers: list[tuple[bytes, bytes]],
                            public_url: str) -> list[tuple[bytes, bytes]]:
    """Name the app's origin on a same-origin GET the browser sent without one.

    Upstream's side-effectful GETs (``require_admin_action``: LLM model lists,
    engine probes) accept a cookie only with the CSRF marker, an allowed
    ``Origin`` and ``Sec-Fetch-Site: same-origin``. Browsers omit ``Origin`` on
    same-origin GETs, so behind the sign-in cookie these routes always failed
    (403 "loopback origin required"). ``Sec-Fetch-Site`` is set by the browser
    and cannot be forged by a page, so with it and the marker present, the
    origin is the app's own. A request carrying any ``Origin`` keeps it.
    """
    present = {name.lower(): value for name, value in headers}
    if (b"origin" in present
            or present.get(b"sec-fetch-site") != b"same-origin"
            or present.get(CSRF_HEADER.encode()) != CSRF_VALUE.encode()):
        return headers
    return [*headers, (b"origin", public_url.encode("latin-1"))]


def _tapped(send: Send, tap: ResponseTap) -> Send:
    async def tapping(message) -> None:
        # Claim before the client can follow the link.
        if message["type"] == "http.response.start":
            await asyncio.to_thread(tap.start, message)
        elif message["type"] == "http.response.body" and tap.scan:
            await asyncio.to_thread(tap.body, message.get("body", b""))
        await send(message)

    return tapping


def _filtered(send: Send, key, predicate, identity: Identity) -> Send:
    """Buffer a list response and pass on only the caller's items."""
    start = None
    chunks: list[bytes] = []

    async def filtering(message) -> None:
        nonlocal start
        if message["type"] == "http.response.start":
            start = message
            return
        if message["type"] != "http.response.body" or start is None:
            await send(message)
            return
        chunks.append(message.get("body", b""))
        if message.get("more_body"):
            return
        body = b"".join(chunks)
        if 200 <= start["status"] < 300:
            keep = await asyncio.to_thread(predicate, identity)
            body = filter_list(body, key, keep)
        headers = [(k, v) for k, v in start.get("headers", []) if k.lower() != b"content-length"]
        headers.append((b"content-length", str(len(body)).encode()))
        await send({**start, "headers": headers})
        await send({"type": "http.response.body", "body": body})

    return filtering


async def _deny(scope: Scope, receive: Receive, send: Send, status: int, detail: str,
                headers: list[tuple[bytes, bytes]] | None = None) -> None:
    if scope["type"] == "websocket":
        await receive()
        await send({"type": "websocket.close", "code": 1008, "reason": detail})
        return
    body = json.dumps({"detail": detail}).encode()
    await send({
        "type": "http.response.start",
        "status": status,
        "headers": [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode()),
            (b"cache-control", b"no-store"),
            *(headers or []),
        ],
    })
    await send({"type": "http.response.body", "body": body})
