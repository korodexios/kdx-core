"""One line per event of a running daemon: for a person, or JSON for a program."""

from __future__ import annotations

import json
import sys
import time
from collections.abc import Mapping
from typing import Any

from .render import write_line


def write_event(event: Mapping[str, Any], *, as_json: bool) -> None:
    """Write one event."""
    if as_json:
        write_line(json.dumps(event, sort_keys=True, default=str), raw=True)
        sys.stdout.flush()  # a pipe buffers: the reader wants the event now
        return
    stamp = time.strftime("%H:%M:%S", time.localtime(float(event.get("at", 0))))
    name, source = str(event.get("name", "")), event.get("source") or "-"
    write_line(f"{stamp}  {name:<28} {source:<14} {_compact(event.get('payload'))}")


def _compact(payload: Any) -> str:
    text = json.dumps(payload, default=str, separators=(",", ":"))
    return text if len(text) <= 120 else text[:117] + "..."


__all__ = ["write_event"]
