"""Who is asking: is a request local, is it secure, and which address is the client's.

Pure functions over the peer address and the request headers. A reverse proxy on the same
host connects from loopback, so loopback alone never means "local": the ``Host`` must be a
loopback name too and no forwarding header may be present. Forwarding headers are believed
only from a peer listed in ``core.ipc.trusted_proxies``.

A deployment that declares a proxy (``core.ui.public_url`` set or ``core.ipc.trusted_proxies``
non-empty) passes ``proxied=True`` to :func:`is_local`, which then never answers True: a
same-host nginx that forwards the default ``Host: 127.0.0.1`` without forwarding headers
would otherwise look local and get the no-code first-account path.
"""

from __future__ import annotations

import ipaddress
import urllib.parse
from collections.abc import Mapping, Sequence
from typing import Any

from korodexios_core.kernel.ipc_hosts import host_name

FORWARD_HEADERS = (
    "Forwarded",
    "X-Forwarded-For",
    "X-Forwarded-Proto",
    "X-Forwarded-Host",
    "X-Real-IP",
)


def _headers(headers: Mapping[str, str] | Any) -> dict[str, str]:
    """Return *headers* (dict or email Message) lower-cased, repeats joined by ', '."""
    found: dict[str, str] = {}
    for key, value in (headers or {}).items():
        name = str(key).lower()
        found[name] = f"{found[name]}, {value}" if name in found else str(value)
    return found


def _address(text: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """Parse an address; a port ('1.2.3.4:5', '[::1]:5') or zone ('fe80::1%eth0') is dropped."""
    text = str(text).strip()
    if text.startswith("["):
        text = text[1:].split("]", 1)[0]
    elif text.count(":") == 1:
        text = text.split(":", 1)[0]
    try:
        addr = ipaddress.ip_address(text.split("%", 1)[0])
    except ValueError:
        return None
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        return addr.ipv4_mapped
    return addr


def _is_trusted(peer: str, trusted: Sequence[str]) -> bool:
    addr = _address(peer)
    if addr is None:
        return False
    for entry in trusted:
        try:
            if addr in ipaddress.ip_network(str(entry).strip(), strict=False):
                return True
        except ValueError:
            continue
    return False


def _is_loopback_name(name: str) -> bool:
    if name == "localhost":
        return True
    addr = _address(name)
    return addr is not None and addr.is_loopback


def is_local(peer: str, headers: Mapping[str, str] | Any, *, proxied: bool = False) -> bool:
    """Return True only for a direct loopback request: loopback peer and Host, no forwarding.

    With *proxied* (a proxy is declared in the config) the answer is always False.
    """
    if proxied:
        return False
    found = _headers(headers)
    if any(name.lower() in found for name in FORWARD_HEADERS):
        return False
    if any(name.startswith("x-forwarded-") for name in found):
        return False
    addr = _address(peer)
    if addr is None or not addr.is_loopback:
        return False
    host = found.get("host", "").strip()
    return bool(host) and _is_loopback_name(host_name(host))


def client_address(peer: str, headers: Mapping[str, str] | Any, trusted: Sequence[str]) -> str:
    """Return the right-most untrusted X-Forwarded-For hop if *peer* is trusted, else *peer*.

    The answer is the normalised address; a hop that is no address ends the walk at *peer*.
    """
    peer_addr = _address(peer)
    own = str(peer_addr) if peer_addr is not None else peer
    if not _is_trusted(peer, trusted):
        return own
    value = _headers(headers).get("x-forwarded-for", "")
    for hop in reversed([part.strip() for part in value.split(",")]):
        addr = _address(hop)
        if addr is None:
            return own
        if not _is_trusted(str(addr), trusted):
            return str(addr)
    return own


def _origin_of(host: str, scheme: str) -> tuple[str, int]:
    """Return (name, port) of a Host header value, the scheme's default port when absent."""
    default = 443 if scheme == "https" else 80
    text = host.strip().lower()
    name = host_name(text)
    tail = (
        text.rsplit("]", 1)[-1] if text.startswith("[") else (text if text.count(":") == 1 else "")
    )
    port = tail.rsplit(":", 1)[-1] if ":" in tail else ""
    return name, int(port) if port.isdigit() else default


def is_secure(
    peer: str,
    headers: Mapping[str, str] | Any,
    *,
    tls: bool,
    trusted: Sequence[str],
    public_url: str,
) -> bool:
    """Return True for TLS, https via a trusted proxy, or a Host matching an https public_url.

    A trusted proxy's own X-Forwarded-Proto (its right-most element) decides when present.
    The public_url rule needs a loopback or trusted peer: a direct client may send any Host.
    """
    if tls:
        return True
    found = _headers(headers)
    behind_proxy = _is_trusted(peer, trusted)
    proto = found.get("x-forwarded-proto", "").rsplit(",", 1)[-1].strip().lower()
    if behind_proxy and proto:
        return proto == "https"
    addr = _address(peer)
    if not behind_proxy and not (addr is not None and addr.is_loopback):
        return False
    url = urllib.parse.urlsplit(str(public_url).strip())
    host = found.get("host", "").strip()
    if url.scheme != "https" or not url.hostname or not host:
        return False
    try:
        port = url.port or 443
    except ValueError:
        return False
    return _origin_of(host, "https") == (url.hostname.lower(), port)


def request_secure(server: Any, peer: str, headers: Mapping[str, str] | Any) -> bool:
    """Return whether the browser reached the running control plane *server* over https.

    The one answer for every cookie the daemon sets (sign-in, renewal, link, token): the
    server's own TLS, or its proxy facts ``server.front`` = (core.ipc.trusted_proxies,
    core.ui.public_url) read through :func:`is_secure`.
    """
    trusted, public_url = getattr(server, "front", None) or ((), "")
    tls = bool(getattr(server, "tls", False))
    return is_secure(peer, headers, tls=tls, trusted=trusted, public_url=public_url)


def clean_trusted_proxies(entries: Sequence[str]) -> tuple[str, ...]:
    """Return core.ipc.trusted_proxies; ValueError for an entry that is no IP or CIDR."""
    cleaned = []
    for entry in entries:
        text = str(entry).strip()
        if not text:
            continue
        try:
            ipaddress.ip_network(text, strict=False)
        except ValueError:
            raise ValueError(
                f"core.ipc.trusted_proxies: {text!r} is not an IP address or CIDR"
            ) from None
        cleaned.append(text)
    return tuple(cleaned)


def clean_public_url(value: str) -> str:
    """Return core.ui.public_url: empty or an http(s) URL with a host, else ValueError.

    A query or a fragment is refused: links are built by appending a path to the address.
    """
    text = str(value or "").strip()
    if not text:
        return ""
    parts = urllib.parse.urlsplit(text)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"core.ui.public_url: {text!r} is not an http(s) URL")
    if "?" in text or "#" in text:
        raise ValueError(
            f"core.ui.public_url: {text!r} has a query or fragment; give the address alone"
        )
    return text.rstrip("/")
