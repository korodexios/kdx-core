"""Form fields as the manifest carries them: how one argument of a command is drawn for people.

``[ui.panels.fields.<argument>]`` (a form panel) and ``fields`` of a table's row action are
tables named after the command's argument (its ``dest``). Every key is optional::

    kind          text | textarea | number | slider | select | password
    rows          height of a textarea (1..20)
    label         what a person reads instead of the flag (translated with the module's domain)
    hidden        true: the argument is folded under "Technical details"; the form still asks
                  for it when the command requires it, and the terminal line still shows it
    choices_from  a control-plane route that fills a select, with
    path, value, text   where the list is, the key of each item's value and of its option text
                  (text is required: label is only the field's caption)

The ``--json`` argument (``as_json``) is folded in every form unless the panel says
``hidden = false``. Nothing here is code: the shell decides how the fold looks.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from .ui_actions import secret_name_ok

FIELD_KINDS = ("text", "textarea", "number", "slider", "select", "password")
FIELD_KEYS = ("kind", "rows", "label", "hidden", "choices_from", "path", "value", "text")
MAX_FIELDS = 32
ROUTE_PREFIX = "/api/v1/"
_IDENT = re.compile(r"^[a-z][a-z0-9_-]{0,47}$")
_PATH = re.compile(r"^[A-Za-z0-9_.\-]{0,128}$")
_ROUTE = re.compile(r"^/[A-Za-z0-9_\-./?=&]*$")


def field_problem(name: str, kind: str) -> str:
    """Return what is wrong with a form field of *kind* named *name*, or '' when it is fine."""
    if kind and kind not in FIELD_KINDS:
        return f"field {name!r}: kind {kind!r} is not one of {', '.join(FIELD_KINDS)}"
    if kind == "password" and not secret_name_ok(name):
        return f"field {name!r}: a password field needs a secret-looking name like 'password'"
    return ""


def _rows(value: Any) -> int:
    try:
        return min(20, max(1, int(value)))
    except (TypeError, ValueError):
        return 4


def _choices(name: str, spec: Mapping[str, Any], build: Any, ident: str) -> dict[str, str] | None:
    """The ``choices_from`` keys of one field, or None (with an issue) when the route is wrong."""
    source = str(spec.get("choices_from") or "")
    parts = [str(spec.get(key) or "") for key in ("path", "value", "text")]
    if (
        not source.startswith(ROUTE_PREFIX)
        or ".." in source
        or "//" in source
        or not _ROUTE.match(source)
        or not all(_PATH.match(part) for part in parts)
    ):
        build.issue(f"field {name!r}: choices_from must be under {ROUTE_PREFIX}", ident)
        return None
    if not parts[2]:  # since 0.12.0 label is the field's caption, not the option text
        build.issue(
            f"field {name!r}: choices_from needs text = <column> for the option text "
            "(label is the field's caption)",
            ident,
        )
    keys = dict(zip(("path", "value", "text"), parts, strict=True))
    return {"choices_from": source, **keys}


def _one(name: str, spec: Mapping[str, Any], build: Any, ident: str) -> dict[str, Any] | None:
    from .ui_extras import unknown_keys  # late: ui_extras imports ui_cells

    unknown_keys(spec, FIELD_KEYS, "field", build, ident)
    kind = str(spec.get("kind") or "")
    if problem := field_problem(name, kind):
        build.issue(problem, ident)
        return None
    field: dict[str, Any] = {"kind": kind} if kind else {}
    if spec.get("choices_from"):
        choices = _choices(name, spec, build, ident)
        if choices is None:
            return None
        field.update(choices)
        field.setdefault("kind", "select")
    if spec.get("rows") is not None:
        field["rows"] = _rows(spec["rows"])
    if spec.get("hidden") is not None:
        if isinstance(spec["hidden"], bool):
            field["hidden"] = spec["hidden"]
        else:
            build.issue(f"field {name!r}: hidden must be true or false", ident)
    if label := build.say(spec.get("label")):
        field["label"] = label
    return field


def fields(raw: Any, build: Any, ident: str) -> dict[str, dict[str, Any]]:
    """Validate a table of fields named after command arguments; bad ones are reported, dropped."""
    if not isinstance(raw, Mapping):
        return {}
    found: dict[str, dict[str, Any]] = {}
    for dest, spec in list(raw.items())[:MAX_FIELDS]:
        name = str(dest)
        if not _IDENT.match(name) or not isinstance(spec, Mapping):
            build.issue(f"field {name!r} must be a table named after a command argument", ident)
            continue
        field = _one(name, spec, build, ident)
        if field:
            found[name] = field
    return found
