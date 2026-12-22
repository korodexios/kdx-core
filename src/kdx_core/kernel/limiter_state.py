"""The state file of a rate limiter: reading it, and what it says to a person."""

from __future__ import annotations

import math
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Final

from .. import jsonio

STATE_SUFFIX: Final[str] = ".json"


def day_of(moment: float) -> str:
    return datetime.fromtimestamp(moment).strftime("%Y-%m-%d")


def sound(state: Any) -> Any:
    """Return *state* without the numbers that are none: a damaged file must not stop a call."""
    if not isinstance(state, dict):
        return state
    numbers = ("used", "calls", "daily_budget", "min_interval", "jitter", "cooldown_until")
    kept = dict(state)
    for key in (*numbers, "last_call"):
        value = kept.get(key)
        if value is None or isinstance(value, bool):
            continue
        try:
            fine = isinstance(value, int | float) and math.isfinite(value)
        except OverflowError:  # an integer of hundreds of digits
            fine = False
        if not fine:
            del kept[key]
    return kept


def describe(name: str, state: dict[str, Any], now: float) -> dict[str, Any]:
    """Return the JSON view of one limiter state; *now* decides what is still running."""
    budget = state.get("daily_budget")
    used = int(state.get("used") or 0)
    until = float(state.get("cooldown_until") or 0.0)
    cooling = until > now
    return {
        "name": name,
        "min_interval": state.get("min_interval"),
        "daily_budget": budget,
        "used_today": used,
        "remaining_today": None if budget is None else max(0, int(budget) - used),
        "calls": int(state.get("calls") or 0),
        "last_call": state.get("last_call"),
        "cooling_down": cooling,
        "cooldown_seconds": round(until - now, 1) if cooling else 0.0,
        "cooldown_reason": str(state.get("cooldown_reason") or "") if cooling else "",
        "cooldown_until": until if cooling else None,
    }


def read_limiter_states(directory: Path, *, now: float | None = None) -> list[dict[str, Any]]:
    """Return every limiter state under *directory*, read-only (no lock, no rewrite).

    This is what ``kdx doctor`` and ``kdx limiter list`` show, so it works from any
    process, including one that never declared the limiter.
    """
    moment = float(time.time() if now is None else now)
    rows: list[dict[str, Any]] = []
    if not directory.is_dir():
        return rows
    for item in sorted(directory.glob(f"*{STATE_SUFFIX}")):
        try:
            state = sound(jsonio.load_path(item))
        except (OSError, ValueError):
            continue
        if not isinstance(state, dict):
            continue
        if state.get("day") != day_of(moment):
            state["used"] = 0
        rows.append(describe(item.stem, state, moment))
    return rows


__all__ = ["STATE_SUFFIX", "day_of", "describe", "read_limiter_states", "sound"]
