"""What the control plane needs to hand a file over HTTP: its type, a byte range, a frame rule.

Infrastructure only, stdlib only. ``ipc`` imports these names, so a handler that serves a
file keeps one place to look; nothing here opens a socket.
"""

from __future__ import annotations

import mimetypes
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .browser_features import policy

CONTENT_OCTET_STREAM = "application/octet-stream"
UNSATISFIABLE = "unsatisfiable"
CHUNK_BYTES = 256 * 1024
"""The most a file answer reads from disk at a time: a large file never sits in memory whole."""

PAGE_POLICY: str = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self' data:; "
    "connect-src 'self'; frame-src 'self'; object-src 'none'; base-uri 'self'; "
    "form-action 'self'; frame-ancestors {ancestors}"
)
"""What a page served by the daemon may load: scripts only from its own files (no inline
script, no eval), no plugins, no foreign <base> or form target; inline styles stay allowed
(the console and the app tiers set them). docs/SECURITY.md explains each rule."""

SECURITY_HEADERS: tuple[tuple[str, str], ...] = (
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Content-Security-Policy", PAGE_POLICY.format(ancestors="'none'")),
    ("Referrer-Policy", "no-referrer"),
    ("Cross-Origin-Opener-Policy", "same-origin"),
    ("Cross-Origin-Resource-Policy", "same-site"),
    ("Permissions-Policy", policy()),  # a module's [ui] permissions opens a feature
)
"""Sent with every answer a handler did not set them on (see with_security_headers)."""


def page_headers(http_server: Any) -> tuple[tuple[str, str], ...]:
    """Return SECURITY_HEADERS with the browser features the active modules asked for opened."""
    asked = getattr(getattr(http_server, "kdx_ipc", None), "browser_features", ())
    if not asked:
        return SECURITY_HEADERS
    opened = policy(name for name, _ in asked)
    return tuple(
        (key, opened if key == "Permissions-Policy" else value) for key, value in SECURITY_HEADERS
    )


def _unbroken(text: Any) -> str:
    return str(text).replace("\r", "").replace("\n", "")


def with_security_headers(
    headers: Iterable[tuple[str, str]], http_server: Any
) -> list[tuple[str, str]]:
    """Return *headers* plus every page safety header (page_headers) not set."""
    # a line break would end the header and let its value begin another one
    merged = [(_unbroken(key), _unbroken(value)) for key, value in headers]
    present = {key.lower() for key, _ in merged}
    merged.extend(item for item in page_headers(http_server) if item[0].lower() not in present)
    return merged


EMBEDDABLE_HEADERS: tuple[tuple[str, str], ...] = (
    ("X-Frame-Options", "SAMEORIGIN"),
    ("Content-Security-Policy", PAGE_POLICY.format(ancestors="'self'")),
)
"""Sent instead of the default DENY by a mount that opted in to being framed (the shell's
embed panel). Only the same origin may frame it; every other mount keeps DENY."""

ACTIVE_SUFFIXES = frozenset(
    {".htm", ".html", ".shtml", ".svg", ".svgz", ".xht", ".xhtml", ".xml", ".xsl", ".xslt"}
)
"""File types a browser runs script in when it opens them: an untrusted mount downloads them."""


def mount_headers(path: Path, *, embeddable: bool, untrusted: bool) -> tuple[tuple[str, str], ...]:
    """Return the headers a static mount adds to *path*: its frame rule, and the sandbox.

    A mount of user content (uploads, exports, reports) is same-origin with the console, so an
    '.html' or '.svg' someone put there would run script with the console's rights and could
    read its token. ``untrusted`` answers every file with ``Content-Security-Policy: sandbox``
    (no script, an opaque origin) and makes the active types a download.
    """
    frame = EMBEDDABLE_HEADERS if embeddable else ()
    if not untrusted:
        return frame
    ancestors = "frame-ancestors 'self'" if embeddable else "frame-ancestors 'none'"
    headers = [item for item in frame if item[0] != "Content-Security-Policy"]
    headers.append(("Content-Security-Policy", f"sandbox; {ancestors}"))
    if Path(path).suffix.lower() in ACTIVE_SUFFIXES:
        headers.append(("Content-Disposition", "attachment"))
    return tuple(headers)


_EXTRA_CONTENT_TYPES: dict[str, str] = {
    ".css": "text/css",
    ".csv": "text/csv",
    ".htm": "text/html",
    ".html": "text/html",
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".txt": "text/plain",
    ".wasm": "application/wasm",
}


