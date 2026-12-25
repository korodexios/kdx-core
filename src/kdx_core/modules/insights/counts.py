"""Weekly sums of declared events: how often, how it ended, how long it took.

Only what a module declared can be counted: an event by its name, and words each from a list written
beforehand. There is no field for free text, so a name, a path or an error message has no way in.
Nothing here says who did it or when within the week. Times are kept as a histogram, which gives the
median and the slowest twentieth without keeping one single time.
"""

from __future__ import annotations

import re
import threading
import time
from bisect import bisect_left
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from ... import jsonio
from ...fsio import atomic_write_text

ENDINGS: Final[tuple[str, ...]] = ("done", "refused", "failed", "cancelled", "left")
BOUNDS: Final[tuple[float, ...]] = (0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60, 300, 3600)
"""Seconds up to which a time falls into a column; the last column takes the rest."""
KEEP_WEEKS: Final[int] = 52
MAX_ROWS: Final[int] = 5000
MAX_PROPERTIES: Final[int] = 4
MAX_WORDS: Final[int] = 24
_NAME = re.compile(r"[a-z0-9][a-z0-9_.-]{0,63}")
_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")

Key = tuple[str, str, str, str, tuple[tuple[str, str], ...]]


class EventError(ValueError):
    """An event nobody declared, or a declaration that is not one."""


@dataclass(frozen=True)
class Event:
    """One thing a module lets be counted, with a sentence a person reads."""

    module: str
    name: str
    text: str
    words: Mapping[str, frozenset[str]]


def declare(module: str, name: str, said: Mapping[str, Any]) -> Event:
    """Return the event of a module's manifest; EventError when it is not acceptable."""
    text, listed = str(said.get("text") or "").strip(), said.get("words") or {}
    if not _NAME.fullmatch(name) or not text or not isinstance(listed, Mapping):
        raise EventError(f"event {name!r} of {module} needs a plain name and a text for people")
    if len(listed) > MAX_PROPERTIES:
        raise EventError(f"event {name!r} of {module} has more than {MAX_PROPERTIES} properties")
    words: dict[str, frozenset[str]] = {}
    for key, choices in listed.items():
        fits = isinstance(choices, list | tuple) and 0 < len(choices) <= MAX_WORDS
        if not (fits and _NAME.fullmatch(key) and all(_WORD.fullmatch(str(c)) for c in choices)):
            raise EventError(f"{key!r} of event {name!r} needs a list of 1-{MAX_WORDS} plain words")
        words[key] = frozenset(str(choice) for choice in choices)
    return Event(module, name, text, words)


def week_of(moment: float) -> str:
    """Return the ISO week of *moment*, such as ``2026-W52``."""
    year, week, _day = datetime.fromtimestamp(moment, UTC).isocalendar()
    return f"{year}-W{week:02}"


def _share(columns: list[int], part: float) -> float | None:
    """Return the time under which *part* of the times lies; None without any."""
    total, seen = sum(columns), 0
    for index, count in enumerate(columns):
        seen += count
        if total and seen >= total * part:
            return float(BOUNDS[min(index, len(BOUNDS) - 1)])
    return None


class Counts:
    """The sums of one installation, in memory and, when saved, in one file."""

    def __init__(self, path: Path, *, version: str, clock: Callable[[], float] = time.time) -> None:
        self._path, self._version, self._clock = path, version, clock
        self._lock = threading.Lock()
        self._events: dict[tuple[str, str], Event] = {}
        self.dropped = 0
        self._rows: dict[Key, dict[str, Any]] = self._load()

    def allow(self, events: Iterable[Event]) -> None:
        """Let *events* be counted from now on."""
        with self._lock:
            self._events.update({(event.module, event.name): event for event in events})

    def add(
        self,
        module: str,
        name: str,
        *,
        seconds: float | None = None,
        ended: str = "done",
        words: Mapping[str, str] | None = None,
    ) -> None:
        """Count one event; EventError, and nothing kept, when it was not declared like that."""
        event, given = self._events.get((module, name)), dict(words or {})
        if event is None:
            raise EventError("an event nobody declared")
        if ended not in ENDINGS:
            raise EventError(f"an event ends as one of {', '.join(ENDINGS)}")
        if any(value not in event.words.get(key, ()) for key, value in given.items()):
            raise EventError(f"a word that event {name!r} does not list")
        key = (week_of(self._clock()), self._version, module, name, tuple(sorted(given.items())))
        with self._lock:
            row = self._rows.get(key)
            if row is None:
                if len(self._rows) >= MAX_ROWS:
                    self.dropped += 1
                    return
                row = self._rows[key] = {"ended": {}, "times": [0] * (len(BOUNDS) + 1)}
            row["ended"][ended] = row["ended"].get(ended, 0) + 1
            if seconds is not None and seconds >= 0:
                row["times"][bisect_left(BOUNDS, seconds)] += 1

    def rows(self) -> list[dict[str, Any]]:
        """Return every sum, the oldest week first."""
        with self._lock:
            kept = [
                (key, dict(row["ended"]), list(row["times"])) for key, row in self._rows.items()
            ]
        return [
            {
                "week": week,
                "version": version,
                "module": module,
                "event": name,
                "words": dict(words),
                "count": sum(ended.values()),
                "ended": ended,
                "median": _share(times, 0.5),
                "slowest": _share(times, 0.95),
            }
            for (week, version, module, name, words), ended, times in sorted(kept)
        ]

    def save(self) -> None:
        """Write the sums; called once in a while, not for every event."""
        with self._lock:
            rows = [[*key[:4], dict(key[4]), row] for key, row in self._rows.items()]
            text = jsonio.dumps({"rows": rows})
        self._path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self._path, text + "\n")

    def clear(self) -> None:
        """Forget everything, the file too."""
        with self._lock:
            self._rows.clear()
            self._path.unlink(missing_ok=True)

    def _load(self) -> dict[Key, dict[str, Any]]:
        oldest = week_of(self._clock() - KEEP_WEEKS * 7 * 86_400)
        try:
            listed = jsonio.load_path(self._path)["rows"]
            read: dict[Key, dict[str, Any]] = {
                (week, version, module, name, tuple(sorted(words.items()))): {
                    "ended": {str(k): int(v) for k, v in row["ended"].items() if k in ENDINGS},
                    "times": [int(n) for n in row["times"]],
                }
                for week, version, module, name, words, row in listed
                if week >= oldest and len(row["times"]) == len(BOUNDS) + 1
            }
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            return {}
        return read


__all__ = ["BOUNDS", "ENDINGS", "Counts", "Event", "EventError", "declare", "week_of"]
