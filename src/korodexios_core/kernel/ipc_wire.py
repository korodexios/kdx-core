"""What the control plane and its clients share: paths, limits and the route types."""

from __future__ import annotations

import os
import re
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Final

from .http_files import (
    CONTENT_OCTET_STREAM,
    guess_content_type,
    parse_byte_range,
    range_headers,
    read_window,
)
from .ipc_paths import ROUTES
from .users import ROLES, Caller
from .websocket import protocol_token

DISCOVERY_NAME = "chassis.ipc"
TOKEN_HEADER = "X-Kdx-Token"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 18123
DEFAULT_TOKEN_BYTES = 16
WILDCARD_HOSTS = ("0.0.0.0", "::")
MAX_SEGMENT_LENGTH: Final[int] = 255

MAX_IPC_PAYLOAD_BYTES: Final[int] = 10 * 1024 * 1024

MAX_STREAMS: Final[int] = 64

PAYLOAD_TOO_LARGE: Final[int] = 413

REQUEST_TIMEOUT_SECONDS: Final[float] = 30.0

WINDOWS_DEVICE_NAMES: Final[frozenset[str]] = frozenset(
    {"con", "prn", "aux", "nul"}
    | {f"com{index}" for index in range(1, 10)}
    | {f"lpt{index}" for index in range(1, 10)}
)

CASE_INSENSITIVE_PATHS: Final[bool] = os.name == "nt"

IS_LINUX: Final[bool] = sys.platform.startswith("linux")

RPC_METHODS = ("POST",)
RELOAD_METHODS = ("POST",)

HTTP_METHODS: Final[frozenset[str]] = frozenset(
    {"GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"}
)

DEFAULT_ROUTE_METHODS: Final[tuple[str, ...]] = ("GET",)

ROUTE_PATH_UNSAFE: Final[re.Pattern[str]] = re.compile(r"[\s\x00-\x20\x7f]")

CONTENT_JSON = "application/json"
CONTENT_PLAIN = "text/plain; charset=utf-8"
CONTENT_HTML = "text/html; charset=utf-8"
STATIC_METHODS = ("GET", "HEAD")


def normalize_route_path(path: str) -> str:
    """Return *path* without a query string and with one trailing slash at most."""
    clean = str(path).split("?", 1)[0].strip()
    if not clean.startswith("/"):
        clean = "/" + clean
    return clean.rstrip("/") or "/"


@dataclass(frozen=True, slots=True)
class IpcRequest:
    """What a module route handler receives from the control plane."""

    method: str
    path: str
    query: Mapping[str, list[str]]
    payload: Any = None
    headers: Mapping[str, str] | None = None
    caller: Caller | None = None
    """The authenticated identity, as 'identify' returned it; None on an 'auth=False' route."""
    peer: str = ""
    """The socket address the request came from (not what a header claims)."""

    def argument(self, name: str, default: Any = None) -> Any:
        """Return one query argument, then a body field, then *default*."""
        values = self.query.get(name)
        if values:
            return values[0]
        if isinstance(self.payload, Mapping):
            return self.payload.get(name, default)
        return default


