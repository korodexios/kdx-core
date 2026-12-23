"""Change settings inside YAML text and leave the rest of it as a person wrote it.

PyYAML has no model of comments: loading a file and dumping it again loses them. Its nodes
know where they start and end in the text, though, so for the common shape (nested block
mappings) only the lines of a key have to change. Whatever is not that shape is not guessed
at: :func:`edit_text` returns None and the caller writes the file anew.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

import yaml

_COMMENT = re.compile(r"(?m)(?:^|\s)#.*$")


class _NotSimple(Exception):
    """The text has a shape this module leaves to a full rewrite."""


def comments(text: str) -> list[str]:
    """Return what looks like comments in *text*."""
    return [found.strip() for found in _COMMENT.findall(text)]


def same(one: Any, other: Any) -> bool:
    """Return True when two loaded values are equal in type too (1 is not true)."""
    if type(one) is not type(other):
        return False
    if isinstance(one, dict):
        return one.keys() == other.keys() and all(same(one[key], other[key]) for key in one)
    if isinstance(one, list):
        return len(one) == len(other) and all(map(same, one, other))
    return bool(one == other)


def edit_text(text: str, sets: Mapping[str, Any], unsets: Iterable[str]) -> str | None:
    """Return *text* with the dotted keys changed, or None when it has to be written anew.

    The caller loads the result and compares it: this function promises to try, not to be right.
    """
    try:
        for key, value in sets.items():
            text = _set(text, key.split("."), value)
        for key in unsets:
            text = _remove(text, key.split("."))
    except (_NotSimple, yaml.YAMLError, RecursionError):
        return None
    return text


def _root(text: str) -> yaml.Node | None:
    root: yaml.Node | None = yaml.compose(text, Loader=yaml.SafeLoader)
    return root


def _entry(node: yaml.Node, name: str) -> tuple[yaml.Node, yaml.Node] | None:
    """Return the key and value nodes of *name* in the block mapping *node*."""
    if not isinstance(node, yaml.MappingNode) or node.flow_style:
        raise _NotSimple
    for key, value in node.value:
        if isinstance(key, yaml.ScalarNode) and key.value == name:
            return key, value
    return None


def _end(node: yaml.Node) -> int:
    """Return where *node* really ends; a block collection claims the comments after it too."""
    if isinstance(node, yaml.CollectionNode) and not node.flow_style and node.value:
        last = node.value[-1]
        return _end(last[1] if isinstance(last, tuple) else last)
    return int(node.end_mark.index)


def _line_end(text: str, index: int) -> int:
    """Return the start of the line after *index* (a block scalar already ends there)."""
    if index and text[index - 1] == "\n":
        return index
    found = text.find("\n", index)
    return len(text) if found < 0 else found + 1


def _block(parts: list[str], value: Any, column: int) -> str:
    for part in reversed(parts):
        value = {part: value}
    dumped = yaml.safe_dump(value, sort_keys=False, allow_unicode=True)
    return "".join(" " * column + line for line in dumped.splitlines(keepends=True))


def _inline(value: Any) -> str:
    """Return *value* on one line, as it may stand after ``key: ``."""
    dumped = yaml.safe_dump(
        [value], default_flow_style=True, allow_unicode=True, width=float("inf")
    )
    return str(dumped).strip()[1:-1]


def _set(text: str, parts: list[str], value: Any) -> str:
    node = _root(text)
    if node is None:  # nothing but comments
        return text + ("\n" if text and not text.endswith("\n") else "") + _block(parts, value, 0)
    for at, name in enumerate(parts):
        entry = _entry(node, name)
        if entry is None:
            return _insert(text, node, parts[at:], value)
        if at == len(parts) - 1:
            return _replace(text, *entry, value)
        node = entry[1]
    raise _NotSimple


def _insert(text: str, node: yaml.Node, parts: list[str], value: Any) -> str:
    """Add an entry after the last one of the block mapping *node*."""
    at = _line_end(text, _end(node))
    before = text[:at] if text[:at].endswith("\n") else text[:at] + "\n"
    return before + _block(parts, value, node.value[0][0].start_mark.column) + text[at:]


def _replace(text: str, key: yaml.Node, old: yaml.Node, value: Any) -> str:
    start, end = old.start_mark.index, _end(old)
    if old.start_mark.line == key.start_mark.line and "\n" not in text[start:end]:
        gap = " " if text[start - 1] == ":" else ""
        return text[:start] + gap + _inline(value) + text[end:]
    start = key.start_mark.index
    if _COMMENT.search(text[start:end]):
        raise _NotSimple
    entry = _block([str(key.value)], value, key.start_mark.column).lstrip(" ")
    return text[:start] + (entry if text[end - 1] == "\n" else entry.rstrip("\n")) + text[end:]


def _remove(text: str, parts: list[str]) -> str:
    """Take out the lines of an entry, and of the tables it leaves empty."""
    node = _root(text)
    doomed: tuple[yaml.Node, yaml.Node] | None = None
    for name in parts:
        entry = None if node is None else _entry(node, name)
        if node is None or entry is None:
            return text  # not here
        if doomed is None or len(node.value) > 1:
            doomed = entry
        node = entry[1]
    if doomed is None:
        return text
    first = doomed[0].start_mark.index - doomed[0].start_mark.column
    last = _line_end(text, _end(doomed[1]))
    lines = text[first:last]
    if lines[: doomed[0].start_mark.column].strip():
        raise _NotSimple
    kept = [line for line in lines.splitlines(keepends=True)[1:] if line.lstrip().startswith("#")]
    return text[:first] + "".join(kept) + text[last:]


__all__ = ["comments", "edit_text", "same"]
