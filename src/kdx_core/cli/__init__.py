"""Thin CLI client over the headless chassis (argparse in Phase 1, rich wizard later)."""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .commands import core_commands
    from .entry import build_root_parser, main
    from .render import print_key_values, print_table, write_line
    from .surface import ArgparseSurface

# Loaded on first use, so importing the package costs only what is asked for.
_LAZY = {
    "ArgparseSurface": (".surface", "ArgparseSurface"),
    "build_root_parser": (".entry", "build_root_parser"),
    "core_commands": (".commands", "core_commands"),
    "main": (".entry", "main"),
    "print_key_values": (".render", "print_key_values"),
    "print_table": (".render", "print_table"),
    "write_line": (".render", "write_line"),
}


def __getattr__(name: str) -> Any:
    if name not in _LAZY:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module, original = _LAZY[name]
    value = getattr(import_module(module, __name__), original)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted({*globals(), *_LAZY})


__all__ = [
    "ArgparseSurface",
    "build_root_parser",
    "core_commands",
    "main",
    "print_key_values",
    "print_table",
    "write_line",
]
