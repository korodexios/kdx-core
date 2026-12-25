"""What leaves the machine, once a person switched a place on: weekly sums, and a log of them.

The body is built here from the rows of the sums alone. The preview a person sees is this very
body, and the log keeps it as it was sent. The request names no installation: no id, no cookie, no
token. The server on the other side sees the sender's address, as with every connection.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Final

from ... import jsonio
from ...fsio import atomic_write_text
from ...kernel.outbound import open_url

SCHEMA: Final[int] = 1
FEW: Final[int] = 5
A_FEW: Final[str] = "a few"
GROUPS: Final[tuple[str, ...]] = ("use", "speed", "reliability", "security")
KEEP_LOG: Final[int] = 200
TIMEOUT: Final[float] = 10.0

Rows = list[dict[str, Any]]


def _rounded(count: int) -> int | str:
    """Return *count*, or 'a few' below five: one person must not show."""
    return count if count >= FEW else A_FEW


def body_of(
    rows: Rows, *, groups: frozenset[str], app: str, core: str, facts: Mapping[str, bool]
) -> dict[str, Any]:
    """Return the exact JSON that is sent for *rows*: the allowed *groups*, nothing else."""
    body: dict[str, Any] = {"schema": SCHEMA, "app": app, "core": core, "rows": []}
    for row in rows if groups - {"security"} else ():
        out = {key: row[key] for key in ("week", "version", "module", "event", "words")}
        if "use" in groups:
            out["count"] = _rounded(int(row["count"]))
        if "speed" in groups:
            out.update(median=row["median"], slowest=row["slowest"])
        if "reliability" in groups:
            out["ended"] = {name: _rounded(int(count)) for name, count in row["ended"].items()}
        body["rows"].append(out)
    if "security" in groups:
        body["security"] = dict(facts)
    return body


def web_address(value: str) -> str:
    """Return *value* when it is a plain http(s) address without a password in it, else ''."""
    text = value.strip()
    try:
        parts = urllib.parse.urlsplit(text)
        plain = parts.scheme in ("http", "https") and parts.hostname and parts.username is None
    except ValueError:
        return ""
    return text if plain and text.isprintable() and " " not in text else ""


def post_json(address: str, body: Mapping[str, Any]) -> bool:
    """Send *body*; return whether the other side took it. A redirect is not followed."""
    raw = json.dumps(body, ensure_ascii=False).encode()
    headers = {"Content-Type": "application/json", "User-Agent": "kdx-insights"}
    request = urllib.request.Request(address, data=raw, headers=headers, method="POST")
    try:
        with open_url(request, timeout=TIMEOUT) as answer:
            return 200 <= int(answer.status) < 300
    except OSError:
        return False


class Share:
    """Sends every finished week once to each place, and keeps what was sent."""

    def __init__(self, path: Path) -> None:
        self._path, self._lock = path, threading.Lock()

    def log(self) -> list[dict[str, Any]]:
        """Return everything that was sent, the oldest first."""
        try:
            found = jsonio.load_path(self._path)["sent"]
        except (OSError, ValueError, KeyError, TypeError):
            return []
        return [item for item in found if isinstance(item, dict)]

    def keep(self, address: str, body: Mapping[str, Any], weeks: list[str]) -> None:
        """Add one sent body to the log."""
        item = {"at": round(time.time(), 3), "to": address, "weeks": weeks, "body": body}
        self._path.parent.mkdir(parents=True, exist_ok=True)
        text = jsonio.dumps({"sent": [*self.log(), item][-KEEP_LOG:]})
        atomic_write_text(self._path, text + "\n")

    def unsent(self, address: str, rows: Rows, this_week: str) -> Rows:
        """Return the rows of finished weeks that *address* did not get yet."""
        sent = {week for item in self.log() if item["to"] == address for week in item["weeks"]}
        return [row for row in rows if row["week"] < this_week and row["week"] not in sent]

    def send_due(
        self,
        places: Mapping[str, str],
        rows: Rows,
        *,
        this_week: str,
        build: Callable[[Rows], Mapping[str, Any]],
    ) -> int:
        """Send the finished weeks to every address of *places*; return how many took them."""
        taken = 0
        with self._lock:
            for address in dict.fromkeys(places.values()):
                due = self.unsent(address, rows, this_week)
                if not due:
                    continue
                body = build(due)
                if post_json(address, body):
                    self.keep(address, body, sorted({row["week"] for row in due}))
                    taken += 1
        return taken


__all__ = ["GROUPS", "Share", "body_of", "post_json", "web_address"]
