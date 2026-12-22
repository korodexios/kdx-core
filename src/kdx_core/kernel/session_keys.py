"""The keys that sign console sessions: replaced on their own, with an overlap.

``data/session.key`` holds a small key ring: each key with the time it was made. The newest
key signs; every key still inside its overlap verifies, so a replaced key signs nobody out.
A key is replaced after the level's days (``core.security.level``: basic 90, standard 30,
strict 7); the one before it is kept while a session it signed may still be alive (the idle
window plus a day), then dropped. Nobody runs anything: the ring is looked at whenever a
session is signed or renewed. Deleting the file (then restarting) signs everyone out.

The ring, like ``data/owner.key``, is a plain owner-only file (0600, written atomically), not
encrypted: its protection is the file permissions. ``use_io`` could route it through other
storage, but nothing in the core does so today.
"""

from __future__ import annotations

import base64
import contextlib
import itertools
import json
import logging
import secrets
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..fsio import atomic_write_bytes

_LOG = logging.getLogger("kdx.sessions")
SECRET_BYTES = 32
DAY = 86_400
_LOCK = threading.Lock()
_SECRETS: dict[str, tuple[tuple[int, int, int] | None, bytes]] = {}
_RINGS: dict[str, tuple[tuple[int, int, int] | None, list[tuple[float, bytes]]]] = {}
Reader = Callable[[Path], bytes | None]
Writer = Callable[[Path, bytes], None]


def _plain_read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except OSError:
        return None


def _plain_write(path: Path, data: bytes) -> None:
    atomic_write_bytes(path, data, private=True)


_IO: dict[str, Any] = {"read": _plain_read, "write": _plain_write}
"""How the ring file is read and written: plain owner-only files unless ``use_io`` says else."""


def use_io(read: Reader, write: Writer) -> None:
    """Route the ring and owner files through *read* and *write* (no caller in the core yet)."""
    with _LOCK:
        _IO["read"], _IO["write"] = read, write
        _RINGS.clear()
        _SECRETS.clear()


def _decode(raw: bytes | None) -> list[tuple[float, bytes]]:
    if not raw:
        return []
    try:
        data = json.loads(raw.decode("utf-8"))
        ring = [(float(item["made"]), base64.b64decode(item["key"])) for item in data["keys"]]
    except (ValueError, KeyError, TypeError, UnicodeDecodeError):
        return []
    return sorted((item for item in ring if len(item[1]) >= SECRET_BYTES), reverse=True)


def _encode(ring: list[tuple[float, bytes]]) -> bytes:
    keys = [{"made": round(made, 3), "key": base64.b64encode(key).decode()} for made, key in ring]
    return (json.dumps({"schema": 1, "keys": keys}, indent=2) + "\n").encode("utf-8")


def _stamp(path: Path) -> tuple[int, int, int] | None:
    try:
        status = path.stat()
    except OSError:
        return None
    return status.st_ino, status.st_mtime_ns, status.st_size


def ring(
    path: Path,
    *,
    rotate_days: int = 0,
    keep_seconds: int = 0,
    clock: Callable[[], float] | None = None,
) -> tuple[bytes, ...]:
    """Return the session keys of *path*, newest first; make or replace one when due.

    With *rotate_days* the newest key is replaced once it is that old, and keys older than
    *keep_seconds* past their successor are dropped. Without, the ring is only read (and
    made, the first time).
    """
    now = (clock or time.time)()
    with _LOCK:
        stamp = _stamp(path)
        known = _RINGS.get(str(path))
        keys = known[1] if known is not None and known[0] == stamp else _decode(_IO["read"](path))
        changed = not keys or bool(rotate_days and now - keys[0][0] >= rotate_days * DAY)
        if not keys and stamp is not None:
            _LOG.warning("%s was not readable; every console session has to sign in again", path)
        if changed:
            keys = [(now, secrets.token_bytes(SECRET_BYTES)), *keys]
        if keep_seconds:  # a key is dropped once its successor is older than the overlap
            kept = [
                keys[0],
                *(key for prev, key in itertools.pairwise(keys) if now - prev[0] < keep_seconds),
            ]
            changed = changed or len(kept) != len(keys)
            keys = kept
        if changed:
            with contextlib.suppress(OSError):
                _IO["write"](path, _encode(keys))
            reread = _decode(_IO["read"](path))  # the file on disk wins a race
            keys = reread or keys
        _RINGS[str(path)] = (_stamp(path), keys)
        return tuple(key for _, key in keys)


def lasting_secret(path: Path) -> bytes:
    """Return the random secret kept in *path*; make it (private, sealed like the ring) if absent.

    When the file cannot be written the secret lives for this process only, and is cached so
    every call in it agrees.
    """
    with _LOCK:
        stamp = _stamp(path)
        known = _SECRETS.get(str(path))
        if known is not None and known[0] == stamp:
            return known[1]
        secret = _IO["read"](path)
        if not secret or len(secret) < SECRET_BYTES:
            secret = secrets.token_bytes(SECRET_BYTES)
            try:
                _IO["write"](path, secret)
                secret = _IO["read"](path) or secret  # the file on disk wins a race
            except OSError:
                pass  # unwritable: kept in memory below, for this process only
        _SECRETS[str(path)] = (_stamp(path), secret)
        return secret  # type: ignore[no-any-return]


def forget() -> None:
    """Drop every cached ring and secret (tests, and a level change that reseals the files)."""
    with _LOCK:
        _RINGS.clear()
        _SECRETS.clear()
