"""The token 'kdx status' presents: its own daemon's, only to that daemon's address."""

from __future__ import annotations

import urllib.parse
from pathlib import Path
from typing import TYPE_CHECKING

from ..constants import TAG_NOTE
from ..kernel.cli_contract import CliRequest
from ..kernel.ipc import DEFAULT_PORT, DISCOVERY_NAME, IpcDiscovery
from ..kernel.ipc_hosts import is_loopback_host
from ..kernel.ipc_wire import is_wildcard_host
from .render import tr, write_line

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ..kernel.chassis import Chassis


def target_token(request: CliRequest, chassis: Chassis, target: str) -> str:
    """Return the token a client command presents to *target*.

    '--token' always wins. Without it the project's own core.ipc.token is presented only
    to this machine: it is the built-in admin, and a typo in '--target' or a peer on the
    LAN must never receive it - least of all over plain http.
    """
    explicit = str(request.option("target_token") or "").strip()
    if explicit:
        return explicit
    local = str(chassis.config.get_str("core.ipc.token", "") or "").strip()
    if not target or not local:
        return local
    text = target if "://" in target else "http://" + target
    host = urllib.parse.urlsplit(text).hostname or ""
    if is_loopback_host(host):
        return local
    write_line(
        f"{TAG_NOTE} "
        + tr("core.ipc.token is not sent to {host}; pass --token for a remote daemon", host=host)
    )
    return ""


def host_address(host: str, port: int | None) -> str:
    """Return 'host:port' as a URL authority: an IPv6 literal gets its brackets."""
    text = str(host).strip()
    if ":" in text and not text.startswith("["):
        text = f"[{text}]"
    return text if port is None else f"{text}:{int(port)}"


def status_token(
    request: CliRequest, chassis: Chassis, target: str, host: str, port: int | None
) -> str:
    """Return the token 'kdx status' presents to --target, or --host and --port.

    '--token' always wins. The discovery file's token is read only when the host is a loopback
    address (what the core treats as loopback) and the port is the file's own port: any other
    host or port never gets it, so a typo or a peer cannot collect the admin token of this
    home's daemon. Everything else keeps the rule of ``target_token``.
    """
    address = target or host_address(host, port)
    fallback = target_token(request, chassis, address)
    if str(request.option("target_token") or "").strip() or not address:
        return fallback
    default_port = int(chassis.config.get_int("core.ipc.port", DEFAULT_PORT)) or DEFAULT_PORT
    try:
        parts = urllib.parse.urlsplit(address if "://" in address else "http://" + address)
        wanted = parts.port or default_port
    except ValueError:
        return fallback
    if not is_loopback_host(parts.hostname or ""):
        return fallback
    found = IpcDiscovery.load(Path(chassis.paths.state_dir) / DISCOVERY_NAME)
    if found is None or found.port != wanted or not found.token or not found.is_process_alive():
        return fallback
    # the daemon must really listen on this machine: a LAN-only bind is not what a loopback
    # address reaches, and whoever owns that port there is not our daemon
    if not all(
        not h or is_wildcard_host(h) or is_loopback_host(h) for h in (found.host, found.bound_host)
    ):
        return fallback
    return found.token
