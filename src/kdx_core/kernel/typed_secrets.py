"""Hide the value typed after a secret flag, even a shortened or mistyped one.

A command line, or an argv list sent over the control plane, may carry a secret after its
flag: '--password VALUE' or '--password=VALUE'. The audit log, the status argv and the error
answer of a delegated command that did not parse must not show that value. A flag hides its
value when its name is secret-looking (see ``is_secret_key``: '--token', '--api-key', ...) or
when it is the start of a long flag some command declared sensitive (a secret-looking or
``body_only`` argument: '--pass' and '--p' for '--password'). ``add_command_arguments``
declares those flags as it builds a parser, so the rule knows every flag of every command
that was parsed in this process.

A command that has such an argument is stricter still: ``declare_command`` records its path and
its option names. When a call of it is refused or fails to parse, its echoed command and its audit
record keep only the path words and the names of its declared options (``hide_undeclared``);
every other token is hidden, wherever it sits (command string or argv), and so is the whole text of
the parse error. Commands without a secret keep their values readable.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Iterable, Sequence
from typing import NamedTuple

from ..config.layered import redact_value
from ..config.secret_names import is_secret_key
from ..constants import REDACTION


class Strict(NamedTuple):
    """What a command with a secret declares: *flags* are its option names, *skip* how many
    leading tokens are the command's own path words (they are left alone)."""

    flags: frozenset[str]
    skip: int = 0


_DECLARED: set[str] = set()
_COMMANDS: dict[tuple[str, ...], Strict] = {}
_PATH_SPLIT = re.compile(r"[./]+")
_LOCK = threading.Lock()
MAX_HIDDEN = 100
"""More different values than this are not searched for in a message: it is not shown."""


def declare_flags(flags: Iterable[str]) -> None:
    """Remember these long flags as sensitive: their start hides a value too."""
    long_flags = {str(flag) for flag in flags if str(flag).startswith("--") and len(flag) > 2}
    with _LOCK:
        _DECLARED.update(long_flags)


def declare_command(path: Sequence[str], flags: Iterable[str]) -> None:
    """Record a command that has a secret argument: *path* is its names from the top."""
    with _LOCK:
        _COMMANDS[tuple(path)] = Strict(frozenset(str(flag) for flag in flags))


def path_word(word: object) -> str:
    """Return the name a path word stands for; ``CliCommand.find`` compares it this way."""
    return str(word).strip()


def path_parts(word: object) -> list[str]:
    """Return the path names one word spells: split at dots and slashes, each part stripped.

    The chassis reads its first word this way and ``CliCommand.find`` strips every word it
    walks. The masking reads every word through here too, so a word such as ' add' (run as
    'add') can never name a secret command that the masking does not see.
    """
    return [part for part in map(path_word, _PATH_SPLIT.split(str(word))) if part]


def known_flags(words: Sequence[object]) -> Strict | None:
    """Return the rules of the secret command *words* name, or None for any other.

    Any word may spell part of the path with dots or slashes ('ui users.add') and carry
    whitespace around it (' add'), as ``path_parts`` reads it: the chassis splits only the
    first word at dots, but the masking must not be dodged by the others. The longest
    recorded path that starts the words wins, and the words it takes are the rules' ``skip``.
    """
    texts = list(words)
    if not texts:
        return None
    seq: list[str] = []
    ends: list[int] = []  # how many parts the words up to and including word i hold
    for text in texts:
        seq.extend(path_parts(text))
        ends.append(len(seq))
    with _LOCK:
        longest = max(map(len, _COMMANDS), default=0)
        for size in range(min(len(seq), longest), 0, -1):
            found = _COMMANDS.get(tuple(seq[:size]))
            if found is not None:
                at = next((i for i, end in enumerate(ends) if end >= size), len(texts) - 1)
                if ends[at] > size:  # the word runs on past the path: those parts are tokens
                    return found._replace(skip=at)
                return found._replace(skip=at + 1)
    return None


def hides_value(flag: str) -> bool:
    """Return True when the value after (or after '=' in) *flag* must not be shown."""
    name = flag.lstrip("-")
    if not flag.startswith("-") or not name:
        return False
    if is_secret_key(name.replace("-", "_")):
        return True
    if not flag.startswith("--"):
        return False
    with _LOCK:
        return any(known.startswith(flag) for known in _DECLARED)


def mask_tokens(tokens: Sequence[object]) -> list[object]:
    """Return *tokens* with every value after a hiding flag replaced by the marker."""
    masked: list[object] = []
    hide_next = False
    for item in tokens:
        if hide_next:
            masked.append(redact_value(item))
            hide_next = False
            continue
        text = item if isinstance(item, str) else ""
        flag, equals, _value = text.partition("=")
        if hides_value(flag):
            if equals:
                masked.append(f"{flag}={REDACTION}")
                continue
            hide_next = True
        masked.append(item)
    return masked


def hide_undeclared(tokens: Sequence[object], strict: Strict) -> list[object]:
    """Return *tokens* of a failed secret command with all but its path and option names hidden.

    The first ``strict.skip`` tokens (the path) and a token that is exactly a declared option
    name stay. Everything else goes: the value of any option (a harmless one too), unknown
    options, bare words, '--option=value' (its name stays) and every token after a literal '--'.
    """
    masked: list[object] = list(tokens[: strict.skip])
    dashes = False
    for item in tokens[strict.skip :]:
        text = item if isinstance(item, str) else ""
        flag, equals, _value = text.partition("=")
        if text == "--":
            dashes = True
        if dashes or flag not in strict.flags:
            masked.append(redact_value(item))
        else:
            masked.append(f"{flag}={REDACTION}" if equals else item)
    return masked


def masked_message(message: str, tokens: Sequence[str]) -> str:
    """Return *message* (an argparse error quoting *tokens*) with the hidden values masked.

    Only whole tokens are replaced, as a word on its own or in quotes, so a short value
    such as 'a' does not garble the words around it.
    """
    pairs = zip(tokens, mask_tokens(tokens), strict=True)
    hidden = {original: masked for original, masked in pairs if original and original != masked}
    if len(hidden) > MAX_HIDDEN:
        return "the arguments do not parse; they hold too many secrets to quote them"
    for original, masked in hidden.items():
        edge = r"(?<![^\s'\"]){}(?![^\s'\"])"
        message = re.sub(edge.format(re.escape(original)), str(masked), message)
    return message
