"""The ``reader`` panel: a list beside the whole text, for what a person reads and answers.

Notes, proposals, messages, translated pages: a table shows them badly, because the text lands in
a narrow column and the answer is out of sight. A reader has a narrow list, the chosen item with
room to read, and its buttons in a bar that stays in sight. A module only declares it::

    [[ui.panels]]
    id = "review"
    type = "reader"
    source = "/api/v1/desk/notes"                 # items_payload([item(...), ...])
    detail = { source = "/api/v1/desk/note?id={id}" }   # document("# Text")
    empty = "Nothing waits for you"
    [[ui.panels.actions]]
    id = "approve"
    label = "Approve"
    command = "desk decide"
    args = { id = "{id}", answer = "yes" }
    confirm = true
    ask = "Write it to the wiki?"
    done = "The note is in the wiki."

Routes that answer in another shape say so: ``path`` is the key of the list (``items``), ``item``
names the columns (``{ key, title, note, by, at, state, states }``), and ``detail`` takes ``path``
and ``kind`` (``markdown`` or ``text``). The first action that is not ``danger`` is the screen's
one coloured button; a ``danger`` one stands apart and always asks. The shell draws Markdown from
DOM nodes: no HTML of the text, no pictures from outside, only ``http(s)`` links. A link to another
item works when ``document(..., links={"seal.md": "desk/library/7"})`` names it.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

from .ui_states import STATES, state_fields

DEFAULT_PATH = "items"
COLUMNS = {
    "key": "id",
    "title": "title",
    "note": "note",
    "by": "by",
    "at": "at",
    "state": "state",
}
"""What the list shows of an item, and the column each is read from unless ``item`` says other."""
KINDS = ("markdown", "text")
MAX_ITEMS = 2000
MAX_KEY = 200
MAX_LINE = 300
MAX_TEXT = 2_000_000
MAX_LINKS = 5000
_SCREEN = re.compile(r"^[a-z][a-z0-9_-]{0,63}/[a-z][a-z0-9_-]{0,63}(/.+)?$")
COLUMN = re.compile(r"^[A-Za-z0-9_.\-]{1,128}$")


class ReaderError(ValueError):
    """A part of the answer was not acceptable; the message says which one and why."""


def _line(value: Any, what: str) -> str:
    text = str(value).strip()
    if not text or len(text) > MAX_LINE or any(ord(ch) < 32 for ch in text):
        raise ReaderError(f"{what} must be one line of 1-{MAX_LINE} characters")
    return text


def _key(value: Any) -> str:
    key = str(value if value is not None else "").strip()
    if not key or len(key) > MAX_KEY or any(ord(ch) < 32 for ch in key):
        raise ReaderError(f"an item needs an id of 1-{MAX_KEY} characters")
    return key


def item(key: str | int, title: str, *, state: str = "", **columns: Any) -> dict[str, Any]:
    """Return one row of the list.

    *columns* are ``note`` (a line or two), ``by`` (whose it is), ``at`` (epoch seconds or an ISO
    text) and any other an action's ``args`` or ``when`` reads; an empty one is left out.
    """
    ident = _key(key)
    if state and state not in STATES:
        raise ReaderError(f"item {ident!r}: state {state!r} is not one of {', '.join(STATES)}")
    named = _line(title, f"item {ident!r}: the title")
    shown = {**columns, "state": state}
    return {
        "id": ident,
        "title": named,
        **{name: value for name, value in shown.items() if value not in ("", None)},
    }


def items_payload(items: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Return ``{"items": [...]}``: every id once, at most :data:`MAX_ITEMS`."""
    rows = [dict(row) for row in items]
    if len(rows) > MAX_ITEMS:
        raise ReaderError(f"a reader lists at most {MAX_ITEMS} items, not {len(rows)}")
    seen: set[str] = set()
    for row in rows:
        key = _key(row.get("id"))
        if key in seen:
            raise ReaderError(f"two items have the id {key!r}")
        seen.add(key)
    return {DEFAULT_PATH: rows}


def _links(links: Mapping[str, str]) -> dict[str, str]:
    """Return *links* checked: each leads to a screen of this console and nowhere else."""
    if len(links) > MAX_LINKS:
        raise ReaderError(f"a text has at most {MAX_LINKS} links of its own, not {len(links)}")
    found = {_line(name, "the address of a link"): str(target) for name, target in links.items()}
    for name, target in found.items():
        if len(target) > MAX_LINE or not _SCREEN.match(target):
            raise ReaderError(f"link {name!r}: {target!r} is not area/panel or area/panel/item")
    return found


