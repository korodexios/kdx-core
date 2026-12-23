"""Keep a long-lived connection's caller in step with the user store.

An HTTP request is identified once and ends; a WebSocket or an event feed stays open for
hours. Checking the caller only at connect would let a user removed with 'kdx users remove',
or demoted with 'kdx users role', keep acting and keep receiving events until they leave. So
every message, and every event before it is delivered, asks the store again: a removed user, a
rotated token (after its grace) or, for a session, a new password ends the connection; a changed
role applies to the next message.

The shared token cannot change while the daemon runs, so the owner is never re-checked.
"""

from __future__ import annotations

import threading
from dataclasses import replace
from typing import Any

from .caller_proof import holds, token_proof
from .users import Caller, UserStore, caller_of


class Revoked(Exception):
    """The connection's user was removed, or what let them in no longer does."""


class LiveCaller:
    """The caller of one connection, refreshed from the user store."""

    def __init__(self, caller: Caller | None, users: UserStore | None) -> None:
        self._caller = caller
        self._users = users if caller is not None and caller.source == "user" else None
        self._lock = threading.Lock()
        self._revoked = False
        record = self._users.get(caller.name) if self._users is not None and caller else None
        found = token_proof(record) if record is not None else ""
        self._proof = (caller.proof if caller is not None else "") or found

    @property
    def caller(self) -> Caller | None:
        with self._lock:
            return self._caller

    def check(self) -> Caller | None:
        """Return the caller as the store has it now; raise Revoked when it is gone.

        The store re-reads its file only when the file changed, so a check costs one 'stat'.
        """
        with self._lock:
            if self._revoked:
                raise Revoked
            if self._users is None or self._caller is None:
                return self._caller
            record = self._lookup(self._caller.name)
            if record is None or not holds(self._proof, record):
                self._revoked = True
                raise Revoked
            before = self._caller
            held = (before.role, before.paths, before.grants)
            if (record.role, record.paths, record.grants) != held:
                self._caller = replace(caller_of(record), proof=self._proof)
            return self._caller

    def _lookup(self, name: str) -> Any:
        assert self._users is not None
        try:
            return self._users.get(name)
        except ValueError:
            return None  # an unreadable store refuses rather than trusts the old answer
