"""Local HTTP control plane: health probe, status snapshot, remote shutdown.

The chassis is headless-first, so a running daemon must be observable from the
outside without a heavyweight dependency. A stdlib ThreadingHTTPServer gives the
CLI, curl, Docker HEALTHCHECK, and future web dashboards the same JSON on Linux,
macOS, and Windows. It binds loopback by default and any host on request: a
homelab, a VPN peer, or a LAN dashboard can query a remote chassis directly,
with `core.ipc.auth` deciding whether a token is required to read status.
"""

from __future__ import annotations

import contextlib
import hmac
import json
import os
import ssl
import sys
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..constants import IPC_SCHEMA_VERSION
from ..fsio import atomic_write_text
from ..units import page_size
from ..version import CORE_API_VERSION
from .audit import AuditLog, mask_command
from .caller_check import identify as identify_caller
from .http_files import (
    CONTENT_OCTET_STREAM,
    IpcFile,
    guess_content_type,
    parse_byte_range,
)
from .ipc_client import IpcDiscovery, _decode
from .ipc_handler import _ControlHandler, _ControlServer
from .ipc_hosts import (
    LOOPBACK_HOSTS,
    browser_refusal,
    clean_origins,
    is_loopback_host,
    listed_origin,
)
from .ipc_wire import (
    CONTENT_HTML,
    CONTENT_JSON,
    CONTENT_PLAIN,
    DEFAULT_HOST,
    DEFAULT_PORT,
    DEFAULT_ROUTE_METHODS,
    DISCOVERY_NAME,
    HEALTH_PATH,
    HTTP_METHODS,
    IS_LINUX,
    JOBS_PATH,
    MAX_IPC_PAYLOAD_BYTES,
    MAX_STREAMS,
    RELOAD_PATH,
    ROUTES,
    RPC_PATH,
    SCHEMA_PATH,
    SHUTDOWN_PATH,
    STATIC_METHODS,
    STATUS_PATH,
    TOKEN_HEADER,
    WHOAMI_PATH,
    WILDCARD_HOSTS,
    IpcError,
    IpcRequest,
    IpcResponse,
    IpcRoute,
    IpcStaticMount,
    IpcStream,
    is_wildcard_host,
    new_token,
    normalize_route_path,
    presented_token,
)
from .jobs import JobLimitError
from .users import Caller, UserStore

"""Longest single path segment a static mount will look at."""
"""Largest request body the control plane will buffer, in bytes (10 MiB).

``_read_payload`` reads the ``Content-Length`` body straight into memory, so an
untrusted or malformed request that announces a huge body would exhaust the
daemon memory before the handler ever ran. A body over this limit is rejected
with HTTP 413 before a single byte is buffered, so the control plane answers
instead of dying.
"""
"""Most long-lived streams (server-sent events, WebSockets) served at once.

Each one pins a handler thread for as long as its client stays connected; a bound
keeps a burst of browsers or a misbehaving client from exhausting the daemon."""
"""The status the control plane answers when a request body exceeds the limit."""
"""How long one connection may stall on the socket before the handler drops it.

Every connection owns a thread, so a client that opens a socket and never finishes its
request line (or its announced body) would otherwise pin that thread forever. The bound
covers socket reads and writes only; a slow command behind /api/v1/rpc is not cut off."""
"""Names Windows reserves with or without an extension, so a mount rejects them."""
"""Whether this platform compares path case the way Windows does."""
"""Cached once: ru_maxrss is already in bytes on Linux, in KiB everywhere else."""
"""Routes that change something; every attempt on them is audited, refused or not."""
"""The verbs a declarative route may answer.

One server dispatches this vocabulary and nothing else, and the chassis' own CLI
client only ever speaks it. A route that declares 'FETCH', a blank entry, or a 'GET'
with a CR and LF welded on the end smuggles something the request line cannot carry,
so the chassis refuses the declaration at registration instead of answering an
ambiguous request later."""
"""The verb a route answers when it declares no methods tuple of its own."""
"""Characters a route path may never carry: whitespace, NUL, the other C0 controls,
and DEL. A CR or LF inside a path is a header-splitting hazard on the way out, and a
space makes the request line ambiguous for anything sitting in front of the daemon."""
"""Content types the control plane can answer with.

A dashboard is the reason these exist: a module that renders HTML, serves a
stylesheet, or hands back a PNG wants its own type on the wire, not JSON holding a
string. The chassis still owns the socket; a module only decides what its body
means, and these names are the vocabulary it may choose from.
"""
"""Headers every control-plane response carries unless the handler set its own.

'frame-ancestors' only works as a header - a <meta> CSP ignores it - so the chassis sends
it: no foreign page may frame the console and steer a click onto 'Stop daemon'. A
module that answers with its own Content-Security-Policy keeps it unchanged."""


