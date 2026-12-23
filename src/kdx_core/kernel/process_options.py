"""What a caller may say about one supervised child process."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Final, TypedDict

from ..config.env_names import is_secret_variable

LOG_LEVELS: Final = ("debug", "info", "warning", "error", "critical")
TAIL_LINES: Final[int] = 200
"""How many trailing output lines of each stream a ProcessResult keeps."""


class JsonOptions(TypedDict, total=False):
    """Keyword options of ``run_json``."""

    timeout: float | None
    """Seconds before the child's whole process group is killed (``run_json``: 60)."""
    cwd: str | os.PathLike[str] | None
    env: Mapping[str, str] | None
    """Variables added to the inherited environment."""
    env_inherit_secrets: bool
    """Pass the daemon's own secret variables on too (default: they are dropped)."""
    name: str
    stdin: str | None
    end_whole_group: bool
    """End what the child leaves running when it exits by itself too (default: it lives on)."""
    log_level: str | None
    """Level of the start, output and finish lines (default info); failures stay warnings."""


class ProcessOptions(JsonOptions, total=False):
    """Keyword options of ``run_process``."""

    check: bool
    """Raise ProcessError carrying the result for anything but a clean exit."""


class RunOptions(ProcessOptions, total=False):
    """Keyword options of ``ProcessSupervisor.run``."""

    tail_lines: int | None


@dataclass(slots=True)
class RunPlan:
    """The options of one run, checked and with defaults filled in."""

    timeout: float | None = None
    cwd: str | os.PathLike[str] | None = None
    env: Mapping[str, str] | None = None
    env_inherit_secrets: bool = False
    name: str = ""
    check: bool = False
    stdin: str | None = None
    tail_lines: int | None = TAIL_LINES
    end_whole_group: bool = False
    log_level: str | None = None
    level: str = field(init=False, default="info")

    def __post_init__(self) -> None:
        if self.log_level is None:
            return
        self.level = str(self.log_level).strip().lower()
        if self.level not in LOG_LEVELS:
            allowed = ", ".join(LOG_LEVELS)
            raise ValueError(f"log_level {self.log_level!r} must be one of: {allowed}")


def child_environment(
    extra: Mapping[str, str] | None,
    *,
    inherit_secrets: bool = False,
    environ: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Return the environment a child starts with: the daemon's, minus its secrets, plus *extra*.

    A variable that maps to a secret config key (``KDX_CORE__IPC__TOKEN``,
    ``KDX_MODULES__WEBHOOKS__SECRET``, any key named like a token, password or API key) is the
    daemon's own credential, not the tool's, under the project's own prefix or an alias too: a
    third-party program a module runs never sees it
    unless *inherit_secrets* is set or the caller names it in *extra*.
    """
    source = os.environ if environ is None else environ
    kept = {
        name: value
        for name, value in source.items()
        if inherit_secrets or not is_secret_variable(name)
    }
    kept.update({name: str(value) for name, value in (extra or {}).items()})
    return kept
