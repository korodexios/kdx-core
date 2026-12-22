"""Where 'kdx proposal' keeps its notes: this machine's user data folder, never the project.

A proposal is the owner's note about the core. It is handed to the owner and never
committed, so the default folder lies in the user's data directory
(``$XDG_DATA_HOME/kdx/proposals/<project>/``; the platform's equivalent on Windows
and macOS). The config key ``core.proposals.dir`` names another folder, used as is; a folder
equal to or inside the project root is refused.
"""

from __future__ import annotations

import functools
import os
import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..constants import TAG_ERROR, ExitCode
from ..kernel.cli_contract import CliRequest
from ..kernel.project import project_identity
from .render import tr, write_line

PROPOSALS_DIR_KEY = "core.proposals.dir"


class ProposalDirError(ValueError):
    """The proposal folder is not usable (it lies inside the project)."""


def slugify(title: str) -> str:
    """Return a file-name-safe form of *title*."""
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def user_data_dir() -> Path:
    """Return the per-user data folder of this platform."""
    system: str = sys.platform  # a plain str: every branch is checked on every platform
    if system == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base)
    if system == "darwin":
        return Path.home() / "Library" / "Application Support"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def project_name(root: Path, config: Any) -> str:
    """Return the project's configured name (the one 'Raised in' and the folder use)."""
    return project_identity(config, Path(root)).name


def proposals_dir(root: Path, config: Any) -> Path:
    """Return the proposal folder for the project at *root*; refuse one inside it.

    A relative ``core.proposals.dir`` is read against the project root, never the working
    directory, so the refusal does not depend on where the command runs.
    """
    configured = str(config.get_str(PROPOSALS_DIR_KEY, "") or "").strip()
    if configured:
        directory = Path(os.path.normpath(Path(root) / Path(configured).expanduser()))
    else:
        name = slugify(project_name(root, config)) or "project"
        directory = user_data_dir() / "kdx" / "proposals" / name
    resolved, project = directory.resolve(), Path(root).resolve()
    if resolved == project or project in resolved.parents:
        raise ProposalDirError(
            tr(
                "the proposal folder {folder} is inside the project ({project}); proposals "
                "are handed to the owner and never kept in the project - set "
                "core.proposals.dir (or XDG_DATA_HOME) to a folder outside it",
                folder=directory,
                project=project,
            )
        )
    return directory


def guarded(handler: Callable[[CliRequest], int]) -> Callable[[CliRequest], int]:
    """Turn a refused proposal folder into a config error (exit 3) instead of a traceback."""

    @functools.wraps(handler)
    def run(request: CliRequest) -> int:
        try:
            return handler(request)
        except ProposalDirError as exc:
            write_line(f"{TAG_ERROR} {exc}", stream=sys.stderr)
            return int(ExitCode.CONFIG_ERROR)

    return run
