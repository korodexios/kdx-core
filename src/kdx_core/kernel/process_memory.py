"""How much memory this process holds, best effort, without a dependency."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Final

from ..units import format_bytes, page_size

IS_LINUX: Final[bool] = sys.platform.startswith("linux")
"""Asked once: ru_maxrss is KiB on Linux and bytes on macOS."""
STATM: Final[Path] = Path("/proc/self/statm")


if sys.platform == "win32":  # pragma: no cover - Windows only

    def _ru_maxrss() -> int | None:
        """Return peak resident memory; Windows answers no ru_maxrss to a caller."""
        return None

else:
    import resource

    def _ru_maxrss() -> int | None:
        """Return peak resident memory in the unit this platform reports it in."""
        try:
            return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        except (OSError, ValueError):
            return None


def process_memory() -> dict[str, Any]:
    """Return this process's resident memory, best effort, cross-platform."""
    result: dict[str, Any] = {"rss_bytes": None, "rss": "-", "source": "unavailable"}
    try:
        if STATM.is_file():
            resident_pages = int(STATM.read_text(encoding="utf-8").split()[1])
            rss = max(0, resident_pages) * page_size()
            result.update(rss_bytes=rss, rss=format_bytes(rss), source="proc/statm")
            return result
    except (OSError, ValueError, IndexError):
        return result
    usage = _ru_maxrss()
    if usage is not None:
        scale = 1024 if IS_LINUX else 1  # ru_maxrss: KiB on Linux, bytes on macOS
        rss = int(usage) * scale
        result.update(rss_bytes=rss, rss=format_bytes(rss), source="getrusage")
    return result


def sys_is_linux() -> bool:
    """Return True on Linux, where ru_maxrss is reported in KiB (macOS: bytes).

    Answered from a constant computed once at import: a status snapshot or a
    heartbeat tick must not pay for importing and calling :mod:'platform'.
    """
    return IS_LINUX
