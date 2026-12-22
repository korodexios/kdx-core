"""Files a backup never copies, whatever its include and exclude lists say.

``var/chassis.ipc`` holds the running daemon's own token and ``var/tls/key.pem`` its TLS key.
Both belong to this machine: a restored project makes new ones. A lock file says who runs here
now, and on Windows nobody else can read one that is held.

``data/session.key`` and ``data/owner.key`` key the console's session cookies. Next to
``users.json`` in a stolen backup they would mint a valid session, so they never leave the
machine: after a restore people simply sign in again (the daemon makes new secrets).
``users.json`` itself stays in the
backup, so people and roles survive a restore.
"""

from __future__ import annotations

import glob
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from ...kernel.ipc_wire import DISCOVERY_NAME
from ...kernel.owner_secret import OWNER_FILE
from ...kernel.ui_session import SECRET_FILE


def withheld_files(paths: Any) -> tuple[Path, ...]:
    """Return the absolute paths no backup may carry, for the project *paths* describe."""
    base, state = Path(paths.durable_dir), Path(paths.state_dir)
    return (
        base / SECRET_FILE,
        base / OWNER_FILE,
        state / DISCOVERY_NAME,
        state / "tls" / "key.pem",
        paths.lock_file,
        *(paths.locks_dir / name for name in paths.named_lock_files()),
    )


def withhold(exclude: Iterable[str], source: Path, files: Iterable[Path]) -> tuple[str, ...]:
    """Return *exclude* plus a literal pattern for every withheld file inside *source*."""
    patterns = list(exclude)
    root = Path(source).resolve()
    for item in files:
        try:
            relative = Path(item).resolve().relative_to(root).as_posix()
        except ValueError:
            continue  # outside this backup's source: nothing to hold back
        literal = glob.escape(relative)
        if literal not in patterns:
            patterns.append(literal)
    return tuple(patterns)
