"""A control plane that could not open at start is tried again while the daemon runs.

A full disk (the discovery file cannot be written) or a busy port is often gone a minute
later. Without this the daemon would run on with nobody able to ask it anything.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from ..constants import TAG_ERROR, TAG_OK
from .ipc import start_hint

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .chassis import Chassis
    from .ipc import IpcServer

RETRY_SECONDS = 60.0


def unavailable(chassis: Chassis, server: IpcServer, exc: Exception) -> Chassis:
    """Let go of a *server* that did not start, say why (once), and plan the next try."""
    server.stop(timeout=1.0)  # it may listen already: the next try needs its port
    if chassis.ipc_retry_at is None:
        chassis.logger.warning(
            f"{TAG_ERROR} ipc control plane unavailable: {exc}",
            hint=getattr(exc, "hint", None) or start_hint(exc),
            retry_seconds=int(RETRY_SECONDS),
        )
    chassis.ipc_retry_at = time.monotonic() + RETRY_SECONDS
    return chassis


def retry(chassis: Chassis) -> None:
    """Open the control plane when an earlier try failed and it is time for another."""
    if chassis.ipc_retry_at is None or time.monotonic() < chassis.ipc_retry_at:
        return
    chassis.start_ipc(enabled=True)
    if chassis.ipc is not None:
        chassis.ipc_retry_at = None
        chassis.logger.info(f"{TAG_OK} the control plane is up now")


__all__ = ["RETRY_SECONDS", "retry", "unavailable"]
