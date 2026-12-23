"""The addresses people reach the web console by: what 'kdx ui' and 'kdx ui link' print.

A daemon bound to every interface announces itself to this machine as 127.0.0.1, which another
device cannot open. ``reachable_urls`` lists what it can: the public address when one is set,
then every address of this machine, then loopback. Finding the addresses sends no packet.
"""

from __future__ import annotations

import contextlib
import ipaddress
import socket
import threading
from typing import Any

from ...config.ui_fields import CONSOLE_PAGE
from ...kernel.ipc_client import IpcDiscovery
from ...kernel.ipc_wire import is_wildcard_host
from .login_cli import console_url
from .sign_in_settings import sign_in_settings

LOOKUP_SECONDS = 1.0
_ROUTE_PROBES = ((socket.AF_INET, "192.0.2.1"), (socket.AF_INET6, "2001:db8::1"))
"""Documentation addresses: a UDP 'connect' only asks the routing table, nothing is sent."""


def _named_addresses() -> list[str]:
    """Return what the host name resolves to; none after LOOKUP_SECONDS (a stuck resolver)."""
    found: list[str] = []

    def look() -> None:
        with contextlib.suppress(OSError):
            found.extend(str(info[4][0]) for info in socket.getaddrinfo(socket.gethostname(), None))

    worker = threading.Thread(target=look, name="kdx-host-lookup", daemon=True)
    worker.start()
    worker.join(LOOKUP_SECONDS)
    return list(found) if not worker.is_alive() else []


def _candidates() -> list[str]:
    """Return address texts of this machine: its host name's, and the routes' source addresses."""
    found = _named_addresses()
    for family, probe in _ROUTE_PROBES:
        with contextlib.suppress(OSError), socket.socket(family, socket.SOCK_DGRAM) as sock:
            sock.connect((probe, 9))
            found.append(str(sock.getsockname()[0]))
    return found


def machine_addresses() -> list[str]:
    """Return this machine's usable non-loopback addresses, each once (no link-local ones)."""
    kept: list[str] = []
    for text in _candidates():
        try:
            address = ipaddress.ip_address(text.split("%", 1)[0])
        except ValueError:
            continue
        unusable = address.is_loopback or address.is_link_local or address.is_unspecified
        if not (unusable or address.is_multicast or text in kept):
            kept.append(text)
    return kept


def reachable_urls(discovery: IpcDiscovery, public_url: str, path: str = CONSOLE_PAGE) -> list[str]:
    """Return the console addresses to hand out, best first; the loopback one is last.

    A wildcard bind lists every address of this machine; a bind to one address lists that
    address alone. *public_url* (``core.ui.public_url``) leads whenever it is set.
    """
    urls = [f"{public_url.rstrip('/')}{path}"] if public_url else []
    bound = discovery.bound_host or discovery.host
    if is_wildcard_host(bound):
        v4_only = ":" not in bound  # 0.0.0.0, not ::
        urls += [
            console_url(discovery, path, host)
            for host in machine_addresses()
            if not (v4_only and ":" in host)
        ]
    urls.append(console_url(discovery, path))
    return urls


def reachable_for(context: Any, discovery: IpcDiscovery, path: str = CONSOLE_PAGE) -> list[str]:
    """Return ``reachable_urls`` with the public address read from the config of *context*."""
    public_url = sign_in_settings(context.config, context.logs).public_url
    return reachable_urls(discovery, public_url, path)
