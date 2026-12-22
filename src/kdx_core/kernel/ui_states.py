"""The one status vocabulary: six words every project uses so the console can count and colour them.

In severity order: ``error``, ``waiting``, ``warning``, ``running``, ``ok``, ``done``.
A chip column or a Home card maps its own words with
``states = { pending = "waiting", failed = "error" }``; a key like ``">0"``, ``">=5"`` or ``"<-1"``
colours a number by range (the exact key is tried first, then the first range that holds; a value
that is no number has no range colour). The default colours: error red,
waiting orange, warning yellow, running blue, ok green, done grey (each person may change
them, see :mod:`.ui_state_look`). A state is never shown by colour alone: an icon or a word
goes with it. Only ``error``, ``waiting``, ``warning`` and ``running`` become bubbles.

The words replace the older ``tones`` (``ok`` stays ``ok``, ``warn`` is ``warning``, ``bad``
is ``error``, ``busy`` is ``running``, ``muted`` is ``done``); an old key name gets a hint
naming the new one (:data:`RENAMED`).
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Mapping
from typing import Any

STATES = ("error", "waiting", "warning", "running", "ok", "done")
SEVERITY: dict[str, int] = {state: rank for rank, state in enumerate(STATES)}
MAX_STATES = 32
# old key names a hint must still point away from
# a key like ">0", ">=5", "<-1.5" is a range; any other key is an exact value
RANGE_KEY = re.compile(r"^(>=|<=|>|<)(-?\d+(?:\.\d+)?)$")
RENAMED = {"tones": "states", "tone": "state", "badge": "counts"}


def closest(word: str) -> str:
    """Return a clause naming the state nearest to *word*, or the list of all six."""
    near = difflib.get_close_matches(word, STATES, n=1)
    return f"did you mean {near[0]!r}?" if near else f"known states: {', '.join(STATES)}"


def states_map(raw: Any, build: Any, ident: str) -> dict[str, str]:
    """Return the ``{value: state}`` map (exact keys only) of a chip column or card.

    Range keys (``">0"``) are left to :func:`ranges_of`; an unknown state is reported.
    """
    if not isinstance(raw, Mapping):
        return {}
    found: dict[str, str] = {}
    for word, state in list(raw.items())[:MAX_STATES]:
        if RANGE_KEY.match(str(word)):
            continue
        if str(state) in SEVERITY:
            found[str(word)] = str(state)
        else:
            build.issue(
                f"state {str(state)!r} for {str(word)!r} is not known; {closest(str(state))}", ident
            )
    return found


def ranges_of(raw: Any, build: Any, ident: str) -> list[list[Any]]:
    """Return ``[[op, number, state], ...]`` for the range keys of a states table, in order.

    ``states = { "0" = "done", ">0" = "waiting" }``: the exact key wins in the shell, then the
    first range that holds. An unknown state is reported and its range left out.
    """
    if not isinstance(raw, Mapping):
        return []
    found: list[list[Any]] = []
    for word, state in list(raw.items())[:MAX_STATES]:
        match = RANGE_KEY.match(str(word))
        if not match:
            continue
        if str(state) not in SEVERITY:
            build.issue(
                f"state {str(state)!r} for {str(word)!r} is not known; {closest(str(state))}", ident
            )
            continue
        number = float(match.group(2))
        found.append([match.group(1), int(number) if number.is_integer() else number, str(state)])
    return found


def state_fields(raw: Any, build: Any, ident: str) -> dict[str, Any]:
    """Return ``states`` (exact keys) and ``ranges`` of a states table, each only when not empty."""
    found = {"states": states_map(raw, build, ident), "ranges": ranges_of(raw, build, ident)}
    return {key: value for key, value in found.items() if value}
