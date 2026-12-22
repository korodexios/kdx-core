"""The client side of the control plane: the discovery file and calls to a daemon."""

from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import jsonio
from .instance_lock import pid_alive
from .ipc_paths import RPC_PATH, STATUS_PATH
from .ipc_wire import DEFAULT_HOST, DEFAULT_PORT, TOKEN_HEADER, IpcError
from .outbound import open_url
from .users import (
    agent_headers,
)


def client_port(config: Any) -> int:
    """Return the port the terminal and other clients dial when none is named.

    The console's own port when there is one (core.ui.port), because only it answers the
    status, the metrics and the console's commands; else core.ipc.port.
    """
    own = int(config.get_int("core.ui.port", 0))
    return own or int(config.get_int("core.ipc.port", DEFAULT_PORT)) or DEFAULT_PORT


def _split_target(target: str) -> urllib.parse.SplitResult:
    """Read what a person typed as an address; http is the default scheme."""
    text = str(target).strip()
    if not text:
        raise IpcError("no endpoint given", hint="pass --target http://host:port")
    if any(char.isspace() or not char.isprintable() for char in text):
        raise IpcError(f"{target!r} is not an address", hint="pass --target http://host:port")
    return urllib.parse.urlsplit(text if "://" in text else "http://" + text)


@dataclass(slots=True)
class IpcDiscovery:
    """What a client needs to reach a running chassis, as stored on disk."""

    pid: int
    host: str
    port: int
    token: str
    started_at: float
    path: Path | None = None
    scheme: str = "http"
    cafile: str = ""
    """Certificate a client trusts for an https endpoint; empty means the system store."""
    agent: bool = False  # set by an MCP server, so the daemon audits it as the agent
    bound_host: str = ""
    """The address the daemon listens on (0.0.0.0 for every interface); '' when not recorded."""
    application_port: int = 0
    """The port of the application when the console has its own (*port* is the console's then)."""

    def as_dict(self) -> dict[str, Any]:
        """Return the JSON shape written to the discovery file."""
        payload: dict[str, Any] = {
            "pid": self.pid,
            "port": self.port,
            "host": self.host,
            "token": self.token,
            "started_at": self.started_at,
        }
        if self.scheme != "http":
            payload["scheme"] = self.scheme
        if self.cafile:
            payload["cafile"] = self.cafile
        if self.bound_host:
            payload["bound_host"] = self.bound_host
        if self.application_port:
            payload["application_port"] = self.application_port
        return payload

    def ssl_context(self) -> ssl.SSLContext | None:
        """Return the verifying TLS context for an https endpoint, None for plain http.

        Verification is never switched off: a self-signed daemon certificate is trusted
        by naming it as *cafile*, which is what the local discovery file does on its own.
        """
        if self.scheme != "https":
            return None
        return ssl.create_default_context(cafile=self.cafile or None)

    def base_url(self) -> str:
        """Return the base URL for this endpoint."""
        return f"{self.scheme}://{self.host}:{self.port}"

    @classmethod
    def remote(
        cls,
        target: str,
        *,
        default_port: int = DEFAULT_PORT,
        token: str = "",
        cafile: str = "",
    ) -> IpcDiscovery:
        """Build a client-side endpoint from 'http://host:port', 'host:port', or 'host'.

        Used by 'kdx status --target' so a LAN or VPN peer needs no local
        discovery file: the caller supplies the host and, when auth is on, the token.
        """
        parts = _split_target(target)
        try:
            port = int(parts.port) if parts.port else int(default_port)
        except ValueError as exc:
            raise IpcError(
                f"cannot read a port from {target!r}",
                hint="pass --target http://host:port",
            ) from exc
        if not parts.hostname:
            raise IpcError(
                f"cannot read a host from {target!r}", hint="pass --target http://host:port"
            )
        return cls(
            pid=0,
            host=str(parts.hostname),
            port=port,
            token=str(token),
            started_at=0.0,
            path=None,
            scheme=parts.scheme or "http",
            cafile=str(cafile or ""),
        )

    def is_process_alive(self) -> bool:
        """Return True when the recorded pid still exists.

        Delegates to the shared :func:`pid_alive` so the discovery file and the
        instance lock answer the same question on every platform - on Windows a
        bogus pid must read as dead, or a stale discovery file looks like a live
        daemon and 'kdx status' hangs trying to reach it.
        """
        return pid_alive(self.pid)

    def request(
        self,
        route: str = STATUS_PATH,
        *,
        method: str = "GET",
        timeout: float = 2.0,
        payload: Any = None,
    ) -> tuple[int, Any]:
        """Call one route with the shared token; return (status, decoded body).

        A *payload* is sent as a JSON body, which is how a one-shot client
        delegates work to a daemon that is already running.
        """
        headers: dict[str, str] = {"Accept": "application/json", **agent_headers(self.agent)}
        if self.token:
            headers[TOKEN_HEADER] = self.token
        body: bytes | None = None
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            self.base_url() + route,
            method=method,
            headers=headers,
            data=body,
        )
        try:
            with open_url(request, timeout=timeout, context=self.ssl_context()) as response:
                return int(response.status), _decode(response.read())
        except urllib.error.HTTPError as exc:
            return int(exc.code), _decode(exc.read())

    def events(self, route: str, *, timeout: float = 60.0) -> Iterator[dict[str, Any]]:
        """Yield each server-sent event of *route* as a decoded JSON object, until it ends.

        The server sends a keepalive comment every 15 s, so *timeout* only fires when the
        daemon is gone. A frame that is not JSON is skipped.
        """
        headers = {"Accept": "text/event-stream"}
        if self.token:
            headers[TOKEN_HEADER] = self.token
        request = urllib.request.Request(self.base_url() + route, headers=headers)
        with open_url(request, timeout=timeout, context=self.ssl_context()) as feed:
            data: list[str] = []
            for raw in feed:
                line = raw.decode("utf-8", "replace").rstrip("\r\n")
                if line.startswith("data: "):
                    data.append(line[6:])
                    continue
                if line or not data:
                    continue
                try:
                    decoded = jsonio.loads("\n".join(data))
                except ValueError:
                    decoded = None
                data = []
                if isinstance(decoded, dict):
                    yield decoded

    def call(
        self,
        command: str,
        args: Mapping[str, Any] | None = None,
        *,
        timeout: float = 2.0,
        route: str = RPC_PATH,
    ) -> tuple[int, Any]:
        """Delegate one command to the running daemon; return (status, body)."""
        return self.request(
            route,
            method="POST",
            timeout=timeout,
            payload={"command": command, "args": dict(args or {})},
        )

    @classmethod
    def load(cls, path: Path) -> IpcDiscovery | None:
        """Read a discovery file; return None when it is missing or unreadable."""
        try:
            raw = jsonio.load_path(path)
        except (OSError, ValueError):
            return None
        if not isinstance(raw, dict):
            return None
        try:
            return cls(
                pid=int(raw.get("pid", 0)),
                host=str(raw.get("host", DEFAULT_HOST)),
                port=int(raw.get("port", 0)),
                token=str(raw.get("token", "")),
                started_at=float(raw.get("started_at", 0.0)),
                path=Path(path),
                scheme=str(raw.get("scheme", "http")),
                cafile=str(raw.get("cafile", "")),
                bound_host=str(raw.get("bound_host", "")),
                application_port=int(raw.get("application_port", 0)),
            )
        except (TypeError, ValueError, OverflowError):
            return None


def _decode(raw: bytes) -> Any:
    if not raw:
        return None
    try:
        return jsonio.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return raw.decode("utf-8", "replace")
