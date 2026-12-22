"""What a panel says about its rows: their state, a count per state, and technical fields.

Declared on a ``table`` panel (``technical`` and ``show`` also on ``keyvalue`` and on a table's
``detail``)::

    status = { column = "state", map = { pending = "waiting" }, since = "created" }
    counts = "/api/v1/library/loans/counts"   # answers {"<state>": <int>, ...}
    technical = ["checksum", "*_key"]         # names or globs, folded under "Technical details"
    show = ["owner_id"]                       # names or globs that stay visible

``status.column`` names the column that holds a row's state (the six words of
:mod:`.ui_states`, after ``map``); the optional ``since`` names a column with a time. Fields
matching :data:`TECHNICAL_PATTERNS` are technical unless ``show`` lists them. The manifest
only carries the declaration; the shell draws it.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from .ui_states import RANGE_KEY, states_map

TECHNICAL_PATTERNS: tuple[str, ...] = (
    "hash",
    "*_hash",
    "etag",
    "rev",
    "revision",
    "id",
    "*_id",
    "sha*",
)
"""Field names (fnmatch style) a detail view folds away unless a declaration shows them."""
MAX_FIELD_PATTERNS = 32
_PATTERN = re.compile(r"^[A-Za-z0-9_.\-*?]{1,64}$")
_STATUS_KEYS = ("column", "map", "since")


def status_parts(raw: Mapping[str, Any], panel: dict[str, Any], build: Any, ident: str) -> None:
    """Add the validated ``status``, ``counts``, ``technical`` and ``show`` of *raw* to *panel*."""
    kind = panel.get("type")
    if "status" in raw:
        status = _status(raw["status"], panel, build, ident) if kind == "table" else None
        if kind != "table":
            build.issue(f"status is read on a table panel, not on {kind!r}", ident)
        if status:
            panel["status"] = status
    if "counts" in raw:
        from .ui_manifest import _route_or_issue  # late: ui_manifest imports this module

        counts = _route_or_issue(raw["counts"], "counts", build, ident)
        if counts:
            panel["counts"] = counts
    if kind in ("table", "keyvalue"):
        panel.update(_fields(raw, build, ident))
        detail = raw.get("detail")
        if isinstance(detail, Mapping) and isinstance(panel.get("detail"), dict):
            panel["detail"].update(_fields(detail, build, ident))
    elif "technical" in raw or "show" in raw:
        build.issue(f"technical and show are read on table and keyvalue, not on {kind!r}", ident)


def _status(raw: Any, panel: dict[str, Any], build: Any, ident: str) -> dict[str, Any] | None:
    if not isinstance(raw, Mapping):
        build.issue("status must be a table: { column = ..., map = { ... }, since = ... }", ident)
        return None
    from .ui_extras import unknown_keys  # late: ui_extras imports ui_states too

    unknown_keys(raw, _STATUS_KEYS, "status", build, ident)
    columns = [str(column["key"]) for column in panel.get("columns", ())]
    result: dict[str, Any] = {}
    for key in ("column", "since"):
        name = str(raw.get(key) or "")
        if name and name not in columns:
            known = ", ".join(columns)
            build.issue(f"status.{key} {name!r} is not a column; columns: {known}", ident)
        elif name:
            result[key] = name
    if "column" not in result:
        build.issue("status needs 'column': the column that holds a row's state", ident)
        return None
    given = raw.get("map")
    if isinstance(given, Mapping):
        for word in given:
            if RANGE_KEY.match(str(word)):
                build.issue(
                    f"status.map takes exact values, not {str(word)!r}; "
                    "ranges work on cards and chip columns",
                    ident,
                )
    found = states_map(given, build, ident)
    if found:
        result["map"] = found
    return result


def _fields(raw: Mapping[str, Any], build: Any, ident: str) -> dict[str, list[str]]:
    """Return the ``technical`` and ``show`` lists of *raw* that are declared and valid."""
    lists = {key: _names(raw.get(key), key, build, ident) for key in ("technical", "show")}
    for both in sorted(set(lists["technical"]) & set(lists["show"])):
        build.issue(f"{both!r} is in both technical and show; keep it in one", ident)
    return {key: names for key, names in lists.items() if names}


def _names(raw: Any, key: str, build: Any, ident: str) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str) or not isinstance(raw, list | tuple):
        build.issue(f"{key} must be a list of field names or patterns", ident)
        return []
    names: list[str] = []
    for item in raw[:MAX_FIELD_PATTERNS]:
        text = str(item)
        if not _PATTERN.match(text):
            build.issue(f"{key}: {text!r} is not a field name or pattern like '*_key'", ident)
        elif text not in names:
            names.append(text)
    return names
