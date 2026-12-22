"""The name a project's service goes by."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from .render import tr

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ..kernel.chassis import Chassis

SERVICE_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")


def service_name(chassis: Chassis, override: str | None) -> str:
    """Return a service name safe for every service manager: [a-z0-9-], 1-64 chars."""
    name = chassis.project.name if chassis.project else ""
    project = chassis.paths.root.name if name in ("", "kdx") else name  # unnamed: its folder
    if override and not SERVICE_NAME.fullmatch(override):
        raise ValueError(
            tr("{name} is no service name: use a-z, 0-9 and '-' (1-64)", name=repr(override))
        )
    raw = override or (project if re.match(r"(?i)kdx(?![a-z0-9])", project) else f"kdx-{project}")
    clean = re.sub(r"[^a-z0-9-]+", "-", str(raw).lower()).strip("-")[:64]
    return clean or "kdx-core"


__all__ = ["SERVICE_NAME", "service_name"]
