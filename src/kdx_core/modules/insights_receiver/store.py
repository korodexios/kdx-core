"""What strangers send, checked field by field, added up, and kept without who sent it.

A body is taken whole or not at all. Names must look like names and numbers like numbers; the one
place for free text is a message, and it stays text: whoever reads it, a person or a program, gets
it as the words of a stranger, never as an instruction.
"""

from __future__ import annotations

import re
import secrets
import threading
import time
import unicodedata
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final

from ... import jsonio
from ...fsio import atomic_write_text
from ..insights.counts import ENDINGS, MAX_PROPERTIES
from ..insights.places import MAX_MESSAGE
from ..insights.sharing import A_FEW, SCHEMA

PER_MINUTE: Final[int] = 30
"""Bodies taken from one address in a minute; addresses live in memory only, for that minute."""
MAX_ADDRESSES: Final[int] = 2000
MAX_BODY_ROWS: Final[int] = 5000
MAX_ROWS: Final[int] = 20_000
MAX_MESSAGES: Final[int] = 1000
FACTS: Final[tuple[str, ...]] = ("https", "sealed_secrets", "console_for_admins")
_APP = re.compile(r"[A-Za-z0-9._-]{0,64}")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
_VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9.+_-]{0,39}")
_WEEK = re.compile(r"20[0-9]{2}-W[0-5][0-9]")
_NEEDED = frozenset({"week", "version", "module", "event", "words"})
_ALLOWED = _NEEDED | {"count", "median", "slowest", "ended"}


class Refused(ValueError):
    """The body is not one this receiver takes."""


def _named(value: Any, pattern: re.Pattern[str], what: str) -> str:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise Refused(f"{what} is not a plain name")
    return value


def _number(value: Any, what: str) -> int:
    """Return a count; 0 stands for 'a few', which is counted apart."""
    if value == A_FEW:
        return 0
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 10**9:
        raise Refused(f"{what} is not a count")
    return value


def _seconds(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float) or not 0 <= value <= 86_400:
        raise Refused("a time is not a number of seconds")
    return float(value)


def _checked_row(said: Any) -> dict[str, Any]:
    if not isinstance(said, Mapping) or not _NEEDED <= set(said) <= _ALLOWED:
        raise Refused("a row has other fields than a row of sums")
    words, ended = said["words"], said.get("ended", {})
    if not isinstance(words, Mapping) or len(words) > MAX_PROPERTIES:
        raise Refused("the words of a row are not a short table")
    if not isinstance(ended, Mapping) or not set(ended) <= set(ENDINGS):
        raise Refused("an event ends in a way nobody knows")
    return {
        "week": _named(said["week"], _WEEK, "the week"),
        "version": _named(said["version"], _VERSION, "the version"),
        "module": _named(said["module"], _NAME, "the module"),
        "event": _named(said["event"], _NAME, "the event"),
        "words": {
            _named(key, _NAME, "a property"): _named(value, _NAME, "a word")
            for key, value in sorted(words.items())
        },
        "count": _number(said.get("count", 0), "the count"),
        "few": int(said.get("count") == A_FEW),
        "median": _seconds(said.get("median")),
        "slowest": _seconds(said.get("slowest")),
        "ended": {str(name): _number(count, "an ending") for name, count in ended.items()},
    }


def _checked_facts(said: Any) -> dict[str, bool]:
    if not isinstance(said, Mapping) or not set(said) <= set(FACTS):
        raise Refused("security holds other answers than it may")
    if not all(isinstance(value, bool) for value in said.values()):
        raise Refused("security is answered with yes or no")
    return {str(name): value for name, value in said.items()}


def plain(text: str) -> str:
    """Return *text* without control characters and signs that turn its direction."""
    kept = (ch for ch in text if ch == "\n" or unicodedata.category(ch) not in ("Cc", "Cf"))
    return "".join(kept).strip()


def _checked_message(said: Any) -> dict[str, Any]:
    text = said.get("text") if isinstance(said, Mapping) else None
    if not isinstance(text, str) or not 0 < len(text) <= MAX_MESSAGE or not plain(text):
        raise Refused(f"a message is a text of 1-{MAX_MESSAGE} characters")
    facts = said.get("technical", {})
    if not isinstance(facts, Mapping) or len(facts) > 8:
        raise Refused("the technical data are not a short table")
    return {
        "kind": "problem" if said.get("kind") == "problem" else "idea",
        "text": plain(text),
        "technical": {plain(str(k))[:40]: plain(str(v))[:80] for k, v in facts.items()},
    }


