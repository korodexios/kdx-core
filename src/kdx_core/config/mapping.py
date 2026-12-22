"""Subtrees read as mappings: per-item settings such as ``modules.leases.clients``.

A configuration file is flattened into dotted keys, so an entry name that itself contains a
dot (a PCI address, a host name) could not be rebuilt from the key text. The loader therefore
emits such keys as :class:`PathKey`, a string that remembers the path it was written with.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable, Iterable, Mapping
from typing import Any, Protocol, TypeVar

from ..constants import KEY_SEPARATOR
from ..exceptions import ConfigValueError


class PathKey(str):
    """A dotted key that remembers the path segments it was written with."""

    parts: tuple[str, ...]

    def __new__(cls, parts: Iterable[str]) -> PathKey:
        """Join *parts* into the dotted text and keep them."""
        kept = tuple(parts)
        self = super().__new__(cls, KEY_SEPARATOR.join(kept))
        self.parts = kept
        return self

    def __reduce__(self) -> tuple[Any, ...]:
        """Copy and pickle from the path, not from the text."""
        return (PathKey, (self.parts,))


class Layer(Protocol):
    """The part of a configuration layer this module reads."""

    @property
    def values(self) -> dict[str, Any]:
        """The layer's values by dotted key."""
        ...


LayerT = TypeVar("LayerT", bound=Layer)


def join_key(prefix: str | None, key: str) -> str:
    """Return *prefix*.*key*, as a PathKey when a segment holds a separator."""
    if not prefix:
        return PathKey((key,)) if KEY_SEPARATOR in key else key
    if KEY_SEPARATOR in key or isinstance(prefix, PathKey):
        return PathKey((*key_parts(prefix), key))
    return f"{prefix}{KEY_SEPARATOR}{key}"


def key_parts(key: str) -> tuple[str, ...]:
    """Return the path segments of *key*."""
    return key.parts if isinstance(key, PathKey) else tuple(key.split(KEY_SEPARATOR))


def _tail(key: str, root: str) -> tuple[str, ...]:
    """Return the segments of *key* below *root*, keeping dots inside one entry name."""
    rest, consumed = list(key_parts(key)), 0
    while rest and consumed < len(root):
        head = rest.pop(0)
        if consumed + len(head) > len(root):  # root ends inside a key written dotted
            inner = head[len(root) - consumed + 1 :]
            return (*inner.split(KEY_SEPARATOR), *rest)
        consumed += len(head) + 1
    return tuple(rest)


def _text_keys(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _text_keys(item) for key, item in value.items()}
    return copy.deepcopy(value)


def coerce_mapping(value: Any, *, key: str, source: str) -> dict[str, Any]:
    """Coerce *value* to a mapping; text must be a JSON object, nothing means empty."""
    if isinstance(value, str) and value.strip():
        try:
            value = json.loads(value)
        except ValueError:
            value = str(value)
    elif value is None or value == "":
        value = {}
    if isinstance(value, Mapping):
        return dict(_text_keys(value))
    raise ConfigValueError(
        f"{key} must be a mapping, got {type(value).__name__}",
        key=key,
        value=value,
        source=source,
        hint="Write a nested block in kdx.yml, or a JSON object in one value.",
    )


def _put(tree: dict[str, Any], parts: tuple[str, ...], value: Any) -> None:
    for part in parts[:-1]:
        child = tree.get(part)
        if not isinstance(child, dict):
            child = tree[part] = {}
        tree = child
    tree[parts[-1]] = _text_keys(value)


def read_mapping(
    layers: Iterable[Layer], key: str, is_sentinel: Callable[[str, Any], Any]
) -> dict[str, Any] | None:
    """Rebuild the subtree under *key* from every layer, or None when no layer has it.

    Leaves merge with the usual precedence, one by one. A whole mapping given as one value (a
    CLI override, a JSON object in a variable) replaces everything the layers below it said.
    A leaf without a path of its own takes the path a lower layer gave the same dotted key.
    """
    root = KEY_SEPARATOR.join(part for part in str(key).split(KEY_SEPARATOR) if part)
    head = f"{root}{KEY_SEPARATOR}"
    tree: dict[str, Any] | None = None
    known: dict[str, tuple[str, ...]] = {}
    for layer in layers:
        if root in layer.values and is_sentinel(root, layer.values[root]) is None:
            tree = coerce_mapping(layer.values[root], key=root, source="configuration")
        for name, value in layer.values.items():
            if not name.startswith(head) or is_sentinel(name, value) is not None:
                continue
            parts = _tail(name, root)
            if not isinstance(name, PathKey):
                parts = known.get(name, parts)
            known[name] = parts
            tree = {} if tree is None else tree
            _put(tree, parts, value)
    return tree


def prune_shadowed(layers: list[LayerT]) -> list[LayerT]:
    """Drop the leaves a higher layer replaced with a whole mapping (``core.*`` keys merge)."""
    heads: list[str] = []
    for layer in reversed(layers):
        for name in [n for n in layer.values if any(n.startswith(head) for head in heads)]:
            del layer.values[name]
        heads += [
            f"{name}{KEY_SEPARATOR}"
            for name, value in layer.values.items()
            if isinstance(value, Mapping) and not name.startswith("core.")
        ]
    return layers
