"""How a person wants one table's rows shown: coloured by state, and in which order.

Stored under ``layout.views`` as ``{"AREA/PANEL": {"highlight": bool, "sort": "..."}}``. The
default (no colour, original order) is never stored: a panel without an entry is drawn exactly
as the module declared it. The shell and ``kdx ui layout set --panel`` meet the same rules here.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from .ui_personal import PrefsError, validate_layout

SORTS = ("original", "waiting_first", "oldest_first")
"""Original order; most severe state first; oldest ``since`` first among rows still waiting."""
VIEW_KEYS = ("highlight", "sort")
MAX_VIEWS = 100
_PANEL = re.compile(r"^[a-z][a-z0-9_\-]{0,63}/[A-Za-z0-9_.:\-]{1,96}$")


def panel_id(value: Any) -> str:
    """Return *value* when it names a panel as ``AREA/PANEL``, or refuse it."""
    name = str(value)
    if not _PANEL.match(name):
        raise PrefsError(f"layout.views: {name!r} is not a panel; write AREA/PANEL")
    return name


def _view(name: str, entry: Any) -> dict[str, Any]:
    if not isinstance(entry, Mapping):
        raise PrefsError(f"layout.views.{name} must be an object")
    unknown = sorted(set(entry) - set(VIEW_KEYS))
    if unknown:
        known = ", ".join(VIEW_KEYS)
        raise PrefsError(f"layout.views.{name}: unknown key(s) {', '.join(unknown)}; use {known}")
    highlight = entry.get("highlight", False)
    if not isinstance(highlight, bool):
        raise PrefsError(f"layout.views.{name}.highlight must be true or false")
    sort = entry.get("sort", "original")
    if sort not in SORTS:
        raise PrefsError(f"layout.views.{name}.sort must be one of: {', '.join(SORTS)}")
    return {"highlight": highlight, "sort": sort}


def validate_views(value: Any) -> dict[str, dict[str, Any]]:
    """Return the clean ``views``; a panel left at the default is dropped."""
    if value in (None, {}):
        return {}
    if not isinstance(value, Mapping) or len(value) > MAX_VIEWS:
        raise PrefsError(f"layout.views must be an object of at most {MAX_VIEWS} panels")
    clean = {panel_id(name): entry for name, entry in value.items()}
    clean = {name: _view(name, entry) for name, entry in clean.items()}
    return {name: view for name, view in clean.items() if view != _view(name, {})}


def validate_layout_views(value: Any) -> dict[str, Any]:
    """Validate the whole ``layout`` section: the window shape and the per-panel views."""
    if not isinstance(value, Mapping) or "views" not in value:
        return validate_layout(value)
    clean = validate_layout({key: item for key, item in value.items() if key != "views"})
    views = validate_views(value["views"])
    if views:
        clean["views"] = views
    return clean
