"""The ports the control plane listens on: one for everything, or one for each audience.

Without ``core.ui.port`` one port serves the console and the application. With it, the console
and what only it needs answer on that port alone, and the main port says 404 to them, so a
firewall can let the console through to the admin's machine only. The console's port serves the
application too: the console frames its pages and the browser keeps them on one origin.

The console's port is taken exactly as configured, never the next free one: a console that
moved by itself would end up behind the wrong firewall rule.
"""

from __future__ import annotations

import ssl
from typing import TYPE_CHECKING

from .console_access import APPLICATION_DOOR, CONSOLE_DOOR, EVERY_DOOR
from .ipc_handler import _ControlHandler, _ControlServer
from .ipc_wire import IpcError

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .ipc import IpcOptions


def _bind(host: str, ports: list[int], door: str, key: str) -> _ControlServer:
    """Listen on the first free port of *ports*; IpcError naming *key* when none is."""
    last_error: OSError | OverflowError | None = None
    for port in ports:
        try:
            server = _ControlServer((host, port), _ControlHandler)
        except (OSError, OverflowError) as exc:
            last_error = exc
            continue
        server.daemon_threads = True
        server.kdx_door = door
        return server
    raise IpcError(
        f"cannot bind the control plane to {host}: {last_error}",
        hint=f"Free {key} or set it to 0 to take an ephemeral port."
        if door != CONSOLE_DOOR
        else f"Free {key}, or set it to 0 to serve the console on the main port.",
    ) from last_error


def _encrypt(server: _ControlServer, options: IpcOptions) -> None:
    """Serve TLS 1.2 or newer on *server* with the configured certificate.

    The handshake is deferred to the connection's own handler thread (it happens on
    the first read), so a client that connects and stalls holds only its own thread
    and is dropped by the socket timeout, never the accept loop.
    """
    try:
        context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        key = options.tls_key or options.tls_cert
        context.load_cert_chain(str(options.tls_cert), str(key))
        server.socket = context.wrap_socket(
            server.socket, server_side=True, do_handshake_on_connect=False
        )
    except (OSError, ssl.SSLError) as exc:
        raise IpcError(
            f"cannot serve TLS with {options.tls_cert}: {exc}",
            hint="run 'kdx tls init', or point core.ipc.tls_cert and "
            "core.ipc.tls_key at a readable PEM certificate and key",
        ) from exc


def open_doors(options: IpcOptions) -> list[_ControlServer]:
    """Bind every port and return the servers, the one that serves the console first."""
    attempts = max(1, options.fallback_attempts)
    ports = [options.port + step for step in range(attempts)] if options.port else [0]
    servers: list[_ControlServer] = []
    try:
        if options.ui_port:
            if options.ui_port == options.port:
                raise IpcError(
                    f"core.ui.port and core.ipc.port are both {options.port}",
                    hint="give the console a port of its own, or set core.ui.port to 0",
                )
            console = options.ui_host or options.host
            servers.append(_bind(console, [options.ui_port], CONSOLE_DOOR, "core.ui.port"))
            ports = [port for port in ports if port != options.ui_port]
        door = APPLICATION_DOOR if servers else EVERY_DOOR
        servers.append(_bind(options.host, ports, door, "core.ipc.port"))
        if options.tls_cert is not None:
            for server in servers:
                _encrypt(server, options)
    except BaseException:
        for server in servers:
            server.server_close()
        raise
    return servers
