"""Let a signed-in administrator install engines from the UI (fork plan D3).

Upstream allows engine installs and removals only from the desktop's own
loopback address (``require_desktop``) and reports ``install_allowed`` from the
same check. Behind the gate every caller has a synthetic peer address, so in
a Docker deployment nobody could install CosyVoice or the audio.cpp runtime
without a shell in the container. Here a caller with the admin role passes
that check on these routes only; every other ``require_desktop`` route keeps
upstream's check, and the SoniTranslate dub stays disabled by the policy.
The install itself sets the engine's environment and needs no restart
(``services.sidecar_install._persist``).
"""
from __future__ import annotations

import json

from starlette.requests import Request
from starlette.types import Send

from xelto.config import ADMIN_PEER

ADMIN_INSTALL_ROUTES = frozenset({
    "/engines/sidecar/{engine_id}/install",
    "/engines/audiocpp/runtime/install",
    # Desktop-only since v0.6.1 (#4749): translator installs and removals.
    "/engines/translation/{engine_id}/install",
    "/engines/translation/{engine_id}",
    "/engines/translation/argos/packs/install",
})
# The fork's own desktop-only routes an admin may use: engine catalog
# manifests decide what a later install puts on the server (fork plan K4,
# xelto.engine_catalog.router.MANIFEST_WRITE_ROUTES).
FORK_INSTALL_ROUTES = frozenset({
    "/xelto/engine-catalog/manifests",
    "/xelto/engine-catalog/manifests/{engine_id}",
    # Model downloads into the Ollama service (fork plan K5).
    "/xelto/engine-catalog/ollama/{engine_id}/pull",
    "/xelto/engine-catalog/ollama/{engine_id}",
})
INSTALL_STATUS_ROUTES = frozenset({
    "/engines/sidecar/{engine_id}/install/status",
    "/engines/audiocpp/runtime/install/status",
})
# Status bodies are a few kilobytes; anything bigger passes through untouched.
_MAX_STATUS_BODY = 512 * 1024


def is_signed_in_admin(request: Request) -> bool:
    from core.auth import PrincipalKind, principal_for

    host = request.client.host if request.client else None
    return host == ADMIN_PEER and principal_for(request).kind in (
        PrincipalKind.API_KEY, PrincipalKind.ADMIN_SESSION)


def admit_admin_installs(app) -> None:
    from api.dependencies import require_desktop

    def desktop_or_admin_install(request: Request) -> None:
        route = request.scope.get("route")
        path = getattr(route, "path", None)
        if (path in ADMIN_INSTALL_ROUTES or path in FORK_INSTALL_ROUTES) and is_signed_in_admin(request):
            return
        require_desktop(request)

    desktop_or_admin_install.__xelto_wrapped__ = True
    app.dependency_overrides[require_desktop] = desktop_or_admin_install


def allow_install(send: Send) -> Send:
    """Report ``install_allowed: true`` in an install-status response."""
    start = None
    chunks: list[bytes] = []
    size = 0

    async def rewriting(message) -> None:
        nonlocal start, size
        if message["type"] == "http.response.start":
            start = message
            return
        if message["type"] != "http.response.body" or start is None:
            await send(message)
            return
        chunks.append(message.get("body", b""))
        size += len(chunks[-1])
        if message.get("more_body") and size <= _MAX_STATUS_BODY:
            return
        body = b"".join(chunks)
        more = bool(message.get("more_body"))
        if not more and start["status"] == 200:
            body = _allowed(body)
        headers = [(k, v) for k, v in start.get("headers", []) if k.lower() != b"content-length"]
        if not more:
            headers.append((b"content-length", str(len(body)).encode()))
        await send({**start, "headers": headers})
        start = None
        await send({"type": "http.response.body", "body": body, "more_body": more})

    return rewriting


def _allowed(body: bytes) -> bytes:
    try:
        data = json.loads(body)
    except ValueError:
        return body
    if not isinstance(data, dict) or "install_allowed" not in data:
        return body
    data["install_allowed"] = True
    return json.dumps(data).encode()
