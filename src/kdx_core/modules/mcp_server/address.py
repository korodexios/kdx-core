"""Where an agent posts to over HTTP: the control plane's own scheme and host.

A running daemon says it itself (its discovery record); without one the settings do. A daemon
bound to one address does not answer on loopback, and one with TLS does not answer http.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ...kernel.ipc import DISCOVERY_NAME, IpcDiscovery
from ...kernel.ipc_client import client_port
from ...kernel.ipc_wire import is_wildcard_host

MCP_PATH = "/api/v1/mcp"


def _url(scheme: str, host: str, port: int) -> str:
    shown = f"[{host}]" if ":" in host and not host.startswith("[") else host
    return f"{scheme}://{shown}:{port}{MCP_PATH}"


def endpoint(discovery: IpcDiscovery, port: int = 0) -> str:
    """Return the MCP address of a running daemon; *port* is the one the page was reached by."""
    return _url(discovery.scheme, discovery.host, port or discovery.port)


def configured_endpoint(config: Any, port: int) -> str:
    """Return the MCP address the settings lead to, for when no daemon runs."""
    host = str(config.get_str("core.ipc.host", "")).strip()
    if is_wildcard_host(host) or not host:
        host = "::1" if ":" in host else "127.0.0.1"
    return _url("https" if config.get_bool("core.ipc.tls", False) else "http", host, port)


def reach(context: Any, port: int = 0) -> tuple[str, str]:
    """Return (the MCP address, the certificate a remote agent has to trust or "")."""
    server = getattr(context.chassis, "ipc", None)
    found = getattr(server, "discovery", None)
    if found is None:
        found = IpcDiscovery.load(Path(context.paths.state_dir) / DISCOVERY_NAME)
        found = found if found is not None and found.is_process_alive() else None
    if found is not None:
        return endpoint(found, port), found.cafile
    certificate = context.chassis.tls_files()[0] if context.chassis is not None else None
    url = configured_endpoint(context.config, port or client_port(context.config))
    return url, str(certificate or "")


__all__ = ["MCP_PATH", "configured_endpoint", "endpoint", "reach"]
