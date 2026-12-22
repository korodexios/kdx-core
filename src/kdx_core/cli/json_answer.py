"""The one JSON answer of a command run with --json: stdout holds it and nothing else.

A sentence for people goes to stderr. A command that ended without an answer - an error is
often only a sentence - still leaves one, so a script parses stdout in every case.
"""

from __future__ import annotations

import json
from collections.abc import Sequence

from ..constants import TAG_ERROR, TAG_NOTE, TAG_OK

_TAGS = (TAG_ERROR, TAG_NOTE, TAG_OK)


class JsonAnswer:
    """What the running command has said so far; off for a command without --json."""

    def __init__(self) -> None:
        self.on = False
        self._answered = False
        self._said: list[str] = []

    def begin(self, on: bool) -> None:
        """Start watching one command."""
        self.on, self._answered, self._said = on, False, []

    def takes(self, message: str, *, raw: bool) -> bool:
        """Return True when *message* belongs on stdout, as the answer or a part of it."""
        if raw or _is_json(message):
            self._answered = True
            return True
        self._said.append(message.strip())
        return False

    def overhears(self, message: str) -> None:
        """Remember what a command wrote to stderr itself: the answer names the reason."""
        if self.on and message.startswith(_TAGS):
            self._said.append(message.strip())

    def failed(self, message: str) -> None:
        """Remember an error that went to stderr by itself."""
        self._said.insert(0, f"{TAG_ERROR} {message}")

    def missing(self, code: int) -> str | None:
        """Return the answer a command that ended with *code* still owes, else None."""
        owed = self.on and not self._answered
        self.on = False
        if not owed:
            return None
        errors = [line for line in self._said if line.startswith(TAG_ERROR)]
        text = _untagged((errors or self._said or [""])[0]) or ("see stderr" if code else "")
        key = "error" if code else "note"
        return json.dumps({"ok": code == 0, key: text}, indent=2, sort_keys=True)


def asks_json(tokens: Sequence[str]) -> bool:
    """Return True when *tokens* hold --json; after '--' it is data for the command."""
    own = list(tokens)
    return "--json" in (own[: own.index("--")] if "--" in own else own)


def _untagged(line: str) -> str:
    for tag in _TAGS:
        line = line.removeprefix(tag)
    return line.strip()


def _is_json(message: str) -> bool:
    """Return True for a JSON document a module printed with plain write_line."""
    if message.lstrip()[:1] not in ("{", "["):
        return False
    try:
        json.loads(message)
    except ValueError:
        return False
    return True


ANSWER = JsonAnswer()
"""One console process runs one command."""
