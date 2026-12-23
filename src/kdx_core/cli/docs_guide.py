"""The project's ``docs/AGENTS_GUIDE.md`` for 'kdx docs': seeded with its names, then its own.

``kdx init`` writes the guide with the project's title, package and command filled in, and the
project may add rules of its own. So a copy that differs is named, not failed, and nothing
replaces it unasked. A guide with another heading, or none at all, is no copy of ours.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import replace
from pathlib import Path

from ..version import __version__
from .docs_sync import DocRow, SeededDoc, compare_document

KEY = "agents-guide"
PATH = "docs/AGENTS_GUIDE.md"
_TITLE = re.compile(r"# (.+) - Agent Guide\s*$")
_CORE = re.compile(r"^\| Chassis \| kdx-core >= `([^`]+)` \|$", re.MULTILINE)


def _package(root: Path, distribution: str) -> str:
    """Return the seeded package of the project: the one below ``src`` that has modules."""
    found = sorted(path.parent.name for path in (root / "src").glob("*/modules"))
    wanted = distribution.replace("-", "_")
    if wanted in found:
        return wanted
    return found[0] if len(found) == 1 else ""


def _text(root: Path, title: str = "", core: str = __version__) -> str:
    """Return the guide as 'kdx init' would write it for the project in *root*, "" if it cannot."""
    from .init_project import build_files, project_from_inputs

    try:
        project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
        distribution = str(project["name"])
        package = _package(root, distribution)
        if not package:
            return ""
        seeded = project_from_inputs(package)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError, KeyError, TypeError, ValueError):
        return ""
    named = replace(
        seeded, distribution=distribution, title=title or seeded.title, core_version=core
    )
    return build_files(named)[PATH]


def guide_row(root: Path) -> DocRow | None:
    """Compare the project's guide with the core's; None when the project has no copy of it."""
    try:
        current = (root / PATH).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    heading = _TITLE.match(current.split("\n", 1)[0])
    if heading is None:
        return None
    core = _CORE.search(current)  # the version it was seeded with is no difference
    wanted = _text(root, heading.group(1), core.group(1) if core else __version__)
    if not wanted:
        return None
    row = compare_document(root, SeededDoc(KEY, PATH, lambda: wanted))
    return replace(row, state="differs") if row.state == "stale" else row


def guide_text(root: Path) -> str:
    """Return the text 'kdx docs update' writes, "" when this is no seeded project."""
    try:
        heading = _TITLE.match((root / PATH).read_text(encoding="utf-8").split("\n", 1)[0])
    except (OSError, UnicodeDecodeError):
        heading = None
    return _text(root, heading.group(1) if heading else "")


__all__ = ["KEY", "PATH", "guide_row", "guide_text"]