def guess_content_type(name: str) -> str:
    """Return the media type for *name*, defaulting to octet-stream.

    The small table settles the extensions mimetypes answers differently per
    platform - '.js' is the usual offender, and on Windows '.csv' comes back as
    'application/vnd.ms-excel' - so a dashboard gets the same type on every host,
    and a static build keeps caching it.
    """
    suffix = Path(str(name)).suffix.lower()
    if suffix in _EXTRA_CONTENT_TYPES:
        return _EXTRA_CONTENT_TYPES[suffix]
    guessed, _encoding = mimetypes.guess_type(str(name))
    return guessed or CONTENT_OCTET_STREAM


def parse_byte_range(header: str | None, size: int) -> tuple[int, int] | str | None:
    """Read one HTTP 'Range: bytes=...' header against a body of *size* bytes.

    Returns the inclusive (first, last) window to send, ``None`` when the whole body is
    due (no header, another unit, several ranges, or a malformed value - all of which
    the standard says a server may ignore), and ``UNSATISFIABLE`` when the range starts
    past the end, which is answered 416.
    """
    text = str(header or "").strip().lower()
    if not text.startswith("bytes=") or "," in text:
        return None
    first, _, last = text[6:].strip().partition("-")
    try:
        if not first:
            count = int(last)
            if count <= 0 or not size:
                return UNSATISFIABLE
            return (max(size - count, 0), size - 1)
        start = int(first)
        end = int(last) if last else size - 1
    except ValueError:
        return None
    if start < 0 or (last and end < start):
        return None
    if start >= size:
        return UNSATISFIABLE
    return (start, min(end, size - 1))


def read_window(target: Path, window: tuple[int, int] | None) -> bytes:
    """Return the file, or only the inclusive *window* of it (the rest is never read)."""
    if window is None:
        return target.read_bytes()
    with target.open("rb") as handle:
        handle.seek(window[0])
        return handle.read(window[1] - window[0] + 1)


def range_headers(window: tuple[int, int] | str | None, size: int) -> tuple[tuple[str, str], ...]:
    """Return the headers that go with an answer to a range request over *size* bytes."""
    if isinstance(window, str):
        return (("Content-Range", f"bytes */{size}"),)
    if window is None:
        return ()
    return (("Content-Range", f"bytes {window[0]}-{window[1]}/{size}"),)


@dataclass(frozen=True, slots=True)
class IpcFile:
    """A route's answer that is a file on disk, sent in chunks and never read whole.

    Return it from a route for anything that may be large (media, exports, backups). The
    control plane answers the request's own ``Range`` (206 / 416) and ``If-None-Match`` (304)
    itself, as it does for a static mount. ``IpcResponse.file`` stays for small files that a
    handler wants to hold as bytes.
    """

    path: Path | str
    content_type: str = ""
    cache_control: str = "no-cache"
    headers: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class FilePlan:
    """What answering one file request takes: status, headers, and the bytes to copy."""

    path: Path
    status: int
    content_type: str
    headers: tuple[tuple[str, str], ...]
    window: tuple[int, int] | None
    size: int

    @property
    def length(self) -> int:
        """Return the number of body bytes the answer carries."""
        if self.status not in (200, 206):
            return 0
        return self.size if self.window is None else self.window[1] - self.window[0] + 1


def plan_file(answer: IpcFile, range_header: str | None, if_none_match: str | None) -> FilePlan:
    """Return how to answer *answer* for this request; raise OSError when it cannot be read."""
    target = Path(answer.path)
    stamp = target.stat()
    size = stamp.st_size
    etag = f'W/"{int(stamp.st_mtime)}-{size}"'
    headers = (
        ("Cache-Control", answer.cache_control),
        ("ETag", etag),
        ("Accept-Ranges", "bytes"),
        *answer.headers,
    )
    kind = answer.content_type or guess_content_type(target.name)
    if str(if_none_match or "").strip() == etag:
        return FilePlan(target, 304, kind, headers, None, size)
    window = parse_byte_range(range_header, size)
    status = 416 if isinstance(window, str) else 200 if window is None else 206
    return FilePlan(
        target,
        status,
        kind,
        (*headers, *range_headers(window, size)),
        None if isinstance(window, str) else window,
        size,
    )


def copy_file(plan: FilePlan, write: Callable[[bytes], object]) -> None:
    """Write the planned bytes through *write*, at most CHUNK_BYTES read at a time."""
    remaining = plan.length
    with plan.path.open("rb") as handle:
        if plan.window is not None:
            handle.seek(plan.window[0])
        while remaining > 0:
            chunk = handle.read(min(CHUNK_BYTES, remaining))
            if not chunk:
                return  # the file shrank under us; the client sees a short body
            write(chunk)
            remaining -= len(chunk)


def kept_nowhere(
    headers: Sequence[tuple[str, str]], content_type: str
) -> Sequence[tuple[str, str]]:
    """Return *headers* with no-store for data: 'back' after a sign-out must not show it again."""
    if "json" not in content_type or any(key.lower() == "cache-control" for key, _ in headers):
        return headers
    return (*headers, ("Cache-Control", "no-store"))
