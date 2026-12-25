"""What the sums say in sentences: the few things that stand out, the numbers come after."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any, Final

from ...kernel.i18n import N_
from ...version import parse_version

WEEKS: Final[int] = 5
"""How many of the last counted weeks are looked at."""
ENOUGH: Final[int] = 5
"""A sentence needs at least so many events: one bad afternoon says nothing."""
SHARE: Final[float] = 1 / 3
SLOW: Final[float] = 5.0
MOST: Final[int] = 8

SLOWEST = N_("{what} takes up to {seconds} s, longer than everything else.")
FAILS = N_("{what} did not succeed {failed} of {count} times.")
LEFT = N_("The form {what} was left unfinished {left} of {count} times.")
LEFT_AT = N_(
    "The form {what} was left unfinished {left} of {count} times, mostly at the field {field}."
)
LOST = N_("The search in {what} found nothing {lost} of {count} times.")
AGAIN = N_("{what} was pressed again {count} times before it answered.")
SLOWER = N_("Since version {version} {what} takes {now} s instead of {before} s.")
FINE = N_("Nothing stands out.")

Say = Callable[..., str]
Told = dict[str, str]


def _named(row: Mapping[str, Any]) -> str:
    return str(row.get("text") or "").rstrip(".") or str(row["event"]).replace(".", " ")


def _grouped(rows: Iterable[Mapping[str, Any]], *modules: str) -> list[list[Mapping[str, Any]]]:
    """Return the rows of *modules* (all but the page's when empty), one list for each event."""
    groups: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
    for row in rows:
        page = row["module"] in ("clicks", "forms", "screens", "searches")
        if row["module"] in modules or (not modules and not page):
            groups.setdefault((row["module"], row["event"]), []).append(row)
    return list(groups.values())


def _ended(group: Iterable[Mapping[str, Any]], *endings: str) -> int:
    return sum(int(row["ended"].get(ending, 0)) for row in group for ending in endings)


def _many(part: int, whole: int) -> bool:
    return whole >= ENOUGH and part >= whole * SHARE


def _slow(rows: list[Mapping[str, Any]], say: Say) -> list[Told]:
    timed = [row for row in rows if row["slowest"] is not None and row["module"] != "screens"]
    worst = max(timed, key=lambda row: float(row["slowest"]), default=None)
    if worst is None or float(worst["slowest"]) < SLOW or len(rows) < 2:
        return []
    said = say(SLOWEST, what=_named(worst), seconds=f"{worst['slowest']:g}")
    return [{"text": said, "state": "waiting"}]


def _failing(rows: list[Mapping[str, Any]], say: Say) -> list[Told]:
    found = []
    for group in _grouped(rows):
        count, failed = sum(row["count"] for row in group), _ended(group, "failed", "refused")
        if _many(failed, count):
            said = say(FAILS, what=_named(group[0]), failed=failed, count=count)
            found.append({"text": said, "state": "error"})
    return found


def _unfinished(rows: list[Mapping[str, Any]], say: Say) -> list[Told]:
    found = []
    for group in _grouped(rows, "forms"):
        count, left = sum(row["count"] for row in group), _ended(group, "left")
        if not _many(left, count):
            continue
        at: dict[str, int] = {}
        for row in group:
            if field := row["words"].get("field"):
                at[field] = at.get(field, 0) + int(row["ended"].get("left", 0))
        field = max(at, key=lambda name: at[name], default="")
        said = say(
            LEFT_AT if field else LEFT, what=_named(group[0]), left=left, count=count, field=field
        )
        found.append({"text": said, "state": "warning"})
    return found


def _searches(rows: list[Mapping[str, Any]], say: Say) -> list[Told]:
    found = []
    for group in _grouped(rows, "searches"):
        count = sum(row["count"] for row in group)
        lost = sum(row["count"] for row in group if row["words"].get("found") == "no")
        if _many(lost, count):
            said = say(LOST, what=_named(group[0]), lost=lost, count=count)
            found.append({"text": said, "state": "warning"})
    return found


def _impatient(rows: list[Mapping[str, Any]], say: Say) -> list[Told]:
    found = []
    for group in _grouped(rows, "clicks"):
        again = sum(row["count"] for row in group if row["words"].get("again"))
        if again >= ENOUGH:
            said = say(AGAIN, what=_named(group[0]), count=again)
            found.append({"text": said, "state": "waiting"})
    return found


def _order(version: str) -> tuple[Any, ...]:
    try:
        return (1, parse_version(version))
    except ValueError:
        return (0, version)


def _slower(rows: list[Mapping[str, Any]], say: Say) -> list[Told]:
    found = []
    for group in _grouped(rows):
        timed = [row for row in group if row["median"] is not None and row["count"] >= ENOUGH]
        by_version = {row["version"]: row for row in timed}
        if len(by_version) < 2:
            continue
        before, now = (by_version[name] for name in sorted(by_version, key=_order)[-2:])
        if float(now["median"]) >= 1 and float(now["median"]) >= 2 * float(before["median"]):
            seconds = {"now": f"{now['median']:g}", "before": f"{before['median']:g}"}
            said = say(SLOWER, version=now["version"], what=_named(now), **seconds)
            found.append({"text": said, "state": "warning"})
    return found


def sentences(rows: Sequence[Mapping[str, Any]], this_week: str, say: Say) -> list[Told]:
    """Return at most ``MOST`` sentences about the last weeks up to *this_week*, worst first."""
    weeks = sorted({row["week"] for row in rows if row["week"] <= this_week})[-WEEKS:]
    recent = [row for row in rows if row["week"] in weeks]
    found = [
        told
        for look in (_failing, _slower, _unfinished, _slow, _searches, _impatient)
        for told in look(recent, say)
    ]
    return found[:MOST] or [{"text": say(FINE), "state": "ok"}]


__all__ = ["sentences"]
