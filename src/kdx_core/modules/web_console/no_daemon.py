"""What the terminal says when no daemon runs in this folder: where it looked, where one runs."""

from __future__ import annotations

from pathlib import Path

from ...cli.render import tr, write_line
from ...cli.service import this_platform
from ...cli.service_others import registered_projects, typed_path
from ...constants import TAG_ERROR, TAG_NOTE
from ...kernel.ipc import DISCOVERY_NAME, IpcDiscovery


def _runs(root: Path) -> bool:
    try:
        discovery = IpcDiscovery.load(root / "var" / DISCOVERY_NAME)
    except OSError:  # another account's project
        return False
    return discovery is not None and discovery.is_process_alive()


def tell_no_daemon(root: Path, command: str) -> None:
    """Say that no daemon runs in *root* and how 'kdx COMMAND' reaches the one that does.

    A person signs in for the first time from their home folder, and "start one" would lead
    to a second daemon there. The registered services know where the first one lives.
    """
    write_line(f"{TAG_ERROR} " + tr("no daemon is running in {path}", path=root))
    found = [one for one in registered_projects(this_platform(), Path.home()) if _runs(one)]
    for one in found:
        line = f"kdx --home {typed_path(one)} {command}"
        write_line(f"{TAG_NOTE} " + tr("one runs in {path}: {command}", path=one, command=line))
    if not found:
        write_line(
            f"{TAG_NOTE} "
            + tr(
                "name the project's folder: {command}; or start a daemon there with 'kdx run'",
                command=f"kdx --home FOLDER {command}",
            )
        )


__all__ = ["tell_no_daemon"]
