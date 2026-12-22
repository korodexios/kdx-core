"""Which ``Host`` names and cookies the control plane trusts.

Pure functions with no listener behind them: the server asks, these answer. Kept apart from
``ipc`` so the browser-facing rules (DNS rebinding, the console's session cookie) can be read
and tested on their own.
"""

from __future__ import annotations

import contextlib
import functools
import ipaddress
import re
import socket
import urllib.parse
from collections.abc import Iterable, Mapping
from typing import Any

LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")
SESSION_COOKIE = "kdx_session"
"""Prefix of the HttpOnly session cookie (``kdx_session_<port>``, see ``ui_session``)."""


def is_loopback_host(host: str) -> bool:
    """Return True when only this machine can reach the bind address."""
    return str(host).strip() in LOOPBACK_HOSTS


def host_name(host_header: str) -> str:
    """Return the host part of a 'Host' header: 'a:1' -> 'a', '[::1]:1' -> '::1'."""
    text = host_header.strip().lower()
    if text.startswith("["):
        return text[1:].split("]", 1)[0]
    return text.rsplit(":", 1)[0] if text.count(":") == 1 else text


def is_ip_literal(name: str) -> bool:
    """Return True when *name* is an IPv4 or IPv6 address, not a DNS name."""
    try:
        ipaddress.ip_address(str(name).strip().strip("[]").split("%", 1)[0])
    except ValueError:
        return False
    return True


@functools.lru_cache(maxsize=1)
def own_host_names() -> frozenset[str]:
    """Return the names this machine calls itself: its hostname and '<host>.local'.

    Only the local hostname is read - never DNS. A reverse lookup ('socket.getfqdn')
    can stall for seconds (it did on macOS), and it would run inside the first request
    that carries a foreign Host header. A DNS name the machine is reached by belongs in
    core.ipc.allowed_hosts.
    """
    names: set[str] = set()
    with contextlib.suppress(OSError):
        host = socket.gethostname().strip().lower()
        short = host.split(".", 1)[0]
        for name in {host, short}:
            if name:
                names.update({name, f"{name}.local"})
    return frozenset(names)


def host_refusal(host_text: str, *, loopback_bind: bool, allowed: Iterable[str]) -> str | None:
    """Return why the 'Host' header *host_text* must be refused, or None to serve it.

    A loopback bind answers loopback names only. On a LAN bind a rebinding page sends its own
    name as Host and Origin alike, so only the names this machine really answers to tell the
    two apart: address literals are safe (rebinding needs a DNS name), so are this machine's
    own names (listing a first domain must not lock out the bare host name that worked
    before), and any other name must be in *allowed*.
    """
    name = host_name(host_text)
    if loopback_bind:
        if not is_loopback_host(name):
            return f"Host {host_text!r} is not a loopback name for a loopback control plane"
        return None
    listed = {str(item).strip().lower() for item in allowed if str(item).strip()}
    listed |= {host_name(item) for item in listed}
    if listed:
        if not (is_loopback_host(name) or name in listed or name in own_host_names()):
            return _refused_name(host_text, name, "is not in core.ipc.allowed_hosts")
    elif not (is_loopback_host(name) or is_ip_literal(name) or name in own_host_names()):
        return _refused_name(host_text, name, "is not an address or a name of this machine")
    return None


_PLAIN_NAME = re.compile(r"[a-z0-9._:\[\]-]+")


def _refused_name(host_text: str, name: str, why: str) -> str:
    """Return the refusal for *host_text* with the exact command that lets it in.

    The header is client-controlled: it is shown escaped (``repr``), and only a plain name is
    ever put into the command a person is told to run.
    """
    shown = name if _PLAIN_NAME.fullmatch(name) else "<host>"
    return (
        f"Host {host_text!r} {why}. To allow it run: "
        f"kdx config set core.ipc.allowed_hosts '[\"{shown}\"]' "
        f"(add the names already listed; for a domain behind a proxy also set core.ui.public_url) "
        "and 'kdx reload'"
    )


def origin_refusal(origin_text: str, host_text: str) -> str | None:
    """Return why the 'Origin' header must be refused for this 'Host', or None."""
    parsed = urllib.parse.urlsplit(origin_text)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return f"Origin {origin_text!r} is not a web origin this control plane serves"
    if not host_text or parsed.netloc.lower() != host_text.lower():
        return f"Origin {origin_text!r} is not this control plane's own origin"
    return None


CORS_PREFLIGHT = {
    "Access-Control-Allow-Methods": "GET, HEAD, POST, PUT, PATCH, DELETE",
    "Access-Control-Allow-Headers": "Authorization, Content-Type, X-Kdx-Token",
    "Access-Control-Max-Age": "600",
}
"""What a preflight for a listed origin is told; credentials (cookies) are never allowed."""


def clean_origins(items: Iterable[Any]) -> tuple[str, ...]:
    """Return the usable entries of core.ipc.cors_origins: exact 'scheme://host[:port]'.

    CORS is off while the list is empty. An entry is one web app's origin, written in full;
    '*', 'null', a path, a password or any other scheme is dropped, so no entry can open
    the control plane to every page.
    """
    kept: list[str] = []
    for item in items:
        text = str(item).strip().lower().removesuffix("/")
        parsed = urllib.parse.urlsplit(text)
        plain = not (parsed.path or parsed.query or parsed.fragment or "@" in parsed.netloc)
        if parsed.scheme in ("http", "https") and parsed.netloc and plain and "*" not in text:
            kept.append(f"{parsed.scheme}://{parsed.netloc}")
    return tuple(dict.fromkeys(kept))


def listed_origin(origin_text: str | None, listed: Iterable[str]) -> str:
    """Return the request's Origin when core.ipc.cors_origins lists it, else ''."""
    text = str(origin_text or "").strip().lower()
    return text if text and text in listed else ""


def cors_headers(origin: str, *, preflight: bool = False) -> dict[str, str]:
    """Return the CORS answer for a listed *origin* ('' answers nothing)."""
    if not origin:
        return {}
    return {
        "Access-Control-Allow-Origin": origin,
        "Vary": "Origin",
        **(CORS_PREFLIGHT if preflight else {}),
    }


def browser_refusal(
    host: str | None,
    origin: str | None,
    *,
    loopback_bind: bool,
    allowed: Iterable[str],
    cors: Iterable[str] = (),
) -> str | None:
    """Return why a browser-borne request must be refused, or None to serve it.

    Two attacks reach a local daemon through a web browser. A foreign page can POST
    a CORS 'simple' request (text/plain, no preflight) straight at 127.0.0.1, and a
    DNS-rebinding page can make the browser treat the daemon as its own origin. The
    first always carries an 'Origin' that is not the daemon's own; the second carries
    a 'Host' that is not a loopback name. Neither header is sent by the CLI, curl, or
    a Docker probe, so refusing them costs no legitimate client anything. The Host check
    holds for every request; an Origin listed in *cors* (core.ipc.cors_origins) is let
    through and must still present a token.
    """
    host_text = str(host or "").strip()
    if host_text:
        refusal = host_refusal(host_text, loopback_bind=loopback_bind, allowed=allowed)
        if refusal:
            return refusal
    origin_text = str(origin or "").strip()
    if not origin_text or listed_origin(origin_text, tuple(cors)):
        return None
    return origin_refusal(origin_text, host_text)


def cookie_token(headers: Mapping[str, str] | Any) -> str:
    """Return the session value in this daemon's cookie (``kdx_session_<port>``), or ''."""
    from .ui_session import presented  # the session module needs users; keep this one light

    return presented(headers)
