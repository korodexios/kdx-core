"""Environment aliases: a legacy variable name that feeds a canonical chassis key."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..constants import ENV_PREFIX, ENV_PREFIX_ALIASES
from .loaders import normalize_alias_mapping

ALIAS_KEY: str = "core.env.aliases"
"""The chassis key that maps a legacy environment name to a canonical dotted key."""


def alias_entries(layer: Mapping[str, Any] | None) -> dict[str, str]:
    """Return the aliases one configuration layer declares, in either shape.

    A layer carries the mapping under the exact key `core.env.aliases` or under
    the flattened leaves `core.env.aliases.NAME` that a YAML mapping becomes on
    its way through `load_config_file`. Leaves win inside one layer, because an
    empty mapping default flattens away to nothing at all.
    """
    if not isinstance(layer, Mapping):
        return {}
    declared = layer.get(ALIAS_KEY)
    merged = normalize_alias_mapping(declared) if declared is not None else {}
    head = f"{ALIAS_KEY}."
    for key, value in layer.items():
        name = str(key)
        if not name.startswith(head):
            continue
        name = name[len(head) :]
        if not name or "." in name:
            continue
        merged.update(normalize_alias_mapping({name: value}))
    return merged


def _alias_variables(prefix: str | None = None) -> tuple[str, ...]:
    """Return the environment variables that may declare aliases, lowest first."""
    tokens = list(ENV_PREFIX_ALIASES)
    resolved = str(prefix or ENV_PREFIX).strip().upper()
    if resolved and resolved not in tokens:
        tokens.append(resolved)
    return tuple(f"{token}_CORE__ENV__ALIASES" for token in tokens)


def aliases_from(
    cli_values: Mapping[str, Any] | None,
    local_values: Mapping[str, Any],
    file_values: Mapping[str, Any],
    environ: Mapping[str, str] | None = None,
    prefix: str | None = None,
) -> dict[str, str]:
    """Merge declared environment aliases, highest precedence last.

    `core.env.aliases` maps a legacy variable name to the canonical chassis key it
    feeds, so a project migrating to the chassis keeps exporting `LEGACY_TOKEN`
    while the chassis reads `core.ipc.token`, with provenance naming the variable
    that actually carried the value. Both shapes are read here: the mapping a
    project writes in `kdx.yml` (which the loader flattens to leaves) and the
    `NAME=key` list an operator exports as `<PREFIX>_CORE__ENV__ALIASES`.
    """
    merged: dict[str, str] = {}
    if environ is not None:
        for variable in _alias_variables(prefix):
            raw = str(environ.get(variable, "")).strip()
            if raw:
                merged.update(normalize_alias_mapping(raw))
    for layer in (file_values, local_values, cli_values):
        merged.update(alias_entries(layer))
    return merged
