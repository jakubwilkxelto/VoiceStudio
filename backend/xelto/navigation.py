"""Browser navigation the gate answers with a page, not JSON (fork plan F1).

While the server starts, upstream has not yet mounted the SPA at ``/``, so a
page load matched no route, fell to the ADMIN default and got a raw
``{"detail": "session expired"}``. A navigation that matches no route now gets
a small self-refreshing "starting" page; once the SPA is mounted it claims
every path and the app's own sign-in redirect takes over.
"""
from __future__ import annotations

from starlette.responses import Response
from starlette.types import Scope

from xelto.config import Settings

_NOT_PAGES = ("/api/", "/ws", "/audio", "/mcp")
RETRY_SECONDS = 3

_TEXT = {
    "en": ("VoiceStudio is starting", "VoiceStudio is starting…",
           "This page reloads by itself when the server is ready."),
    "pl": ("VoiceStudio uruchamia się", "VoiceStudio uruchamia się…",
           "Strona odświeży się sama, gdy serwer będzie gotowy."),
}


def _header(scope: Scope, name: bytes) -> str:
    for key, value in scope.get("headers", []):
        if key.lower() == name:
            return value.decode("latin-1")
    return ""


def is_html_navigation(scope: Scope) -> bool:
    """A browser page load: GET/HEAD asking for HTML, outside the API paths."""
    if scope.get("type") != "http" or str(scope.get("method", "")).upper() not in ("GET", "HEAD"):
        return False
    path = scope.get("path", "")
    if any(path == prefix.rstrip("/") or path.startswith(prefix) for prefix in _NOT_PAGES):
        return False
    return "text/html" in _header(scope, b"accept").lower()


def _language(scope: Scope) -> str:
    for part in _header(scope, b"accept-language").lower().split(","):
        tag = part.split(";")[0].strip()[:2]
        if tag in _TEXT:
            return tag
    return "en"


def starting_page(scope: Scope) -> tuple[int, list[tuple[bytes, bytes]], bytes]:
    lang = _language(scope)
    title, heading, note = _TEXT[lang]
    body = (
        f'<!DOCTYPE html><html lang="{lang}"><head><meta charset="utf-8">'
        f'<meta http-equiv="refresh" content="{RETRY_SECONDS}">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{title}</title>"
        "<style>body{font-family:system-ui,sans-serif;display:grid;place-items:center;"
        "min-height:100vh;margin:0;color:#444}main{text-align:center}</style></head>"
        f"<body><main><h1>{heading}</h1><p>{note}</p></main></body></html>"
    ).encode()
    headers = [
        (b"content-type", b"text/html; charset=utf-8"),
        (b"content-length", str(len(body)).encode()),
        (b"cache-control", b"no-store"),
        (b"retry-after", str(RETRY_SECONDS).encode()),
    ]
    return 503, headers, body


def clear_cookie(response: Response, settings: Settings, name: str) -> None:
    response.delete_cookie(name, path="/", httponly=True,
                           secure=settings.secure_cookies, samesite="lax")


def clear_session_header(settings: Settings) -> tuple[bytes, bytes]:
    """The ``Set-Cookie`` header that drops the session cookie."""
    response = Response()
    clear_cookie(response, settings, settings.session_cookie)
    return next((k, v) for k, v in response.raw_headers if k == b"set-cookie")