if sys.platform == "win32":  # pragma: no cover - Windows only

    def _ru_maxrss() -> int | None:
        """Return peak resident memory; Windows answers no ru_maxrss to a caller."""
        return None

else:
    import resource

    def _ru_maxrss() -> int | None:
        """Return peak resident memory in the unit this platform reports it in."""
        try:
            return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        except (OSError, ValueError):
            return None


def process_memory() -> dict[str, Any]:
    """Return this process's resident memory, best effort, cross-platform."""
    result: dict[str, Any] = {"rss_bytes": None, "rss": "-", "source": "unavailable"}
    statm = Path("/proc/self/statm")
    try:
        if statm.is_file():
            resident_pages = int(statm.read_text(encoding="utf-8").split()[1])
            rss = max(0, resident_pages) * page_size()
            result.update(rss_bytes=rss, rss=_human_bytes(rss), source="proc/statm")
            return result
    except (OSError, ValueError, IndexError):
        return result
    usage = _ru_maxrss()
    if usage is not None:
        scale = 1 if IS_LINUX else 1024
        rss = int(usage) * scale
        result.update(rss_bytes=rss, rss=_human_bytes(rss), source="getrusage")
    return result


def sys_is_linux() -> bool:
    """Return True when ru_maxrss is already reported in bytes (Linux).

    Answered from a constant computed once at import: a status snapshot or a
    heartbeat tick must not pay for importing and calling :mod:'platform'.
    """
    return IS_LINUX


def _human_bytes(value: float) -> str:
    from ..units import format_bytes

    return format_bytes(int(value))


@dataclass(slots=True)
class IpcOptions:
    """Where to bind and where to announce the endpoint."""

    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    discovery_path: Path | None = None
    token: str = field(default_factory=new_token)
    token_source: str = "ephemeral"
    auth: bool = True
    allow_anonymous_shutdown: bool = False
    allowed_hosts: tuple[str, ...] = ()  # names a LAN control plane answers; empty: any
    cookie_auth: bool = False
    """Accept the console's HttpOnly session cookie as the token (core.ipc.ui_token_cookie)."""
    cors_origins: tuple[str, ...] = ()  # web apps on other origins (core.ipc.cors_origins)
    session_limits: tuple[int, int, int] = (30 * 86_400, 0, 30)  # idle, ceiling, key days
    token_sleep_days: int = 90  # a user token unused this long is refused (0: never)
    front: tuple[tuple[str, ...], str] = ((), "")  # trusted proxies, public_url: request_secure
    fallback_attempts: int = 5
    tls_cert: Path | None = None
    tls_key: Path | None = None