@dataclass(frozen=True, slots=True)
class IpcRoute:
    """One HTTP route a module contributes to the chassis control plane.

    The chassis owns the listener; a module declares a path, a handler, and
    whether the shared token is required. Handlers return either a JSON-friendly
    payload (served with 200) or a (status, payload) pair.

    The declaration is checked here, at registration time: a path carrying
    whitespace, a CR, an LF, or any other control character is refused, as is a verb
    outside the standard set, so a malformed route never reaches the socket to make
    the daemon answer a request line it cannot phrase back cleanly.
    """

    path: str
    handler: Callable[[IpcRequest], Any]
    methods: tuple[str, ...] = ("GET",)
    auth: bool = True
    module: str = ""
    summary: str = ""
    content_type: str = CONTENT_JSON
    role: str = ""
    """The least role allowed to call the route; empty: viewer for reads, operator for writes."""
    console: bool = False
    """Only the console needs it: core.ui.console_role and core.ui.port guard it too."""

    def __post_init__(self) -> None:
        if self.role and self.role not in ROLES:
            raise IpcError(
                f"route {self.path!r} names role {self.role!r}, which is not one of "
                f"{', '.join(ROLES)}",
                hint="Leave role empty or name an existing role.",
            )
        raw = str(self.path)
        illegal = ROUTE_PATH_UNSAFE.search(raw)
        if illegal is not None:
            raise IpcError(
                f"route path {raw!r} carries an illegal character {illegal.group(0)!r}",
                hint="A route path is a URL path: no whitespace, CR, LF, NUL, or DEL.",
            )
        clean = normalize_route_path(raw)
        if clean in ROUTES:
            raise IpcError(
                f"route {self.path!r} is reserved by the chassis control plane",
                hint="Pick a path under your module name, for example '/api/v1/metrics'.",
            )
        object.__setattr__(self, "path", clean)
        verbs: list[str] = []
        for method in self.methods:
            token = str(method).strip().upper()
            if not token:
                raise IpcError(
                    f"route {clean} declares an empty HTTP method",
                    hint="Declare methods like ('GET', 'POST'), or () for GET alone.",
                )
            if token not in HTTP_METHODS:
                raise IpcError(
                    f"route {clean} declares HTTP method {token!r}, which one server cannot answer",
                    hint="Recognized methods: GET, POST, PUT, DELETE, PATCH, HEAD, OPTIONS.",
                )
            if token not in verbs:
                verbs.append(token)
        object.__setattr__(self, "methods", tuple(verbs) or DEFAULT_ROUTE_METHODS)

    def allows(self, method: str) -> bool:
        """Return True when this route answers *method*."""
        return str(method).upper() in self.methods

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-friendly view of the route."""
        return {
            "path": self.path,
            "methods": list(self.methods),
            "auth": bool(self.auth),
            "module": self.module,
            "summary": self.summary,
            "content_type": self.content_type,
            "role": self.role,
            "console": bool(self.console),
        }

    def declared_content_type(self) -> str:
        """Return the media type the route author chose, defaulting to JSON."""
        return str(self.content_type or CONTENT_JSON).strip() or CONTENT_JSON

    def binary_content_type(self) -> str:
        """Return the media type used when a handler answers with raw bytes.

        A route that declared a content type keeps it. One that did not gets its
        own extension read - '/assets/logo.png' answers as an image - and a route
        with neither falls back to octet-stream.
        """
        declared = self.declared_content_type()
        if declared != CONTENT_JSON:
            return declared
        if Path(self.path).suffix:
            return guess_content_type(self.path)
        return CONTENT_OCTET_STREAM


@dataclass(frozen=True, slots=True)
class IpcResponse:
    """A control-plane body that carries its own meaning: HTML, CSS, JS, bytes.

    A module route returns this instead of a JSON-friendly payload when the bytes
    are the answer. Nothing here is dashboard-specific: the chassis writes what it
    is handed, and the media type is the module's to choose.
    """

    body: bytes = b""
    content_type: str = CONTENT_JSON
    status: int = 200
    headers: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        # Declared as bytes; a caller may hand str, bytearray, or memoryview and
        # gets bytes back, so the checks read the value through an Any view.
        raw: Any = self.body
        if isinstance(raw, str):
            object.__setattr__(self, "body", raw.encode("utf-8"))
        elif isinstance(raw, bytearray | memoryview):
            object.__setattr__(self, "body", bytes(raw))
        elif not isinstance(raw, bytes):
            raise IpcError(
                f"IpcResponse body must be bytes or str, got {type(raw).__name__}",
                hint="return IpcResponse.text() for text and IpcResponse(body=bytes) for data",
            )
        status = int(self.status)
        if not 100 <= status <= 599:
            raise IpcError(f"IpcResponse status {status} is outside 100..599")
        object.__setattr__(self, "status", status)
        if not str(self.content_type or "").strip():
            object.__setattr__(self, "content_type", CONTENT_JSON)

    @property
    def length(self) -> int:
        """Return the number of bytes on the wire."""
        return len(self.body)

    @property
    def is_text(self) -> bool:
        """Return True when the media type is a text-shaped one."""
        kind = str(self.content_type).split(";", 1)[0].strip().lower()
        return kind.startswith("text/") or kind in {"application/json", "application/javascript"}

    def header(self, name: str) -> str:
        """Return the response header *name*, or an empty string."""
        for key, value in self.headers:
            if str(key).lower() == str(name).lower():
                return str(value)
        return ""

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-friendly view of this response."""
        return {
            "status": self.status,
            "content_type": self.content_type,
            "length": self.length,
            "headers": {str(key): str(value) for key, value in self.headers},
        }

    @classmethod
    def text(
        cls,
        text: str,
        *,
        content_type: str = CONTENT_PLAIN,
        status: int = 200,
        headers: tuple[tuple[str, str], ...] = (),
    ) -> IpcResponse:
        """Return a UTF-8 text response."""
        return cls(text.encode("utf-8"), content_type, status, headers)

    @classmethod
    def html(
        cls,
        markup: str,
        *,
        status: int = 200,
        headers: tuple[tuple[str, str], ...] = (),
    ) -> IpcResponse:
        """Return an HTML response - a dashboard's front door."""
        return cls(markup.encode("utf-8"), CONTENT_HTML, status, headers)

    @classmethod
    def file(
        cls,
        path: str | Path,
        *,
        content_type: str | None = None,
        status: int = 200,
        cache_control: str = "no-cache",
        range_header: str | None = None,
    ) -> IpcResponse:
        """Return the contents of *path* on disk, labelled with its own type.

        Pass the request's ``Range`` header as *range_header* to serve a seekable file:
        a satisfiable range answers 206 with only those bytes read from disk, one past
        the end answers 416, and every answer carries ``Accept-Ranges: bytes``.
        """
        target = Path(path)
        headers: list[tuple[str, str]] = [("Accept-Ranges", "bytes")]
        if cache_control:
            headers.append(("Cache-Control", cache_control))
        try:
            size = target.stat().st_size
            window = parse_byte_range(range_header, size)
            raw = b"" if isinstance(window, str) else read_window(target, window)
        except OSError as exc:
            raise IpcError(
                f"cannot read {target}: {exc}", hint="serve a file that exists on this host"
            ) from exc
        if window is not None:
            status = 416 if isinstance(window, str) else 206
        headers.extend(range_headers(window, size))
        return cls(raw, content_type or guess_content_type(target.name), status, tuple(headers))


