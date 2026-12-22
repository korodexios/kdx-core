#!/usr/bin/env python3
"""Write the tables of docs/CLI_REFERENCE.md that list every command and every core setting.

    uv run python scripts/reference_tables.py [--check]

The tables sit between HTML comments and come from the real parser and the real defaults, so a
new flag or key is in the reference as soon as this script ran. --check writes nothing and exits
1 when a table is out of date; tests/test_reference_tables.py does the same.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from unittest import mock

REFERENCE = Path(__file__).resolve().parents[1] / "docs" / "CLI_REFERENCE.md"


def _parser() -> argparse.ArgumentParser:
    """Return the parser the CLI builds for itself, the built-in modules' commands included."""
    from kdx_core.cli.entry import main as kdx

    caught: list[argparse.ArgumentParser] = []

    def catch(self: argparse.ArgumentParser, *_args: object, **_kwargs: object) -> None:
        caught.append(self)
        raise SystemExit(0)

    quiet = contextlib.redirect_stderr(io.StringIO())
    hook = mock.patch.object(argparse.ArgumentParser, "parse_args", catch)
    with hook, quiet, contextlib.suppress(SystemExit):
        kdx(["--no-log-file", "--locale", "en", "version"])
    return caught[0]


def _walk(
    parser: argparse.ArgumentParser, path: tuple[str, ...], shared: frozenset[str]
) -> Iterator[tuple[str, str]]:
    words: list[str] = []
    below: dict[str, argparse.ArgumentParser] = {}
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            below = dict(action.choices)
        elif action.help == argparse.SUPPRESS or shared & set(action.option_strings):
            continue
        elif action.option_strings:
            words.append(" / ".join(f"`{flag}`" for flag in action.option_strings))
        else:
            words.append(f"`{action.metavar or action.dest}`".upper())
    if not below:
        yield " ".join(path), ", ".join(words) or "-"
    for name, child in below.items():
        yield from _walk(child, (*path, name), shared)


def commands_table() -> str:
    parser = _parser()
    shared = frozenset(flag for action in parser._actions for flag in action.option_strings)
    rows = [f"| `kdx {name}` | {words} |" for name, words in _walk(parser, (), shared)]
    return "\n".join(["| Command | Its own arguments and flags |", "| --- | --- |", *rows])


def settings_table() -> str:
    from kdx_core.config.defaults import CORE_DEFAULTS

    rows = [f"| `{key}` | `{json.dumps(value)}` |" for key, value in sorted(CORE_DEFAULTS.items())]
    return "\n".join(["| Key | Default |", "| --- | --- |", *rows])


def with_tables(text: str) -> str:
    """Return *text* with every marked table replaced by its present contents."""
    for name, table in (("commands", commands_table()), ("settings", settings_table())):
        begin, end = f"<!-- {name}:begin -->", f"<!-- {name}:end -->"
        pattern = re.compile(re.escape(begin) + ".*?" + re.escape(end), re.S)
        if not pattern.search(text):
            raise SystemExit(f"[!] {REFERENCE.name} has no {begin} ... {end}")
        text = pattern.sub(lambda _found, new=f"{begin}\n{table}\n{end}": new, text)
    return text


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--check", action="store_true", help="only say whether they are current")
    args = parser.parse_args(argv)
    now = REFERENCE.read_text(encoding="utf-8")
    new = with_tables(now)
    if now == new:
        print(f"[✓] {REFERENCE.name} is up to date")
        return 0
    if args.check:
        print(f"[!] {REFERENCE.name} is out of date: uv run python scripts/reference_tables.py")
        return 1
    REFERENCE.write_text(new, encoding="utf-8")
    print(f"[✓] {REFERENCE.name} written")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