class Store:
    """The sums and the messages, in memory and in two files."""

    def __init__(self, directory: Path) -> None:
        self._sums, self._letters = directory / "sums.json", directory / "messages.json"
        self._lock = threading.Lock()
        kept = self._read(self._sums)
        self._rows: dict[str, dict[str, Any]] = dict(kept.get("rows") or {})
        self._facts: dict[str, dict[str, list[int]]] = dict(kept.get("security") or {})
        self._messages: list[dict[str, Any]] = list(self._read(self._letters).get("items") or [])
        self._minute, self._seen = 0, dict[str, int]()

    @staticmethod
    def _read(path: Path) -> dict[str, Any]:
        try:
            found = jsonio.load_path(path)
        except (OSError, ValueError):
            return {}
        return found if isinstance(found, dict) else {}

    def too_many(self, address: str) -> bool:
        """Count one body from *address*; True once it sent its share of this minute."""
        with self._lock:
            minute = int(time.monotonic() // 60)
            if minute != self._minute:
                self._minute, self._seen = minute, {}
            if address not in self._seen and len(self._seen) >= MAX_ADDRESSES:
                return True
            self._seen[address] = self._seen.get(address, 0) + 1
            return self._seen[address] > PER_MINUTE

    def take(self, body: Any) -> int:
        """Check *body* whole, then keep it; return how many rows and messages it held."""
        if not isinstance(body, Mapping) or body.get("schema") != SCHEMA:
            raise Refused(f"this receiver takes the schema {SCHEMA}")
        app = _named(body.get("app"), _APP, "the application")
        listed = body.get("rows", [])
        if not isinstance(listed, list) or len(listed) > MAX_BODY_ROWS:
            raise Refused(f"rows must be a list of at most {MAX_BODY_ROWS}")
        rows = [_checked_row(said) for said in listed]
        facts = _checked_facts(body.get("security", {}))
        letter = _checked_message(body["message"]) if "message" in body else None
        with self._lock:
            for row in rows:
                self._add(app, row)
            if facts and (app in self._facts or len(self._facts) < MAX_ROWS):
                answers = self._facts.setdefault(app, {})
                for name, value in facts.items():
                    answers.setdefault(name, [0, 0])[0 if value else 1] += 1
            if letter is not None:
                self._keep(app, letter)
        return len(rows) + (letter is not None)

    def _add(self, app: str, row: dict[str, Any]) -> None:
        names = [app, *(row[key] for key in ("version", "week", "module", "event"))]
        key = "|".join([*names, *(f"{name}={word}" for name, word in row["words"].items())])
        kept = self._rows.get(key)
        if kept is None:
            if len(self._rows) >= MAX_ROWS:
                return
            empty = {"reports": 0, "count": 0, "few": 0, "ended": {}, "slowest": None}
            kept = self._rows[key] = {**row, "app": app, **empty, "medians": {}}
            kept.pop("median")
        kept["reports"] += 1
        kept["count"] += row["count"]
        kept["few"] += row["few"]
        for name, count in row["ended"].items():
            kept["ended"][name] = kept["ended"].get(name, 0) + count
        if row["slowest"] is not None:
            kept["slowest"] = max(row["slowest"], kept["slowest"] or 0.0)
        if row["median"] is not None and len(kept["medians"]) < 64:
            told = f"{row['median']:g}"
            kept["medians"][told] = kept["medians"].get(told, 0) + 1

    def _keep(self, app: str, letter: dict[str, Any]) -> None:
        self._messages.append(
            {"id": secrets.token_hex(6), "at": round(time.time(), 3), "app": app, **letter}
        )
        self._messages = self._messages[-MAX_MESSAGES:]
        self._write(self._letters, {"items": self._messages})

    def rows(self) -> list[dict[str, Any]]:
        """Return the added sums, the newest week first."""
        with self._lock:
            kept = [{**row, "ended": dict(row["ended"])} for row in self._rows.values()]
        for row in kept:
            medians = sorted((float(at), count) for at, count in row.pop("medians").items())
            half, row["median"] = sum(count for _, count in medians) / 2, None
            for at, count in medians:
                half -= count
                if half <= 0:
                    row["median"] = at
                    break
        return sorted(kept, key=lambda row: (row["week"], row["count"]), reverse=True)

    def facts(self) -> dict[str, dict[str, list[int]]]:
        """Return for every application how often each question was answered yes and no."""
        with self._lock:
            return {app: {k: list(v) for k, v in told.items()} for app, told in self._facts.items()}

    def messages(self) -> list[dict[str, Any]]:
        """Return the messages, the newest first."""
        with self._lock:
            return [dict(item) for item in reversed(self._messages)]

    def delete(self, message_id: str) -> bool:
        """Delete one message; return whether there was one."""
        with self._lock:
            left = [item for item in self._messages if item["id"] != message_id]
            found = len(left) < len(self._messages)
            if found:
                self._messages = left
                self._write(self._letters, {"items": left})
        return found

    def save(self) -> None:
        """Write the sums; called once in a while."""
        with self._lock:
            self._write(self._sums, {"rows": self._rows, "security": self._facts})

    @staticmethod
    def _write(path: Path, content: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(path, jsonio.dumps(content) + "\n")


__all__ = ["Refused", "Store", "plain"]
