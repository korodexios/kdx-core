"""'kdx guide': the agent guide and the command reference of the installed version.

A project's own ``docs/AGENTS_GUIDE.md`` is short; the whole contract of the core is this
repository's ``docs/AGENTS_GUIDE.md`` and ``docs/CLI_REFERENCE.md``. The wheel carries both as
resources, so an agent reads the version that runs here, without a network. There is one copy
of each in the repository: a source checkout reads ``docs/``.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Final

from ..constants import TAG_ERROR, ExitCode
from ..kernel.cli_contract import CliArgument, CliCommand, CliRequest
from .render import plain, write_line

_PACKAGE = Path(__file__).resolve().parent.parent
GUIDES: Final[dict[str, tuple[str, str]]] = {
    "agents": ("agents-guide.md", "AGENTS_GUIDE.md"),
    "cli": ("cli-reference.md", "CLI_REFERENCE.md"),
}
"""The name on the command line: the resource in the wheel, the file in ``docs/``."""
_FENCE = re.compile(r"^\s*(?:```|~~~)")


class GuideError(ValueError):
    """The guide has no such part; the message names the parts it has."""


def guide_text(which: str = "agents") -> str:
    """Return the guide *which*: 'agents' (the contract) or 'cli' (every command)."""
    resource, document = GUIDES[which]
    for path in (_PACKAGE / "resources" / resource, _PACKAGE.parent.parent / "docs" / document):
        if path.is_file():
            return path.read_text(encoding="utf-8")
    raise GuideError(f"resource missing: {_PACKAGE / 'resources' / resource}")


def _lines(text: str) -> Iterator[tuple[str, int, str]]:
    """Yield the section, the number and the text of each line; a code block has no headings."""
    heading, fenced = "", False
    for number, line in enumerate(text.splitlines(), start=1):
        if _FENCE.match(line):
            fenced = not fenced
        elif line.startswith("## ") and not fenced:
            heading = line[3:].strip()
        yield heading, number, line


def sections(text: str) -> list[str]:
    """Return the headings of the sections, in order."""
    return list(dict.fromkeys(heading for heading, _, _ in _lines(text) if heading))


def heading_of(text: str, wanted: str) -> str:
    """Return the heading *wanted* means: its number, its words, or a part of them."""
    known, asked = sections(text), wanted.strip().casefold()
    if asked:
        found = [name for name in known if asked in (name.casefold(), name.split(".")[0])]
        found = found or [name for name in known if asked in name.casefold()]
        if len(found) == 1:
            return found[0]
        known = found or known
    raise GuideError(f"{wanted!r} is not one section; choose from: {'; '.join(known)}")


def section(text: str, wanted: str) -> str:
    """Return one section with its heading."""
    chosen = heading_of(text, wanted)
    return "\n".join(line for heading, _, line in _lines(text) if heading == chosen).rstrip("\n")


def search(text: str, needle: str) -> list[tuple[str, int, str]]:
    """Return the section, line number and text of each line with *needle*, in any case."""
    wanted = needle.casefold()
    return [
        (heading, number, line)
        for heading, number, line in _lines(text)
        if wanted and wanted in line.casefold()
    ]


def guide_command() -> CliCommand:
    """Return the 'kdx guide' command."""
    return CliCommand(
        name="guide",
        help="Print the core's guide for AI agents, or its command reference (cli).",
        group="core",
        handler=_guide,
        remote=False,
        args=(
            CliArgument(
                ("which",),
                nargs="?",
                choices=tuple(GUIDES),
                default="agents",
                help="agents: the contract of the core; cli: every command and setting.",
            ),
            CliArgument(
                ("--section",),
                dest="section",
                metavar="N",
                help="Only this section: its number, or words of its heading.",
            ),
            CliArgument(
                ("--search",),
                dest="search",
                metavar="TEXT",
                help="Only the lines with TEXT, below their sections.",
            ),
            CliArgument(
                ("--contents",),
                dest="contents",
                action="store_true",
                help="Only the headings of the sections.",
            ),
        ),
    )


def _found(text: str, needle: str, wanted: str) -> list[str]:
    """Return the lines of a search, each section named once above its hits."""
    hits = search(text, needle)
    if wanted:
        chosen = heading_of(text, wanted)
        hits = [hit for hit in hits if hit[0] == chosen]
    if not hits:
        raise GuideError(f"no line has {needle!r}")
    shown: list[str] = []
    last = None
    for heading, number, line in hits:
        if heading != last:
            shown.append(f"## {heading}" if heading else "#")
            last = heading
        shown.append(f"{number}: {line.strip()}")
    return shown


def _guide(request: CliRequest) -> int:
    wanted, needle = str(request.option("section") or ""), str(request.option("search") or "")
    try:
        text = guide_text(str(request.option("which") or "agents"))
        if request.flag("contents"):
            lines = sections(text)
        elif needle:
            lines = _found(text, needle, wanted)
        else:
            lines = (section(text, wanted) if wanted else text).splitlines()
    except GuideError as exc:
        write_line(f"{TAG_ERROR} {plain('{reason}', reason=exc)}", stream=sys.stderr)
        return int(ExitCode.ERROR)
    for line in lines:
        write_line(line, raw=True)
    return int(ExitCode.SUCCESS)
