"""The answer of an ``overview`` panel: is everything all right, and what does it look like.

A person looks at an overview for a second. So it says one sentence first, then draws the one
thing that matters as bars whose length is the real size, then lists the latest events::

    from kdx_core.kernel.ui_overview import bar, event, overview, part

    overview(
        "Both cards have room",
        bars=[bar("Card A", 24 * GIB, [part("Language model", 18 * GIB)], kind="bytes")],
        events=[event("Scans moved to card B", at=1766480400.0, state="warning")],
    )

The panel declares only ``type = "overview"`` and its ``source``; the route is the module's own.
"""

from __future__ import annotations

import math
import time
from collections.abc import Iterable, Sequence
from typing import Any

from .ui_states import STATES

MAX_BARS = 24
MAX_PARTS = 24
MAX_EVENTS = 20
MAX_TEXT = 200
KINDS = ("number", "bytes", "duration")


class OverviewError(ValueError):
    """A part of the answer was not acceptable; the message says which one and why."""


def one_line(value: Any, what: str) -> str:
    """Return *value* as one short line, or say what is wrong with it."""
    text = str(value).strip()
    if not text or len(text) > MAX_TEXT or any(ord(ch) < 32 for ch in text):
        raise OverviewError(f"{what} must be one line of 1-{MAX_TEXT} characters")
    return text


def amount(value: float, what: str) -> float:
    """Return *value* when it is a number of zero or more."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise OverviewError(f"{what} must be a number")
    if not math.isfinite(value) or value < 0:
        raise OverviewError(f"{what} must be zero or more")
    return value


def checked_state(value: str, what: str) -> str:
    """Return *value* when it is one of the six state words, or empty."""
    if value and value not in STATES:
        raise OverviewError(f"{what}: state {value!r} is not one of {', '.join(STATES)}")
    return value


def part(label: str, value: float, *, state: str = "") -> dict[str, Any]:
    """Return one piece of a bar: what takes *value* of it."""
    text = one_line(label, "a part's label")
    found: dict[str, Any] = {"label": text, "value": amount(value, f"part {text!r}")}
    if checked_state(state, f"part {text!r}"):
        found["state"] = state
    return found


def bar(
    label: str,
    total: float,
    parts: Iterable[dict[str, Any]] = (),
    *,
    kind: str = "number",
    note: str = "",
) -> dict[str, Any]:
    """Return one bar of *total* length; bars of one *kind* are drawn to one scale."""
    text = one_line(label, "a bar's label")
    if kind not in KINDS:
        raise OverviewError(f"bar {text!r}: kind {kind!r} is not one of {', '.join(KINDS)}")
    pieces = list(parts)
    if len(pieces) > MAX_PARTS:
        raise OverviewError(f"bar {text!r} has {len(pieces)} parts; the limit is {MAX_PARTS}")
    found: dict[str, Any] = {
        "label": text,
        "total": amount(total, f"bar {text!r}"),
        "kind": kind,
        "parts": pieces,
    }
    if note:
        found["note"] = one_line(note, f"the note of bar {text!r}")
    return found


def event(text: str, *, at: float | None = None, state: str = "") -> dict[str, Any]:
    """Return one line of what happened, *at* a Unix time."""
    line = one_line(text, "an event")
    found: dict[str, Any] = {"text": line}
    if at is not None:
        found["at"] = amount(at, f"the time of event {line!r}")
    if checked_state(state, f"event {line!r}"):
        found["state"] = state
    return found


def overview(
    sentence: str,
    *,
    state: str = "ok",
    bars: Sequence[dict[str, Any]] = (),
    events: Sequence[dict[str, Any]] = (),
    at: float | None = None,
) -> dict[str, Any]:
    """Return the whole answer; *at* is when the numbers were read (now, unless given)."""
    if len(bars) > MAX_BARS:
        raise OverviewError(f"{len(bars)} bars; the limit is {MAX_BARS}")
    return {
        "sentence": one_line(sentence, "the sentence"),
        "state": checked_state(state, "the overview") or "ok",
        "at": time.time() if at is None else amount(at, "the time of the overview"),
        "bars": list(bars),
        "events": list(events)[:MAX_EVENTS],
    }


__all__ = ["OverviewError", "bar", "event", "overview", "part"]