def document(
    text: str,
    *,
    kind: str = "markdown",
    warning: str = "",
    title: str = "",
    links: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Return the text of one item; *warning* stands above it, before a person decides.

    *title* names an item that is opened by its address and is not in the list (``search``).
    *links* says which address in the Markdown is which screen: ``{"seal.md": "desk/library/7"}``
    makes ``[seal](seal.md)`` open that item, ``{"Seal": ...}`` does it for ``[[Seal]]``. Any other
    address stays words.
    """
    if kind not in KINDS:
        raise ReaderError(f"kind {kind!r} is not one of {', '.join(KINDS)}")
    if len(text) > MAX_TEXT:
        raise ReaderError(f"the text has {len(text)} characters; the limit is {MAX_TEXT}")
    found: dict[str, Any] = {"text": text, "kind": kind}
    if warning:
        found["warning"] = _line(warning, "the warning")
    if title:
        found["title"] = _line(title, "the title")
    if links:
        found["links"] = _links(links)
    return found


# -- the declaration ---------------------------------------------------------------------


def _columns(raw: Any, build: Any, ident: str) -> dict[str, Any]:
    from .ui_extras import unknown_keys  # late: ui_extras imports ui_states too

    columns: dict[str, Any] = dict(COLUMNS)
    if raw is None:
        return columns
    if not isinstance(raw, Mapping):
        build.issue("item must be a table: { title = ..., note = ..., by = ..., at = ... }", ident)
        return columns
    unknown_keys(raw, (*COLUMNS, "states"), "item", build, ident)
    for name in COLUMNS:
        column = str(raw.get(name) or columns[name])
        if COLUMN.match(column):
            columns[name] = column
        else:
            build.issue(f"item.{name} {column!r} is not a column name", ident)
    columns.update(state_fields(raw.get("states"), build, ident))
    return columns


def _detail(raw: Any, build: Any, ident: str) -> dict[str, Any] | None:
    from . import ui_manifest  # late: ui_manifest imports this module

    if raw is None:
        build.issue("a reader needs detail: { source = the route of one item's text }", ident)
        return None
    detail = ui_manifest._detail(raw, build, ident)
    if detail is None:
        return None
    kind = str(raw.get("kind") or KINDS[0])
    if kind not in KINDS:
        build.issue(f"detail kind {kind!r} is not one of {', '.join(KINDS)}", ident)
        kind = KINDS[1]
    return {"source": detail["source"], "path": detail["path"], "kind": kind}


def _said(action: Mapping[str, Any], name: str, build: Any, ident: str) -> dict[str, Any]:
    """Return ``ask`` and ``done`` in the reader's language.

    ``done`` is one sentence, or a table: one for each result code by its name
    (``CliCommand.outcome_codes``), ``SUCCESS`` for a plain end.
    """
    said: dict[str, Any] = {key: build.say(action[key]) for key in ("ask",) if action.get(key)}
    done = action.get("done")
    if isinstance(done, Mapping):
        said["done"] = {}
        for code, text in done.items():
            if isinstance(text, str) and text.strip():
                said["done"][str(code)] = build.say(text)
            else:
                build.issue(f"action {name!r}: done.{code} must be a sentence", ident)
    elif done:
        said["done"] = build.say(done)
    return said


def _actions(raw: Any, build: Any, ident: str) -> list[dict[str, Any]]:
    from . import ui_manifest  # late: ui_manifest imports this module

    words: dict[str, dict[str, Any]] = {}
    plain: list[Any] = []
    for action in raw if isinstance(raw, list | tuple) else ():
        if not isinstance(action, Mapping):
            plain.append(action)
            continue
        name = str(action.get("id"))
        if action.get("secret") is not None:
            build.issue(f"action {name!r}: secret is not read on a reader; use form", ident)
            continue
        words.setdefault(name, _said(action, name, build, ident))
        plain.append({key: value for key, value in action.items() if key not in ("ask", "done")})
    return [
        {**found, **words[found["id"]]} for found in ui_manifest._row_actions(plain, build, ident)
    ]


def declare(raw: Mapping[str, Any], panel: dict[str, Any], build: Any, ident: str) -> bool:
    """Validate a ``reader`` panel into *panel*; False (with an issue) when it is unusable."""
    from . import ui_manifest  # late: ui_manifest imports this module

    if not ui_manifest._source({"path": DEFAULT_PATH, **raw}, panel, build, ident):
        return False
    detail = _detail(raw.get("detail"), build, ident)
    if detail is None:
        return False
    panel["item"] = _columns(raw.get("item"), build, ident)
    panel["detail"] = detail
    panel["empty"] = ""
    empty = raw.get("empty")
    if isinstance(empty, str) and len(empty) <= MAX_LINE:
        panel["empty"] = build.say(empty)
    elif empty is not None:
        build.issue(f"empty must be one sentence of at most {MAX_LINE} characters", ident)
    if actions := _actions(raw.get("actions"), build, ident):
        panel["actions"] = actions
    return True


__all__ = ["ReaderError", "document", "item", "items_payload"]
