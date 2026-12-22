"""Where a seeded project takes the chassis from: PyPI, or a release tag of the repository."""

from __future__ import annotations

from ..version import __version__ as CORE_VERSION
from ..version import parse_version

CHASSIS_REPOSITORY: str = "https://github.com/korodexios/kdx-core"


def index_requirement(version: str) -> str:
    """From the version that wrote the seed up to the next one that may break it."""
    now = parse_version(version)
    ceiling = f"{now.major + 1}" if now.major else f"0.{now.minor + 1}"
    return f"kdx-core>={version},<{ceiling}"


CHASSIS_SOURCES: dict[str, str] = {
    "index": index_requirement(CORE_VERSION),
    "git": f"kdx-core @ git+{CHASSIS_REPOSITORY}.git@v{CORE_VERSION}",
}
"""How a seeded project names its chassis dependency."""

CHASSIS_SOURCE_DEFAULT = "index"


def chassis_dependency(source: str) -> tuple[str, str]:
    """Return (requirement, comment) naming the chassis dependency."""
    if source == "git":
        return (CHASSIS_SOURCES["git"], "pinned to a release tag of the chassis repository")
    return (CHASSIS_SOURCES["index"], "from PyPI; a newer line may need changes here")
