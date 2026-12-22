"""A table's per-row action as the manifest carries it, including one that asks for a secret.

An action may say ``secret = "password"``: the shell then asks for a masked value before it
runs the command and sends it as that named argument in the request body, never inside the
argument list. It is not echoed, not kept in the shell's history or preferences, and not part
of the command line shown in the run card.

An action may say ``form = true``: the shell then opens the command's form under the table
instead of running it. Each argument written as ``{column}`` is filled from the row and moved
under the form's "Technical details" (a secret is never filled from a row, and an argument
whose column the row lacks stays visible and empty); a person fills only what is left.

An action may say ``when = { status = ["open", "stale"] }``: the shell draws its button only on
rows where every named column holds one of the listed values (values are compared as text, case
matters; a row that lacks a named column does not get the button). The cell stays, so the
actions column keeps its place. At most 8 columns of 16 values; a wrong shape is reported and
the key dropped, the action stays.

An action with ``form = true`` may carry ``fields = { note = { kind = "textarea", label = "Why" },
actor = { hidden = true } }``: the same per-argument tables as a form panel's (see
:mod:`.ui_fields`), so the form shows "Why" and folds ``--actor`` and ``--json`` away.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from ..config.secret_names import is_secret_key
from .ui_extras import unknown_keys

_SECRET = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_COLUMN = re.compile(r"^[A-Za-z0-9_.\-]{1,128}$")
ROW_ACTION_KEYS = (
    "id",
    "label",
    "command",
    "args",
    "confirm",
    "danger",
    "form",
    "secret",
    "when",
    "fields",
)
MAX_WHEN_COLUMNS = 8
MAX_WHEN_VALUES = 16


def secret_name_ok(name: str) -> bool:
    """True when *name* can carry a secret: an argument name the masking knows, not 'argv'."""
    return bool(_SECRET.match(name)) and name != "argv" and is_secret_key(name)


def _text(value: Any) -> str | None:
    """A scalar as the shell's String() writes it, or None for a list, table or null."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value) if isinstance(value, str | int | float) else None


def when_of(raw: Any) -> dict[str, list[str]] | None:
    """Return ``{column: [text, ...]}`` for a valid ``when``, or None when its shape is wrong."""
    if not isinstance(raw, Mapping) or not raw or len(raw) > MAX_WHEN_COLUMNS:
        return None
    result: dict[str, list[str]] = {}
    for column, values in raw.items():
        if not isinstance(column, str) or not _COLUMN.match(column):
            return None
        if not isinstance(values, list | tuple) or not values:
            return None
        texts = [_text(value) for value in values[:MAX_WHEN_VALUES]]
        if any(text is None for text in texts):
            return None
        result[column] = [str(text) for text in texts]
    return result


def _add_when(action: dict[str, Any], item: Mapping[str, Any], build: Any, ident: str) -> None:
    """Check the action's keys, and keep its ``when`` when the shape is right."""
    unknown_keys(item, ROW_ACTION_KEYS, "row action", build, ident)
    if item.get("when") is None:
        return
    when = when_of(item["when"])
    if when is None:
        message = f"row action {action['id']!r}: when must be a table of column = [values]"
        build.issue(message, ident)
    else:
        action["when"] = when


def _add_fields(action: dict[str, Any], item: Mapping[str, Any], build: Any, ident: str) -> None:
    """Keep the valid ``fields`` of a row action's form (see :mod:`.ui_fields`)."""
    from . import ui_fields  # late: ui_fields imports this module

    if item.get("fields") is None:
        return
    if shown := ui_fields.fields(item["fields"], build, ident):
        action["fields"] = shown
    elif not isinstance(item["fields"], Mapping):
        build.issue(f"row action {action['id']!r}: fields must be a table of arguments", ident)


def row_action(
    item: Mapping[str, Any], command: str, args: dict[str, Any], build: Any, ident: str
) -> dict[str, Any] | None:
    """Return the manifest view of one row action, or None (with an issue) when it is unusable."""
    action_id = str(item.get("id"))
    action: dict[str, Any] = {
        "id": action_id,
        "label": build.say(item.get("label") or action_id),
        "command": command,
        "args": args,
        "confirm": bool(item.get("confirm", False)),
        "danger": bool(item.get("danger", False)),
    }
    _add_when(action, item, build, ident)
    if item.get("form") is not None:
        if not isinstance(item["form"], bool):
            build.issue(f"row action {action_id!r}: form must be true or false", ident)
        elif item["form"]:
            action["form"] = True
    _add_fields(action, item, build, ident)
    secret = item.get("secret")
    if secret is None:
        return action
    if action.get("form"):
        build.issue(f"row action {action_id!r}: use form or secret, not both", ident)
        return None
    if not isinstance(secret, str) or not secret_name_ok(secret):
        build.issue(
            f"row action {action_id!r}: secret must name an argument like 'password' "
            "(a secret-looking name, not 'argv')",
            ident,
        )
        return None
    action["secret"] = secret
    return action