@dataclass(frozen=True, slots=True)
class IpcStream:
    """A response written chunk by chunk until its iterator ends: server-sent events.

    A route returns this when the answer is a feed rather than a document. The chassis
    sends the headers at once, writes each chunk as the iterator yields it, and closes
    the connection when the iterator is exhausted or the client goes away - at which
    point the iterator is closed, so a 'finally' in a generator releases what it holds.
    """

    chunks: Iterable[bytes]
    content_type: str = "text/event-stream; charset=utf-8"
    headers: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class IpcStaticMount:
    """One directory a module serves under a route prefix.

    'register_static_dir("/ui", ui_dir)' is the whole contract: the prefix is the
    URL space, the directory is the file space, and an index name is what '/'
    means. Nothing below the prefix may climb out of the directory, so a crafted
    '..' reads nothing the module did not publish.
    """

    route_prefix: str
    directory: Path
    index_names: tuple[str, ...] = ("index.html",)
    cache_control: str = "no-cache"
    auth: bool = False
    module: str = ""
    embeddable: bool = False  # the same origin (the shell's embed panel) may frame it
    console: bool = False  # the console's own files: served only by its port (core.ui.port)
    untrusted: bool = False  # user content: sandboxed, html/svg/xml downloaded, never run

    def __post_init__(self) -> None:
        prefix = normalize_route_path(self.route_prefix).rstrip("/")
        if not prefix or prefix == "/":
            raise IpcError(
                "a static mount needs a route prefix below '/', for example '/ui'",
                hint="a mount at '/' would swallow every control-plane route",
            )
        if prefix in ROUTES:
            raise IpcError(
                f"route prefix {self.route_prefix!r} is reserved by the chassis control plane",
                hint="pick a prefix under your module name, for example '/metrics'",
            )
        root = Path(self.directory).expanduser()
        if not root.is_dir():
            raise IpcError(
                f"static directory {root} does not exist",
                hint="create the directory before registering the mount",
            )
        object.__setattr__(self, "route_prefix", prefix)
        object.__setattr__(self, "directory", root)
        if not tuple(self.index_names):
            object.__setattr__(self, "index_names", ("index.html",))

    @classmethod
    def create(cls, route_prefix: str, directory: str | Path, **options: Any) -> IpcStaticMount:
        """Build a mount from keyword options; ``index`` may be one name or several."""
        index = options.pop("index", "index.html")
        names = (str(index),) if isinstance(index, str) else tuple(str(item) for item in index)
        return cls(route_prefix, Path(directory), index_names=names or ("index.html",), **options)

    @property
    def prefix(self) -> str:
        """Return the normalized URL prefix, without a trailing slash."""
        return str(self.route_prefix)

    def allows(self, method: str) -> bool:
        """Return True when this mount answers *method*."""
        return str(method).upper() in STATIC_METHODS

    def matches(self, path: str) -> bool:
        """Return True when *path* is the prefix or lives below it."""
        clean = normalize_route_path(path)
        return clean == self.prefix or clean.startswith(self.prefix + "/")

    def relative(self, path: str) -> str:
        """Return the path below the prefix, without a leading slash."""
        clean = normalize_route_path(path)
        if clean == self.prefix:
            return ""
        remainder: str = clean[len(self.prefix) :]
        return remainder.lstrip("/")

    def resolve(self, subpath: str) -> Path | None:
        """Return the file *subpath* points at inside the directory, or None.

        The guard is the point: the subpath is unquoted first, because a client's
        %5c is a separator and not a filename; both separators are folded to one;
        every segment is checked, including the Windows names a POSIX filesystem
        happily stores (a drive letter, an alternate data stream after a colon, a
        reserved device name); the result is resolved; and a target that lands
        outside the mounted directory is refused. That is what turns
        '/../../etc/passwd', '..%5c..%5cwindows', and 'report.txt:stream' into a
        refusal instead of a leak.
        """
        text = urllib.parse.unquote(str(subpath)).replace("\\", "/").strip("/")
        if "\x00" in text:
            return None
        if not text:
            root_dir = Path(self.directory)
            return root_dir if root_dir.is_dir() else None
        parts = PurePosixPath(text).parts
        for part in parts:
            if (
                part in {"", ".", ".."}
                or part.startswith("/")
                or len(part) > MAX_SEGMENT_LENGTH
                or any(character in part for character in ":|")
                or _windows_device_name(part)
            ):
                return None
        root = Path(self.directory).resolve()
        candidate = (root / Path(*parts)).resolve()
        return candidate if _inside_directory(candidate, root) else None

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-friendly view of the mount."""
        return {
            "route_prefix": self.prefix,
            "directory": str(self.directory),
            "index_names": list(self.index_names),
            "cache_control": self.cache_control,
            "auth": bool(self.auth),
            "console": bool(self.console),
            "module": self.module,
            "methods": list(STATIC_METHODS),
        }


def _windows_device_name(part: str) -> bool:
    """Return True when *part* is a name Windows reserves, extension or not."""
    stem = str(part).split(".", 1)[0].strip().lower()
    return stem in WINDOWS_DEVICE_NAMES


def _inside_directory(candidate: Path, root: Path) -> bool:
    """Return True when *candidate* stayed inside *root* after resolution.

    A case-insensitive filesystem reports the same file under two spellings, so a
    case fold here keeps a legitimate request from turning into a spurious 404.
    """
    if candidate.is_relative_to(root):
        return True
    if not CASE_INSENSITIVE_PATHS:
        return False
    folded = PurePosixPath(candidate.as_posix().casefold())
    return folded.is_relative_to(PurePosixPath(root.as_posix().casefold()))


def presented_token(headers: Mapping[str, str] | Any) -> str:
    """Return the token a request presents: 'X-Kdx-Token', else 'Authorization: Bearer'.

    The chassis header is the documented one. The bearer form is what automation tools
    (n8n, Zapier, Make), MCP clients, and most HTTP libraries send without configuration,
    so it is accepted as the same secret.
    """
    direct = str(headers.get(TOKEN_HEADER) or "").strip()
    if direct:
        return direct
    scheme, _, credential = str(headers.get("Authorization") or "").strip().partition(" ")
    if scheme.lower() == "bearer":
        return credential.strip()
    # A browser WebSocket cannot set a header; it offers 'kdx.token.<TOKEN>' instead.
    offered = protocol_token(headers)
    if offered:
        return offered
    return ""  # the session cookie is no token: see ui_session.credentials


def new_token() -> str:
    """Return a fresh ephemeral shared secret."""
    return secrets.token_hex(DEFAULT_TOKEN_BYTES)


def is_wildcard_host(host: str) -> bool:
    """Return True when the bind address accepts every interface."""
    return str(host).strip() in WILDCARD_HOSTS


class IpcError(ValueError):
    """Raised when the control plane cannot be started or reached."""

    def __init__(self, message: str, *, hint: str | None = None) -> None:
        super().__init__(message)
        self.hint = hint
