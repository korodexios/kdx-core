"""The discovery file (``var/chassis.ipc``): how 'kdx stop' and 'kdx status' find a daemon.

Two daemons on one project share the file (started with ``--no-instance-lock``, or after the lock
file was deleted). Each writes its own announcement; the one that stops leaves the file of the
other alone, and puts it back when it had taken its place.
"""

from __future__ import annotations

import contextlib
import json
import os
import socket
from pathlib import Path

from ..fsio import atomic_write_text
from ..owner_only import private_parents
from .ipc_client import IpcDiscovery


class Announcement:
    """What one daemon wrote into the discovery file, and what stood there before."""

    def __init__(self, path: Path | None) -> None:
        self._path = path  # None: a server nobody has to find (tests, a one-shot run)
        self._earlier: IpcDiscovery | None = None

    def write(self, discovery: IpcDiscovery) -> None:
        """Publish *discovery* so that a reader never finds the file half written.

        The payload lands in a sibling and is renamed into place in one step: truncating it
        in place showed 'kdx status' an empty file, which it reads as no daemon. It is
        owner-only before the rename, so the token is never readable at the final path by
        anyone else - on Windows, too, where a 0600 mode means nothing.
        """
        if self._path is None:
            return
        private_parents(self._path.parent)
        found = IpcDiscovery.load(self._path)
        if found is not None and found.pid != os.getpid() and _listens(found):
            self._earlier = found
        _put(self._path, discovery)

    def withdraw(self) -> None:
        """Take the announcement back; another daemon that still listens gets its own again."""
        if self._path is None:
            return
        written = IpcDiscovery.load(self._path)
        if written is not None and written.pid != os.getpid():
            return  # another daemon's announcement: 'kdx stop' must still find that one
        with contextlib.suppress(OSError):
            if self._earlier is not None and _listens(self._earlier):
                _put(self._path, self._earlier)
            else:
                self._path.unlink()


def _put(path: Path, discovery: IpcDiscovery) -> None:
    payload = json.dumps(discovery.as_dict(), sort_keys=True) + "\n"
    atomic_write_text(path, payload, private=True, fsync=False)


def _listens(discovery: IpcDiscovery) -> bool:
    """Return True when the daemon lives and its port answers; a pid alone may be reused."""
    try:
        if not discovery.is_process_alive():
            return False
        socket.create_connection((discovery.host, discovery.port), 0.3).close()
    except (OSError, OverflowError, ValueError):  # a file somebody else wrote
        return False
    return True


__all__ = ["Announcement"]
