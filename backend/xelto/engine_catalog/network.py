"""Where an ``openai-http`` catalog engine may send users' text (fork plan, decision 2026-12-18).

Only to the server's private network: the Docker/LAN services an admin runs
next to the app (vLLM-Omni, Speaches, …). Refused, so user content never
leaves the company and the app cannot be pointed at its own internals:

- the public internet;
- loopback (``localhost``, 127.0.0.0/8, ::1): the app's own container;
- link-local (169.254.0.0/16, fe80::/10), which includes cloud metadata
  services (169.254.169.254);
- unspecified, multicast and reserved addresses.

The rule runs twice: on the manifest (an IP literal must already pass) and
before every request, on every address the host name resolves to.
"""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit


class EndpointRefused(ValueError):
    pass


def _allowed(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    if (address.is_loopback or address.is_link_local or address.is_unspecified
            or address.is_multicast or address.is_reserved):
        return False
    # is_private covers RFC 1918, fc00::/7 and the documentation ranges; the
    # exclusions above already took loopback and link-local out of it.
    return address.is_private


def _parts(url: str) -> tuple[str, int | None]:
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise EndpointRefused("not a valid URL") from None
    host = (parts.hostname or "").lower().rstrip(".")
    if parts.scheme not in ("http", "https") or not host or parts.username or parts.password:
        raise EndpointRefused("must be an http(s) URL without credentials")
    return host, port


def check_static(url: str) -> None:
    """What can be judged without DNS: scheme, credentials, IP literals, localhost."""
    host, _ = _parts(url)
    if host == "localhost" or host.endswith(".localhost"):
        raise EndpointRefused("localhost is the app itself; use the service's name on the network")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return
    if not _allowed(address):
        raise EndpointRefused("only addresses on the private network are allowed")


def check_resolved(url: str) -> None:
    """Before a request: every address the host resolves to must be private."""
    check_static(url)
    host, port = _parts(url)
    try:
        infos = socket.getaddrinfo(host, port or 80, proto=socket.IPPROTO_TCP)
    except OSError:
        raise EndpointRefused("the server's name does not resolve") from None
    addresses = {ipaddress.ip_address(info[4][0].split("%", 1)[0]) for info in infos}
    if not addresses or not all(_allowed(a) for a in addresses):
        raise EndpointRefused("the server is not on the private network")
