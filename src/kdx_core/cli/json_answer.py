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
        self._answered = self._returned = False
        self._said: list[str] = []

    def begin(self, on: bool) -> None:
        """Start watching one command."""
        self.on, self._answered, self._said, self._returned = on, False, [], False

    def returned(self, code: int) -> int:
        """Note that the command itself ended with *code*, and return it.

        When it said nothing here, it wrote its answer some other way (``print``), or has none.
        """
        self._returned = True
        return code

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
        owed = self.on and not self._answered and bool(self._said or not self._returned)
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


def parted(output: str) -> tuple[list[str], str]:
    """Split a command's captured *output* into the sentences for people and the JSON."""
    text = output.strip()
    if _loads(text):
        return [], text
    said: list[str] = []
    documents: list[str] = []
    decoder, at = json.JSONDecoder(), 0
    while at < len(text):
        end = 0
        if text[at] in "{[":
            try:
                end = decoder.raw_decode(text, at)[1]
            except ValueError:
                end = 0
        line_end = text.find("\n", end or at)
        line_end = len(text) if line_end < 0 else line_end
        found = bool(end) and not text[end:line_end].strip()
        (documents if found else said).append(text[at:line_end].rstrip())
        at = line_end + 1
    return [line for line in said if line], "\n".join(documents)


def _untagged(line: str) -> str:
    for tag in _TAGS:
        line = line.removeprefix(tag)
    return line.strip()


def _is_json(message: str) -> bool:
    """Return True for a JSON document a module printed with plain write_line."""
    return message.lstrip()[:1] in ("{", "[") and _loads(message)


def _loads(text: str) -> bool:
    try:
        json.loads(text)
    except (ValueError, RecursionError):
        return False
    return True


ANSWER = JsonAnswer()
"""One console process runs one command."""
