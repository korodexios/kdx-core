"""Who a control-plane request is: the shared token, a user's token, or a console session.

The rules live here, apart from the server: the shared ``core.ipc.token`` is the admin
``owner``; a user token is compared against every stored hash in constant time; a session
counts only as the HttpOnly cookie. Each request by a named user is noted (when, from
where) for 'kdx users list' - in memory, written in batches (``token_usage.py``). A token
unused for the level's days (``core.security.level``) is refused until 'kdx users enable'.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import replace
from typing import Any
from weakref import WeakKeyDictionary

from .caller_proof import token_proof
from .owner_secret import shared_base
from .ui_session import caller_for as session_caller
from .users import OWNER_NAME, Caller, UserRecord, UserStore, caller_of

DAY = 86_400
GUESS_LIMIT = 20
"""Wrong tokens one address may present within GUESS_WINDOW before it gets 429."""
GUESS_WINDOW = 60.0
_TRACKED = 4096
_GUESSES: WeakKeyDictionary[Any, dict[str, deque[float]]] = WeakKeyDictionary()
_GUESS_LOCK = threading.Lock()


def throttled(server: Any, address: str, now: float | None = None) -> int:
    """Return the seconds *address* must wait after too many wrong tokens, else 0.

    Only a presented token counts (header, query or WebSocket subprotocol): a session
    cookie is signed, so guessing one is hopeless, and an expired cookie a browser keeps
    sending must not lock its owner out. While blocked every request from the address is
    refused, a right token too, so a lucky guess does not stand out.
    """
    moment = time.monotonic() if now is None else now
    with _GUESS_LOCK:
        recent = _GUESSES.get(server, {}).get(address)
        while recent and moment - recent[0] > GUESS_WINDOW:
            recent.popleft()
        if not recent or len(recent) < GUESS_LIMIT:
            return 0
        return max(1, int(GUESS_WINDOW - (moment - recent[0])) + 1)


def _guessed(server: Any, address: str) -> None:
    with _GUESS_LOCK:
        table = _GUESSES.setdefault(server, {})
        if address not in table and len(table) >= _TRACKED:
            table.pop(next(iter(table)))  # the oldest address makes room
        table.setdefault(address, deque(maxlen=GUESS_LIMIT)).append(time.monotonic())


def asleep(users: UserStore, user: UserRecord, days: int, now: float | None = None) -> bool:
    """Return True when *user*'s token went unused for more than *days* (0: it never sleeps).

    The newest of its creation, its last 'kdx users enable' and its last use counts.
    """
    if days <= 0:
        return False
    last = max(user.created_at, user.enabled_at, users.usage.last(user.name))
    return (time.time() if now is None else now) - last > days * DAY


def identify(
    server: Any, presented: str | None, session: str = "", address: str = ""
) -> Caller | None:
    """Return who *presented* (a token) or *session* (a cookie's value) is, or None."""
    if server.token_matches(presented):
        return Caller(OWNER_NAME, "admin", "shared")
    users = server.users
    caller: Caller | None = None
    old = False
    if users is not None:
        try:
            found = users.match(presented)
        except ValueError:
            found = None
        if found is not None:
            old = found[1]
            caller = replace(caller_of(found[0]), proof=token_proof(found[0], old=old))
    if caller is None and presented:
        _guessed(server, address)
    if caller is None and session:
        caller = session_caller(session, shared_base(server), users)
    if caller is not None and caller.source == "user" and users is not None:
        record = users.get(caller.name)
        if record is not None and asleep(users, record, int(server.token_sleep_days)):
            return None  # switched off for idleness: 'kdx users enable NAME' wakes it
        users.usage.note(caller.name, address, old=old)  # old: a rotated-out token in its grace
    return caller
