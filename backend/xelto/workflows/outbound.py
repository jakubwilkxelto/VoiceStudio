"""The one way a server workflow reaches the network (fork G2.2).

Every outbound call a workflow makes (an HTTP tool step, a result callback,
audio fetched from a URL) goes through :class:`Outbound`, so the policy cannot
drift between callers:

- Off unless the operator lists hosts. ``OMNIVOICE_WORKFLOW_OUTBOUND_HOSTS``
  names public hosts (``api.example.com``, ``*.example.com`` for subdomains);
  ``OMNIVOICE_WORKFLOW_OUTBOUND_PRIVATE_HOSTS`` names services on the internal
  network, each an explicit exception. Nothing listed, nothing leaves.
- http(s) only, no redirects (a 3xx fails the step instead of being followed),
  a time limit and a size limit read while streaming.
- Public hosts go through upstream's ``PublicDownloadTransport``: every request
  is pinned to a checked public address with the original TLS identity, so a
  listed name that resolves to (or is rebound to) a private address is refused.
  Private hosts use a plain client: the operator vouched for that name.

Errors carry a code only (``workflowRun.outbound_<code>``); a URL can hold a
secret, so it never reaches the run record or the log.
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
from dataclasses import dataclass
from urllib.parse import quote, urlsplit

import httpx

PUBLIC_ENV = "OMNIVOICE_WORKFLOW_OUTBOUND_HOSTS"
PRIVATE_ENV = "OMNIVOICE_WORKFLOW_OUTBOUND_PRIVATE_HOSTS"
TIMEOUT = 30.0
MAX_RESPONSE = 1024 * 1024
MAX_AUDIO = 50 * 1024 * 1024
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
MAX_HEADERS = 20
# Headers the transport owns; a step setting them could desynchronise the request.
_RESERVED_HEADERS = frozenset({"host", "content-length", "transfer-encoding", "connection"})
_HEADER_NAME = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]{1,100}$")


class OutboundRefused(Exception):
    """``code``: disabled, host_not_allowed, bad_url, private_address, redirect,
    too_large, timeout, http_status, unreachable, extract, secret_missing, request."""

    def __init__(self, code: str):
        super().__init__(f"workflowRun.outbound_{code}")
        self.code = code


def _hosts(name: str) -> tuple[str, ...]:
    raw = os.environ.get(name, "")
    return tuple(h.strip().lower().rstrip(".") for h in raw.split(",") if h.strip())


def _matches(host: str, pattern: str) -> bool:
    if pattern.startswith("*."):
        # A subdomain wildcard, never the bare domain, and only whole labels.
        return host.endswith(pattern[1:]) and host != pattern[2:]
    return fnmatch.fnmatchcase(host, pattern) if "*" in pattern else host == pattern


@dataclass(frozen=True)
class Policy:
    public: tuple[str, ...] = ()
    private: tuple[str, ...] = ()

    @classmethod
    def from_env(cls) -> Policy:
        return cls(_hosts(PUBLIC_ENV), _hosts(PRIVATE_ENV))

    @property
    def enabled(self) -> bool:
        return bool(self.public or self.private)

    def check(self, url: object) -> bool:
        """Raise unless ``url`` may be called; True when its host is a private exception."""
        if not self.enabled:
            raise OutboundRefused("disabled")
        if not isinstance(url, str) or len(url) > 4096:
            raise OutboundRefused("bad_url")
        try:
            parts = urlsplit(url)
            host = (parts.hostname or "").lower().rstrip(".")
            parts.port  # noqa: B018 - raises on a malformed port
        except ValueError:
            raise OutboundRefused("bad_url") from None
        if parts.scheme not in ("http", "https") or not host or parts.username or parts.password:
            raise OutboundRefused("bad_url")
        if any(_matches(host, p) for p in self.private):
            return True
        if any(_matches(host, p) for p in self.public):
            return False
        raise OutboundRefused("host_not_allowed")


def make_transport(private: bool) -> httpx.AsyncBaseTransport:
    """Tests replace this; production pins public hosts to checked addresses."""
    if private:
        return httpx.AsyncHTTPTransport()
    from services.public_download_transport import PublicDownloadTransport

    return PublicDownloadTransport()


@dataclass(frozen=True)
class Reply:
    status: int
    headers: httpx.Headers
    body: bytes


class Outbound:
    def __init__(self, policy: Policy | None = None):
        self.policy = policy or Policy.from_env()

    async def request(self, method: str, url: str, *, headers: dict[str, str] | None = None,
                      content: bytes | None = None, limit: int = MAX_RESPONSE) -> Reply:
        private = self.policy.check(url)
        from core.url_safety import UnsafeURLError

        transport = make_transport(private)
        try:
            async with httpx.AsyncClient(transport=transport, follow_redirects=False,
                                         timeout=TIMEOUT, trust_env=False) as client:
                async with client.stream(method, url, headers=headers, content=content) as response:
                    if 300 <= response.status_code < 400:
                        raise OutboundRefused("redirect")
                    declared = response.headers.get("content-length", "")
                    if declared.isdigit() and int(declared) > limit:
                        raise OutboundRefused("too_large")
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body += chunk
                        if len(body) > limit:
                            raise OutboundRefused("too_large")
                    if response.status_code >= 400:
                        raise OutboundRefused("http_status")
                    return Reply(response.status_code, response.headers, bytes(body))
        except OutboundRefused:
            raise
        except UnsafeURLError:
            raise OutboundRefused("private_address") from None
        except httpx.TimeoutException:
            raise OutboundRefused("timeout") from None
        except (httpx.HTTPError, OSError):
            raise OutboundRefused("unreachable") from None


# ── templates and extraction for the HTTP tool step

_PLACEHOLDER = re.compile(r"\{\{\s*(input_json|input|item\.name|secret\.([A-Z0-9_]{1,64}))\s*\}\}")


def render(template: str, *, value: str, item_name: str, secrets: dict[str, str],
           url: bool = False) -> str:
    """Fill ``{{input}}``, ``{{input_json}}``, ``{{item.name}}`` and ``{{secret.NAME}}``.

    In a URL every value is percent-encoded so it cannot add a path, query or
    host. Unknown placeholders are left as written.
    """
    def fill(match: re.Match) -> str:
        key, secret = match.group(1), match.group(2)
        if secret is not None:
            if secret not in secrets:
                raise OutboundRefused("secret_missing")
            text = secrets[secret]
        elif key == "input_json":
            text = json.dumps(value, ensure_ascii=False)
        elif key == "input":
            text = value
        else:
            text = item_name
        return quote(text, safe="") if url else text

    return _PLACEHOLDER.sub(fill, template)


_PATH_TOKEN = re.compile(r"([^.\[\]]+)|\[(\d+)\]")


def extract(data: object, path: str) -> object:
    """``data.items[0].text`` style lookup; a missing key or index fails the step."""
    position = 0
    path = path.strip()
    while position < len(path):
        if path[position] == ".":
            position += 1
            continue
        match = _PATH_TOKEN.match(path, position)
        if match is None:
            raise OutboundRefused("extract")
        key, index = match.groups()
        try:
            data = data[int(index)] if index is not None else data[key]  # type: ignore[index]
        except (KeyError, IndexError, TypeError):
            raise OutboundRefused("extract") from None
        position = match.end()
    return data


def valid_http_config(config: object) -> bool:
    """The step settings the editor saves; checked before any run is queued."""
    if not isinstance(config, dict):
        return False
    method, url = config.get("method", "GET"), config.get("url")
    headers = config.get("headers") or []
    if method not in METHODS or not isinstance(url, str) or not url.strip():
        return False
    if not valid_headers(headers):
        return False
    return all(isinstance(config.get(k, ""), str) for k in ("body", "extract"))


def valid_headers(headers: object) -> bool:
    """A list of ``{name, value}`` a request may carry (also MCP server headers)."""
    if not isinstance(headers, list) or len(headers) > MAX_HEADERS:
        return False
    for header in headers:
        if (not isinstance(header, dict) or not isinstance(header.get("name"), str)
                or not isinstance(header.get("value"), str)
                or not _HEADER_NAME.match(header["name"])
                or header["name"].lower() in _RESERVED_HEADERS
                or "\r" in header["value"] or "\n" in header["value"]):
            return False
    return True


async def call_http_step(outbound: Outbound, config: dict, *, value: str, item_name: str,
                         secrets: dict[str, str]) -> str:
    """Run one HTTP tool step; the reply (or the extracted field) as text."""
    fill = dict(value=value, item_name=item_name, secrets=secrets)
    url = render(config["url"].strip(), url=True, **fill)
    headers = {h["name"]: render(h["value"], **fill) for h in config.get("headers") or []}
    method = config.get("method", "GET")
    body = config.get("body") or ""
    content = render(body, **fill).encode("utf-8") if body and method != "GET" else None
    if content is not None and not any(k.lower() == "content-type" for k in headers):
        headers["Content-Type"] = "application/json" if body.lstrip().startswith(("{", "[")) \
            else "text/plain; charset=utf-8"
    reply = await outbound.request(method, url, headers=headers, content=content)
    path = (config.get("extract") or "").strip()
    text = reply.body.decode("utf-8", errors="replace")
    if not path:
        return text
    try:
        data = json.loads(text)
    except ValueError:
        raise OutboundRefused("extract") from None
    found = extract(data, path)
    return found if isinstance(found, str) else json.dumps(found, ensure_ascii=False)
