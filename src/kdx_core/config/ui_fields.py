"""The ``core.ui`` settings with rules of their own: who sees the console, home, shown fields.

``core.ui.show_fields`` holds technical fields an admin chose to show to everyone. Each entry is
``area/panel:field`` (for example ``tickets/queue:id``). The settings editor and
``kdx config set`` refuse anything else, and the manifest only carries entries that pass, so a
hand-edited file cannot put junk or an unbounded list in front of the browser.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

CONSOLE_ROLE_KEY = "core.ui.console_role"
CONSOLE_ROLES = ("viewer", "contributor", "operator", "admin")
CONSOLE_KEY = "core.ui.console"
CONSOLE_PAGE = "/ui/"
HOME_KEY = "core.ui.home"
CONSOLE_HOME_KEY = "core.ui.console_home"
"""The panel Home opens with, ``area/panel``; empty: Home is the overview alone."""
FRAME_KEY = "core.ui.frame"
FRAMES = ("two", "one", "tabs", "none")
"""How many menus a page has: areas and their items, areas only, areas in a row, none."""
SIDE_LIST_KEY = "core.ui.side_list"
SIDE_LISTS = ("auto", "always")
"""``auto``: the second menu hides while it would hold one item."""
SHOW_FIELDS_KEY = "core.ui.show_fields"
MAX_SHOW_FIELDS = 200
MAX_SHOW_FIELD_LENGTH = 160
_ENTRY = re.compile(r"^[A-Za-z0-9_.\-]{1,64}/[A-Za-z0-9_.\-]{1,64}:[A-Za-z0-9_.\-]{1,64}$")

_PANEL = re.compile(r"^[A-Za-z0-9_.\-]{1,64}/[A-Za-z0-9_.\-]{1,64}$")
_HOME = re.compile(r"^(?:/[A-Za-z0-9._~-]+)+/?$")


def home_problem(value: Any) -> str:
    """Return what is wrong with a ``core.ui.home`` value, or ''; empty means no home.

    It becomes a redirect, so another host ('//host', 'https:'), an escape and '/' itself are
    refused.
    """
    text = str(value or "").strip()
    climbs = any(part in (".", "..") for part in text.split("/"))
    if text and (climbs or not _HOME.match(text)):
        return f"{HOME_KEY}: {text[:60]!r} is not a page of this daemon such as '/app/'"
    return ""


def console_home_problem(value: Any) -> str:
    """Return what is wrong with a ``core.ui.console_home`` value, or ''; empty means none."""
    text = "" if value is None else str(value).strip()
    if text and not _PANEL.match(text):
        return f"{CONSOLE_HOME_KEY}: {text[:60]!r} is not 'area/panel', like tickets/queue"
    return ""


def frame_of(config: Any) -> dict[str, str]:
    """Return the frame a page draws; a word that is none of the known ones reads as the default."""
    kind, side_list = config.get(FRAME_KEY, FRAMES[0]), config.get(SIDE_LIST_KEY, SIDE_LISTS[0])
    return {
        "kind": kind if kind in FRAMES else FRAMES[0],
        "side_list": side_list if side_list in SIDE_LISTS else SIDE_LISTS[0],
    }


def console_on(config: Any) -> bool:
    """Return False when core.ui.console turns the console's own page (/ui/) off."""
    return bool(config.get_bool(CONSOLE_KEY, True))


def front_page(config: Any) -> str:
    """Return the page people are sent to: the console, or without it core.ui.home ('' for none)."""
    if console_on(config):
        return CONSOLE_PAGE
    home = config.get(HOME_KEY, "")
    return "" if home_problem(home) else str(home or "").strip()


def ui_problem(key: str, value: Any) -> str:
    """Return what is wrong with *value* for a ``core.ui`` key that has a rule here, or ''."""
    checks = {
        SHOW_FIELDS_KEY: show_fields_problem,
        HOME_KEY: home_problem,
        CONSOLE_HOME_KEY: console_home_problem,
    }
    return checks[key](value) if key in checks else ""


def show_field_problem(entry: Any) -> str:
    """Return what is wrong with one entry, or '' when it is ``area/panel:field``."""
    text = str(entry)
    if not isinstance(entry, str) or len(text) > MAX_SHOW_FIELD_LENGTH or not _ENTRY.match(text):
        return f"{text[:60]!r} is not 'area/panel:field', like tickets/queue:id"
    return ""


def show_fields_problem(value: Any) -> str:
    """Return what is wrong with a whole ``core.ui.show_fields`` value, or ''."""
    if not isinstance(value, list | tuple):
        return f"{SHOW_FIELDS_KEY} must be a list of 'area/panel:field' entries"
    if len(value) > MAX_SHOW_FIELDS:
        return f"{SHOW_FIELDS_KEY} holds {len(value)} entries; the limit is {MAX_SHOW_FIELDS}"
    for entry in value:
        problem = show_field_problem(entry)
        if problem:
            return f"{SHOW_FIELDS_KEY}: {problem}"
    return ""


def clean_show_fields(raw: Any) -> list[str]:
    """Return the valid, unique entries of a stored value (anything else is dropped)."""
    items: Iterable[Any] = raw if isinstance(raw, list | tuple) else ()
    found: list[str] = []
    for entry in items:
        if not show_field_problem(entry) and entry not in found:
            found.append(entry)
        if len(found) >= MAX_SHOW_FIELDS:
            break
    return found
