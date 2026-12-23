"""The ``search`` panel: one field, and results with the passage that matches.

It is a reader (:mod:`.ui_reader`) whose list is the answer to a question, so a result opens beside
the list, has an address and may have ``actions``. A module only declares it::

    [[ui.panels]]
    id = "find"
    type = "search"
    source = "/api/v1/shop/find"                        # asked with ?q=<what the person wrote>
    detail = { source = "/api/v1/shop/page?id={id}" }   # document("# Text", title="Title")
    empty = "Write what you look for"

A module that holds its texts answers with :func:`find_in`: it ignores case and accents and wants
every word. One with an index of its own answers ``items_payload`` with the passage in ``note``.
``title`` in ``document()`` names a page opened by its address, when nothing was asked yet.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from typing import Any

from .ui_reader import MAX_LINE, item, items_payload

MAX_RESULTS = 50
MAX_WORDS = 12
AROUND = 70
"""Characters shown on each side of a match."""
_ACCENTS = re.compile("[\u0300-\u036f]+")
_MARKS = re.compile(r"[#*_`>|~\s]+")
_OWN = ("id", "title", "text", "note")


def fold(text: str) -> str:
    """Return *text* as it is compared: no case, no accents."""
    if text.isascii():
        return text.lower()
    return _ACCENTS.sub("", unicodedata.normalize("NFD", text)).casefold()


def words_of(question: str) -> list[str]:
    """Return the words a result must have, at most :data:`MAX_WORDS`."""
    return fold(question).split()[:MAX_WORDS]


def _place(text: str, words: Iterable[str]) -> int:
    """Where the first of *words* starts in *text* itself, or -1."""
    folded = fold(text)
    starts = [at for at in (folded.find(word) for word in words) if at >= 0]
    if not starts:
        return -1
    wanted, passed = min(starts), 0
    for index, letter in enumerate(text):  # one letter may fold to two, or to none
        passed += len(fold(letter))
        if passed > wanted:
            return index
    return -1


def passage(text: str, question: str) -> str:
    """Return one line of *text* around the first match, without the marks of Markdown."""
    line = _MARKS.sub(" ", text).strip()
    start = max(0, _place(line, words_of(question)) - AROUND)
    if start:
        start = line.find(" ", start) + 1 or start
    end = min(len(line), start + 2 * AROUND + 30)
    if end < len(line):
        end = max(line.rfind(" ", start, end), start + AROUND)
    return f"{'…' if start else ''}{line[start:end].strip()}{'…' if end < len(line) else ''}"


def find_in(
    question: str, pages: Iterable[Mapping[str, Any]], *, limit: int = MAX_RESULTS
) -> dict[str, Any]:
    """Return the *pages* that hold every word of *question*, those with it in the title first.

    A page is ``{"id", "title", "text"}`` and any column a row shows (``by``, ``at``, ``state``).
    """
    words = words_of(question)
    if not words:
        return items_payload([])
    ranked: list[tuple[int, int, Mapping[str, Any]]] = []
    for order, page in enumerate(pages):
        title = fold(str(page["title"]))
        missing = [word for word in words if word not in title]
        text = fold(str(page.get("text", ""))) if missing else ""
        if all(word in text for word in missing):
            ranked.append((len(missing), order, page))
    ranked.sort(key=lambda found: found[:2])
    return items_payload(
        item(
            page["id"],
            str(page["title"]),
            note=passage(str(page.get("text", "")), question)[:MAX_LINE],
            **{name: value for name, value in page.items() if name not in _OWN},
        )
        for _, _, page in ranked[: max(1, limit)]
    )


__all__ = ["find_in", "fold", "passage"]