class IpcServer:
    """Loopback HTTP server exposing health, status, and remote shutdown."""

    browser_features: tuple[tuple[str, tuple[str, ...]], ...] = ()  # see browser_features.py

    def __init__(
        self,
        *,
        status_fn: Callable[[], dict[str, Any]],
        shutdown_fn: Callable[[], None],
        state_fn: Callable[[], str],
        options: IpcOptions | None = None,
        logger: Any = None,
        routes: Sequence[IpcRoute] | None = None,
        static_dirs: Sequence[IpcStaticMount] | None = None,
        rpc_fn: Callable[[str, Mapping[str, Any]], Any] | None = None,
        reload_fn: Callable[[], Mapping[str, Any]] | None = None,
        submit_fn: Callable[[str, Mapping[str, Any]], Mapping[str, Any]] | None = None,
        jobs_fn: Callable[[str], Any] | None = None,
        cancel_fn: Callable[[str], Any] | None = None,
        users: UserStore | None = None,
        audit: AuditLog | None = None,
    ) -> None:
        self._status_fn = status_fn
        self._shutdown_fn = shutdown_fn
        self._state_fn = state_fn
        self._options = options or IpcOptions()
        self.logger = logger
        self._httpd: _ControlServer | None = None
        self._thread: threading.Thread | None = None
        self._discovery: IpcDiscovery | None = None
        self._requests = self._errors = self._streams = 0
        self._counter_lock = threading.Lock()
        self._started_at = 0.0
        self._bound_host = self._options.host
        self._lan_accessible = not is_loopback_host(self._options.host)
        self._routes: dict[str, IpcRoute] = {}
        for route in routes or ():
            self.add_route(route)
        self._static: dict[str, IpcStaticMount] = {}
        for mount in static_dirs or ():
            self.add_static_dir(mount)
        self._rpc_fn, self._reload_fn = rpc_fn, reload_fn
        self._submit_fn, self._jobs_fn, self._cancel_fn = submit_fn, jobs_fn, cancel_fn
        self.users, self.audit, self.front = users, audit, self._options.front
        self.session_limits = self._options.session_limits  # ui_session.session_limits
        self.token_sleep_days = self._options.token_sleep_days  # caller_check.asleep

    def add_route(self, route: IpcRoute) -> IpcServer:
        """Publish *route* on the control plane; a re-registration replaces it."""
        self._routes[route.path] = route
        return self

    def remove_route(self, path: str) -> bool:
        """Withdraw the route registered for *path*; return whether one existed."""
        return self._routes.pop(normalize_route_path(path), None) is not None

    def lookup_route(self, path: str) -> IpcRoute | None:
        """Return the module route registered for *path*, or None."""
        return self._routes.get(normalize_route_path(path))

    def module_routes(self) -> list[IpcRoute]:
        """Return every module-contributed route, ordered by path."""
        return [self._routes[path] for path in sorted(self._routes)]

    def add_static_dir(self, mount: IpcStaticMount) -> IpcServer:
        """Publish *mount* on the control plane; a re-registration replaces it."""
        reserved = {normalize_route_path(path) for path in ROUTES}
        if mount.prefix in reserved:
            raise IpcError(
                f"static prefix {mount.prefix!r} is reserved by the chassis control plane",
                hint="mount your UI below the core paths, for example '/ui'",
            )
        taken = self.lookup_route(mount.prefix)
        if taken is not None:
            raise IpcError(
                f"static prefix {mount.prefix!r} collides with the route {taken.path!r}",
                hint="give the mount and the route different paths",
            )
        self._static[mount.prefix] = mount
        return self

    def register_static_dir(
        self, route_prefix: str, directory: str | Path, **options: Any
    ) -> IpcStaticMount:
        """Serve *directory* under *route_prefix*; return the mount created.

        The chassis owns the socket, so a module gets a dashboard or an asset tree
        onto the same port as its JSON without opening a second server. Prefix
        collisions replace, so a module that re-registers on reload stays honest.
        *options*: ``index``, ``cache_control``, ``auth``, ``module``, ``embeddable``.
        """
        mount = IpcStaticMount.create(route_prefix, directory, **options)
        self.add_static_dir(mount)
        return mount

    def unregister_static_dir(self, route_prefix: str) -> bool:
        """Withdraw the mount registered for *route_prefix*; return whether one existed."""
        clean = normalize_route_path(route_prefix).rstrip("/")
        return self._static.pop(clean, None) is not None

    def static_mounts(self) -> list[IpcStaticMount]:
        """Return every mounted directory, longest prefix first so matching is stable."""
        return sorted(self._static.values(), key=lambda item: (-len(item.prefix), item.prefix))

    def lookup_static(self, path: str) -> tuple[IpcStaticMount, str] | None:
        """Return the mount answering *path* and the file path below it, or None."""
        for mount in self.static_mounts():
            if mount.matches(path):
                return mount, mount.relative(path)
        return None

    def token_matches(self, presented: str | None) -> bool:
        """Return True when *presented* is the shared secret, in constant time.

        An empty secret matches nothing: a control plane started with no token must
        not let every client that also sends none through a guarded route.
        """
        expected = str(self.discovery_token or "")
        if not expected:
            return False
        return hmac.compare_digest(str(presented or ""), expected)

    def identify(
        self, presented: str | None, session: str = "", address: str = ""
    ) -> Caller | None:
        """Return who *presented* (a token) or *session* (a cookie) is: caller_check.py."""
        return identify_caller(self, presented, session, address)

    def required_role(self, route: str) -> str | None:
        """Return the role *route* needs, or None when anyone may call it.

        Reads need a viewer, running a command needs an operator, and reload and
        shutdown need an admin. 'core.ipc.auth: false' opens the status read only;
        'allow_anonymous_shutdown' (with auth off) opens shutdown.
        """
        if route in (HEALTH_PATH, SCHEMA_PATH, WHOAMI_PATH):
            return None
        if route == STATUS_PATH:
            return "viewer" if self._options.auth else None
        if route == JOBS_PATH:
            return "viewer"
        if route == RPC_PATH:
            return "operator"
        if route == RELOAD_PATH:
            return "admin"
        if route == SHUTDOWN_PATH:
            anonymous = not self._options.auth and self._options.allow_anonymous_shutdown
            return None if anonymous else "admin"
        return "viewer"

    def whoami(self, caller: Caller | None) -> dict[str, Any]:
        """Return who the request was made as, and which routes that opens."""
        if caller is None:
            return {"name": None, "role": None, "source": "anonymous", "can": []}
        can = [
            route
            for route in ROUTES
            if self.required_role(route) is None or caller.allows(str(self.required_role(route)))
        ]
        return {**caller.as_dict(), "can": can}

    def audit_event(
        self,
        action: str,
        caller: Caller | None,
        outcome: str,
        *,
        command: str = "",
        detail: Any = None,
        address: str = "",
    ) -> None:
        """Record one control-plane action when an audit log is attached."""
        if self.audit is not None:
            # A route path names the action by its last segment: '/api/v1/rpc' is 'rpc'.
            name = action.rsplit("/", 1)[-1] if action.startswith("/") else action
            self.audit.record(
                name,
                caller=caller,
                outcome=outcome,
                command=command,
                detail=detail,
                address=address,
            )

    @property
    def cookie_auth(self) -> bool:
        """Return True when the console's session cookie counts as the token."""
        return bool(self._options.cookie_auth)

    def set_cookie_auth(self, enabled: bool) -> None:
        """Turn the session cookie on or off as a token, without a restart."""
        self._options.cookie_auth = bool(enabled)

    def set_cors_origins(self, origins: Iterable[str]) -> None:
        """Replace the web origins allowed to call across origins (CORS), without a restart."""
        self._options.cors_origins = clean_origins(origins)

    def cors_origin(self, origin: str | None) -> str:
        """Return *origin* when core.ipc.cors_origins lists it, else ''."""
        return listed_origin(origin, self._options.cors_origins)

    def set_allowed_hosts(self, hosts: Iterable[str]) -> None:
        """Replace the Host names a LAN-bound control plane answers to, without a restart."""
        self._options.allowed_hosts = tuple(
            str(item).strip() for item in hosts if str(item).strip()
        )

    def cross_origin_refusal(self, host: str | None, origin: str | None) -> str | None:
        """Return why a browser-borne request must be refused, or None (see browser_refusal)."""
        loopback = is_loopback_host(self._bound_host or self._options.host)
        options = self._options
        return browser_refusal(
            host,
            origin,
            loopback_bind=loopback,
            allowed=options.allowed_hosts,
            cors=options.cors_origins,
        )

    def open_stream(self) -> bool:
        """Reserve one long-lived stream slot (SSE, WebSocket); False when all are taken."""
        with self._counter_lock:
            if self._streams >= MAX_STREAMS:
                return False
            self._streams += 1
            return True

    def close_stream(self) -> None:
        """Release a slot :meth:`open_stream` reserved."""
        with self._counter_lock:
            self._streams = max(0, self._streams - 1)

    @property
    def open_streams(self) -> int:
        """Return how many streams are open right now."""
        with self._counter_lock:
            return self._streams

    def count_error(self) -> None:
        """Record that a module route handler raised."""
        with self._counter_lock:
            self._errors += 1

    def count_request(self) -> None:
        """Record one HTTP request; handler threads run in parallel, so under a lock."""
        with self._counter_lock:
            self._requests += 1

    def request_reload(self) -> dict[str, Any]:
        """Ask the chassis to re-read its configuration; 501 when unsupported."""
        if self._reload_fn is None:
            return {"reloaded": False, "reason": "this control plane has no reload hook"}
        return {"reloaded": True, **dict(self._reload_fn())}

    def handle_rpc(self, payload: Any) -> tuple[int, dict[str, Any]]:
        """Delegate one command to the running chassis; return (status, body)."""
        if self._rpc_fn is None:
            return 501, {"ok": False, "error": "this control plane accepts no rpc calls"}
        if not isinstance(payload, Mapping):
            return 400, {"ok": False, "error": "rpc expects a JSON object body"}
        command = str(payload.get("command") or "").strip()
        if not command:
            return 400, {"ok": False, "error": "rpc body needs a 'command' field"}
        args: dict[str, Any] = dict(a) if isinstance(a := payload.get("args"), Mapping) else {}
        background = bool(payload.get("background"))
        if background and self._submit_fn is None:
            return 501, {"ok": False, "error": "this control plane runs no background jobs"}
        shown = mask_command(command)  # an answer never repeats a secret typed in the command
        try:
            if background and self._submit_fn is not None:
                job = dict(self._submit_fn(command, args))
                return 202, {"ok": True, "command": shown, "job": job}
            result = self._rpc_fn(command, args)
        except PermissionError as exc:
            return 403, {"ok": False, "command": shown, "error": str(exc)}
        except LookupError as exc:
            return 404, {"ok": False, "command": shown, "error": str(exc)}
        except TypeError as exc:
            return 400, {"ok": False, "command": shown, "error": str(exc)}
        except JobLimitError as exc:
            return 429, {"ok": False, "command": shown, "error": str(exc)}
        except Exception as exc:
            self.count_error()
            return 500, {"ok": False, "command": shown, "error": f"{type(exc).__name__}: {exc}"}
        return 200, {"ok": True, "command": shown, "result": result}

    def handle_cancel(self, job_id: str) -> tuple[int, Any]:
        """Ask one job to stop; 404 when unknown, 403 when it is someone else's."""
        if self._cancel_fn is None:
            return 501, {"error": "this control plane runs no background jobs"}
        try:
            found = self._cancel_fn(job_id)
        except PermissionError as exc:
            return 403, {"error": str(exc)}
        if found is None:
            return 404, {"error": f"no job {job_id!r}"}
        return 200, found

    def handle_jobs(self, job_id: str) -> tuple[int, Any]:
        """Answer one job (with its output so far) or the list of jobs (without)."""
        if self._jobs_fn is None:
            return 501, {"error": "this control plane runs no background jobs"}
        found = self._jobs_fn(job_id.strip())
        if job_id.strip() and found is None:
            return 404, {"error": f"no job {job_id!r}; finished jobs are forgotten in time"}
        return 200, found

    def start(self) -> IpcServer:
        """Bind to the loopback interface, announce the endpoint, serve in background."""
        if self._httpd is not None:
            return self
        host = self._options.host
        httpd: _ControlServer | None = None
        last_error: OSError | None = None
        for attempt in range(max(1, self._options.fallback_attempts)):
            port = self._options.port if self._options.port else 0
            candidate = port + attempt if port else 0
            try:
                httpd = _ControlServer((host, candidate), _ControlHandler)
                break
            except OSError as exc:
                last_error = exc
                if not port:
                    break
        if httpd is None:
            raise IpcError(
                f"cannot bind the control plane to {host}: {last_error}",
                hint="Free core.ipc.port or set it to 0 to take an ephemeral port.",
            ) from last_error
        httpd.daemon_threads = True
        scheme = "http"
        if self._options.tls_cert is not None:
            try:
                httpd.socket = self._tls_context().wrap_socket(
                    httpd.socket, server_side=True, do_handshake_on_connect=False
                )
            except (OSError, ssl.SSLError) as exc:
                httpd.server_close()
                raise IpcError(
                    f"cannot serve TLS with {self._options.tls_cert}: {exc}",
                    hint="run 'kdx tls init', or point core.ipc.tls_cert and "
                    "core.ipc.tls_key at a readable PEM certificate and key",
                ) from exc
            scheme = "https"
        self._httpd = httpd
        self._started_at = time.time()
        bound_host = str(httpd.server_address[0])
        bound_port = int(httpd.server_address[1])
        # A wildcard bind is announced as loopback (what a local client dials); bound_host keeps it.
        announce_host = DEFAULT_HOST if is_wildcard_host(bound_host) else bound_host
        self._lan_accessible = not is_loopback_host(bound_host)
        self._discovery = IpcDiscovery(
            pid=os.getpid(),
            host=announce_host,
            port=bound_port,
            token=self._options.token,
            started_at=self._started_at,
            path=self._options.discovery_path,
            scheme=scheme,
            cafile=str(self._options.tls_cert) if scheme == "https" else "",
            bound_host=bound_host,
        )
        self._bound_host = bound_host
        httpd.kdx_ipc = self
        self._thread = threading.Thread(target=httpd.serve_forever, name="kdx-ipc", daemon=True)
        self._thread.start()
        self._write_discovery()
        if self.logger is not None:
            self.logger.info(
                "ipc control plane ready",
                host=bound_host,
                port=bound_port,
                pid=os.getpid(),
                auth=self._options.auth,
                token_source=self._options.token_source,
                lan_accessible=self._lan_accessible,
                discovery=str(self._options.discovery_path)
                if self._options.discovery_path
                else None,
            )
        return self

    def _tls_context(self) -> ssl.SSLContext:
        """Return the server context: TLS 1.2 or newer, the configured certificate.

        The handshake is deferred to the connection's own handler thread (it happens on
        the first read), so a client that connects and stalls holds only its own thread
        and is dropped by the socket timeout, never the accept loop.
        """
        context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        key = self._options.tls_key or self._options.tls_cert
        context.load_cert_chain(str(self._options.tls_cert), str(key))
        return context

    @property
    def tls(self) -> bool:
        """Return True when the control plane speaks https."""
        return self._discovery is not None and self._discovery.scheme == "https"

    def stop(self, timeout: float = 5.0) -> None:
        """Stop accepting requests, close the socket, remove the discovery file."""
        httpd, self._httpd = self._httpd, None
        if httpd is not None:
            with contextlib.suppress(Exception):
                httpd.shutdown()
                httpd.wait_idle(lambda: self.open_streams, timeout)
            with contextlib.suppress(Exception):
                httpd.server_close()
        thread, self._thread = self._thread, None
        if thread is not None and thread.is_alive():
            thread.join(timeout=max(0.0, float(timeout)))
        self._remove_discovery()

    @property
    def discovery(self) -> IpcDiscovery | None:
        """Return the endpoint announcement (None once stopped)."""
        return self._discovery

    @property
    def discovery_token(self) -> str:
        """Return the shared secret clients must present."""
        return self._discovery.token if self._discovery is not None else self._options.token

    def requires_token(self, route: str) -> bool:
        """Return True when *route* must present a token (see required_role).

        Policy: /health, /api/v1/schema, and /api/v1/whoami are always open. Status
        reads follow core.ipc.auth. RPC, reload, and jobs always need a token: they act
        or reveal command output, and 'auth: false' promises anonymous status reads
        only. Shutdown stays authenticated unless the operator explicitly allows
        anonymous shutdown - a LAN-visible port must not be a stop button.
        """
        return self.required_role(route) is not None

    @property
    def bound_host(self) -> str:
        """Return the interface the server actually bound."""
        return self._bound_host

    @property
    def lan_accessible(self) -> bool:
        """Return True when something off this machine can reach the endpoint."""
        return self._lan_accessible

    @property
    def auth_enabled(self) -> bool:
        """Return True when reads require the shared token."""
        return bool(self._options.auth)

    @property
    def token_source(self) -> str:
        """Return where the shared secret came from: 'static' or 'ephemeral'."""
        return str(self._options.token_source)

    @property
    def running(self) -> bool:
        """Return True while the server is serving requests."""
        return self._httpd is not None

    def health(self) -> dict[str, Any]:
        """Return the unauthenticated liveness payload."""
        return {
            "status": "ok",
            "state": self._state_fn(),
            "uptime": round(time.time() - self._started_at, 3) if self._started_at else 0.0,
        }

    def status_snapshot(self) -> dict[str, Any]:
        """Return the full chassis report plus the IPC announcement."""
        snapshot = dict(self._status_fn())
        snapshot["ipc"] = self.as_dict()
        return snapshot

    def api_contract(self) -> dict[str, Any]:
        """Return the machine-readable contract this control plane answers.

        Route paths, auth flags, and the health and status field lists are read
        from the live handlers, so the contract cannot drift from the server.
        """
        return {
            "schema": IPC_SCHEMA_VERSION,
            "core_api": CORE_API_VERSION,
            "token_header": TOKEN_HEADER,
            "auth_schemes": [TOKEN_HEADER, "Authorization: Bearer"],
            "auth": bool(self._options.auth),
            "allow_anonymous_shutdown": bool(self._options.allow_anonymous_shutdown),
            # The contract is anonymous: a mount's directory on disk is nobody's business.
            "static_mounts": [
                {key: value for key, value in mount.as_dict().items() if key != "directory"}
                for mount in self.static_mounts()
            ],
            "routes": [
                {
                    "method": "GET",
                    "path": HEALTH_PATH,
                    "auth": False,
                    "content_type": CONTENT_JSON,
                    "summary": "liveness probe; never needs a token",
                    "fields": sorted(self.health()),
                },
                {
                    "method": "GET",
                    "path": SCHEMA_PATH,
                    "auth": False,
                    "content_type": CONTENT_JSON,
                    "summary": "this contract; static metadata",
                    "fields": [
                        "allow_anonymous_shutdown",
                        "auth",
                        "auth_schemes",
                        "core_api",
                        "module_routes",
                        "routes",
                        "schema",
                        "static_mounts",
                        "token_header",
                    ],
                },
                {
                    "method": "GET",
                    "path": STATUS_PATH,
                    "auth": bool(self._options.auth),
                    "content_type": CONTENT_JSON,
                    "summary": "full chassis report over the control plane",
                    "fields": sorted(self.status_snapshot()),
                },
                {
                    "method": "POST",
                    "path": SHUTDOWN_PATH,
                    "auth": self.requires_token(SHUTDOWN_PATH),
                    "content_type": CONTENT_JSON,
                    "summary": "operator stop; the process exits 0",
                    "fields": ["accepted", "state"],
                },
                {
                    "method": "POST",
                    "path": RELOAD_PATH,
                    "auth": self.requires_token(RELOAD_PATH),
                    "content_type": CONTENT_JSON,
                    "summary": "re-read configuration; the daemon keeps running",
                    "fields": ["at", "changed", "keys", "reloaded", "reloads"],
                },
                {
                    "method": "POST",
                    "path": RPC_PATH,
                    "auth": self.requires_token(RPC_PATH),
                    "content_type": CONTENT_JSON,
                    "summary": "delegate one command; 'background': true starts a job",
                    "fields": ["command", "job", "ok", "result"],
                },
                {
                    "method": "GET",
                    "path": JOBS_PATH,
                    "auth": self.requires_token(JOBS_PATH),
                    "content_type": CONTENT_JSON,
                    "summary": "background jobs, each with command, exit_code, id, output, state; "
                    "'?id=job-N' adds that job's output so far; POST {\"cancel\": id} asks one "
                    "to stop",
                    "fields": ["jobs", "running"],
                },
                {
                    "method": "GET",
                    "path": WHOAMI_PATH,
                    "auth": self.requires_token(WHOAMI_PATH),
                    "content_type": CONTENT_JSON,
                    "summary": "who the presented token belongs to, and which routes it opens",
                    "fields": ["can", "name", "role", "source"],
                },
            ],
            "module_routes": [route.as_dict() for route in self.module_routes()],
        }

    def request_shutdown(self) -> None:
        """Ask the chassis to shut down (the caller owns the lifecycle)."""
        self._shutdown_fn()

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-friendly view for status output."""
        if self._discovery is None:
            return {"running": False, "requests": self._requests}
        payload = self._discovery.as_dict()
        payload["running"] = self.running
        payload["requests"] = self._requests
        payload["path"] = str(self._discovery.path) if self._discovery.path else None
        payload["bound_host"] = self._bound_host
        payload["lan_accessible"] = self._lan_accessible
        payload["tls"] = self.tls
        payload["auth"] = bool(self._options.auth)
        payload["allow_anonymous_shutdown"] = bool(self._options.allow_anonymous_shutdown)
        payload["browser_features"] = dict(self.browser_features)
        payload["token_source"] = str(self._options.token_source)
        payload["errors"] = self._errors
        payload["routes"] = [route.as_dict() for route in self.module_routes()]
        payload["static"] = [mount.prefix for mount in self.static_mounts()]
        payload["static_mounts"] = [mount.as_dict() for mount in self.static_mounts()]
        payload.pop("token", None)
        return payload

    def _write_discovery(self) -> None:
        """Publish the discovery file so a reader never finds it half written.

        The payload lands in a sibling and is renamed into place in one step: truncating it
        in place showed 'kdx status' an empty file, which it reads as no daemon. When the file
        cannot be written the server is stopped, so no port listens that nobody can find.
        """
        target = self._options.discovery_path
        if target is None or self._discovery is None:
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self._discovery.as_dict(), sort_keys=True) + "\n"
        # Owner-only before the rename, so the token is never readable at the final path
        # by anyone else - on Windows, too, where a 0600 mode means nothing.
        try:
            atomic_write_text(target, payload, private=True, fsync=False)
        except OSError:
            self.stop()
            raise

    def _remove_discovery(self) -> None:
        target = self._options.discovery_path
        if target is not None:
            with contextlib.suppress(OSError):
                target.unlink()


__all__ = [
    "CONTENT_HTML",
    "CONTENT_JSON",
    "CONTENT_OCTET_STREAM",
    "CONTENT_PLAIN",
    "DEFAULT_HOST",
    "DEFAULT_PORT",
    "DEFAULT_ROUTE_METHODS",
    "DISCOVERY_NAME",
    "HEALTH_PATH",
    "HTTP_METHODS",
    "IS_LINUX",
    "JOBS_PATH",
    "LOOPBACK_HOSTS",
    "MAX_IPC_PAYLOAD_BYTES",
    "MAX_STREAMS",
    "RELOAD_PATH",
    "ROUTES",
    "RPC_PATH",
    "SCHEMA_PATH",
    "SHUTDOWN_PATH",
    "STATIC_METHODS",
    "STATUS_PATH",
    "TOKEN_HEADER",
    "WHOAMI_PATH",
    "WILDCARD_HOSTS",
    "IpcDiscovery",
    "IpcError",
    "IpcFile",
    "IpcOptions",
    "IpcRequest",
    "IpcResponse",
    "IpcRoute",
    "IpcServer",
    "IpcStaticMount",
    "IpcStream",
    "_decode",
    "guess_content_type",
    "is_loopback_host",
    "is_wildcard_host",
    "new_token",
    "normalize_route_path",
    "parse_byte_range",
    "presented_token",
    "process_memory",
    "sys_is_linux",
]
