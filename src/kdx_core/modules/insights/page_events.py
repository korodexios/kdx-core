"""What a page may report: names the project itself knows, never words of the page's own.

A page tells about a click, a form, a screen or a search. Its report is only a hint which known
name to count: a command that exists, an area or a panel the manifest declares, an argument the
command takes. Everything else is dropped without a word.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any, Final

from ...kernel.cli_contract import CliCommand
from ...kernel.insights_wire import ENDINGS
from .counts import Event

MAX_EVENTS: Final[int] = 100
LONGEST: Final[float] = 86_400.0
OWN_AREAS: Final[tuple[str, ...]] = (
    "home",
    "commands",
    "activity",
    "system",
    "settings",
    "help",
)
"""The areas the console draws by itself; their panels are counted together."""
OWN_KINDS: Final[frozenset[str]] = frozenset({"commands", "clicks", "forms", "screens", "searches"})
YES_NO: Final[frozenset[str]] = frozenset({"yes", "no"})


def command_words(commands: Iterable[CliCommand]) -> dict[str, frozenset[str]]:
    """Return every runnable command path with the names of its arguments."""
    found: dict[str, frozenset[str]] = {}

    def walk(command: CliCommand, above: str) -> None:
        path = f"{above} {command.name}".strip()
        if command.handler is not None:
            found[path] = frozenset(argument.destination() for argument in command.args)
        for child in command.subcommands:
            walk(child, path)

    for command in commands:
        walk(command, "")
    return found


def screen_names(manifest: Mapping[str, Any]) -> frozenset[str]:
    """Return ``area`` and ``area/panel`` of every screen the manifest declares."""
    names = set(OWN_AREAS)
    for entry in manifest.get("modules", ()):
        names.add(str(entry["module"]))
        names.update(f"{entry['module']}/{panel['id']}" for panel in entry.get("panels", ()))
    return frozenset(names)


def _declared(said: Mapping[str, Any]) -> tuple[Event, dict[str, str]] | None:
    """Return an event of a module as the page names it; the counts know whether it exists."""
    module, name, words = said.get("module"), said.get("name"), said.get("words") or {}
    if not (isinstance(module, str) and isinstance(name, str) and isinstance(words, Mapping)):
        return None
    if module in OWN_KINDS:  # those names are given by the daemon alone
        return None
    return Event(module, name, "", {}), {str(key): str(value) for key, value in words.items()}


def _event(
    said: Mapping[str, Any],
    commands: Callable[[], Mapping[str, frozenset[str]]],
    screens: Callable[[], frozenset[str]],
) -> tuple[Event, dict[str, str]] | None:
    kind, name = said.get("kind"), str(said.get("name") or "")
    if kind == "events":
        return _declared(said)
    if kind in ("clicks", "forms"):
        fields = commands().get(name)
        if fields is None:
            return None
        known, words = {"again": YES_NO, "field": fields}, {}
        if kind == "clicks" and said.get("again") is True:
            words["again"] = "yes"
        if kind == "forms" and said.get("field"):
            words["field"] = str(said["field"])
            if words["field"] not in fields:
                return None
        return Event(str(kind), name.replace(" ", "."), "", known), words
    if kind in ("screens", "searches") and name in screens():
        words = {"found": "yes" if said.get("found") else "no"} if kind == "searches" else {}
        return Event(str(kind), name.replace("/", "."), "", {"found": YES_NO}), words
    return None


def read_events(
    payload: Any,
    commands: Callable[[], Mapping[str, frozenset[str]]],
    screens: Callable[[], frozenset[str]],
) -> list[tuple[Event, dict[str, str], float | None, str]]:
    """Return the reported events that name something known: event, words, seconds, ending.

    ValueError when the body is no list of events or too long.
    """
    listed = payload.get("events") if isinstance(payload, Mapping) else None
    if not isinstance(listed, list) or len(listed) > MAX_EVENTS:
        raise ValueError(f"events must be a list of at most {MAX_EVENTS}")
    found: list[tuple[Event, dict[str, str], float | None, str]] = []
    for said in listed:
        if not isinstance(said, Mapping):
            continue
        ended, seconds = said.get("ended", "done"), said.get("seconds")
        timed = isinstance(seconds, int | float) and not isinstance(seconds, bool)
        if ended not in ENDINGS or not (seconds is None or timed):
            continue
        if timed and not 0 <= float(seconds or 0) <= LONGEST:
            continue
        known = _event(said, commands, screens)
        if known is not None:
            found.append((*known, None if seconds is None else float(seconds), str(ended)))
    return found


__all__ = ["MAX_EVENTS", "OWN_KINDS", "command_words", "read_events", "screen_names"]
