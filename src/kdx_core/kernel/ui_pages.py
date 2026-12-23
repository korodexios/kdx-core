"""The ``pages`` panel: pages in a structure, with the path above the text and the way on below it.

A handbook, a wiki, the documents of a project. It is a reader (:mod:`.ui_reader`) whose items
name the page they belong under, so the text, its Markdown, its address and the two screens of a
phone are the same. A module only declares it::

    [[ui.panels]]
    id = "handbook"
    type = "pages"
    source = "/api/v1/shop/pages"                       # pages_payload([page(...), ...])
    detail = { source = "/api/v1/shop/page?id={id}" }   # document("# Text")

The pages come in reading order; ``parent`` is the id of the page above, empty for the top. Previous
and next go through that order. ``actions`` work as in a reader and may be left out.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from . import ui_reader
from .ui_reader import ReaderError, document, item, items_payload

PARENT = "parent"


def page(key: str | int, title: str, *, parent: str | int = "", **columns: Any) -> dict[str, Any]:
    """Return one page; *parent* is the id of the page it belongs under, the rest as ``item()``."""
    return item(key, title, parent=str(parent), **columns)


def pages_payload(pages: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Return ``{"items": [...]}``: every id once, every parent there, and no page above itself."""
    found = items_payload(pages)
    above = {row["id"]: row.get(PARENT, "") for row in found["items"]}
    for key, parent in above.items():
        if parent and parent not in above:
            raise ReaderError(f"page {key!r}: there is no page {parent!r} to be under")
    settled: set[str] = {""}
    for key in above:
        way: list[str] = []
        at = key
        while at not in settled:
            if at in way:
                raise ReaderError(f"page {at!r} is under itself")
            way.append(at)
            at = above[at]
        settled.update(way)
    return found


def declare(raw: Mapping[str, Any], panel: dict[str, Any], build: Any, ident: str) -> bool:
    """Validate a ``pages`` panel into *panel*; False (with an issue) when it is unusable."""
    columns = raw.get("item")
    own = dict(columns) if isinstance(columns, Mapping) else {}
    parent = str(own.pop(PARENT, "") or PARENT)
    if isinstance(columns, Mapping):
        raw = {**raw, "item": own}
    if not ui_reader.declare(raw, panel, build, ident):
        return False
    if not ui_reader.COLUMN.match(parent):
        build.issue(f"item.parent {parent!r} is not a column name", ident)
        parent = PARENT
    panel["item"][PARENT] = parent
    return True


TYPES = {**dict.fromkeys(("reader", "search"), ui_reader.declare), "pages": declare}
"""The screens made of a list and a text; ``search`` is described in :mod:`.ui_search`."""

__all__ = ["ReaderError", "document", "page", "pages_payload"]
