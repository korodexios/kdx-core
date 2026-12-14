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
its flags, and its argv (as a command string or as a list) hides the value after every option the
command does not declare ('-p VALUE', '-p=VALUE', '-pVALUE', '--passwrod VALUE'), because a
mistyped flag may be the secret's own. Commands without a secret keep their values readable.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Iterable, Sequence

from ..config.layered import is_secret_key, redact_value
from ..constants import REDACTION

_DECLARED: set[str] = set()
_COMMANDS: dict[tuple[str, ...], frozenset[str]] = {}
_NUMBER = re.compile(r"-\d")
_PATH_SPLIT = re.compile(r"[./]+")
_LOCK = threading.Lock()


def declare_flags(flags: Iterable[str]) -> None:
    """Remember these long flags as sensitive: their start hides a value too."""
    long_flags = {str(flag) for flag in flags if str(flag).startswith("--") and len(flag) > 2}
    with _LOCK:
        _DECLARED.update(long_flags)


def declare_command(path: Sequence[str], flags: Iterable[str]) -> None:
    """Record a command that has a secret argument: *path* is its names from the top."""
    with _LOCK:
        _COMMANDS[tuple(path)] = frozenset(str(flag) for flag in flags)


def known_flags(words: Sequence[object]) -> frozenset[str] | None:
    """Return the declared flags of the secret command *words* name, or None for any other.

    The first word may spell the path with dots or slashes, as the chassis reads it; the
    longest recorded path that starts the words wins.
    """
    texts = [str(word) for word in words]
    if not texts:
        return None
    seq = [part for part in _PATH_SPLIT.split(texts[0]) if part] + texts[1:]
    with _LOCK:
        for size in range(len(seq), 0, -1):
            found = _COMMANDS.get(tuple(seq[:size]))
            if found is not None:
                return found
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


def mask_tokens(tokens: Sequence[object], known: frozenset[str] | None = None) -> list[object]:
    """Return *tokens* with every value after a hiding flag replaced by the marker.

    With *known* (the flags of a command that has a secret) an option the command does not
    declare hides its value too: the next token, the part after '=', or what is stuck to a
    short option ('-pVALUE').
    """
    masked: list[object] = []
    hide_next = False
    options = True
    for item in tokens:
        text = item if isinstance(item, str) else ""
        flag, equals, _value = text.partition("=")
        if hide_next and not (known is not None and flag in known):
            masked.append(redact_value(item))
            hide_next = False
            continue
        hide_next = False
        if text == "--":
            options = False
        unknown = known is not None and options and _unknown_option(flag, known)
        if hides_value(flag) or unknown:
            if equals:
                masked.append(f"{flag}={REDACTION}")
                continue
            if unknown and not flag.startswith("--") and len(flag) > 2:
                masked.append(f"{flag[:2]}{REDACTION}")  # '-pVALUE': the value is in the token
                continue
            hide_next = True
        masked.append(item)
    return masked


def _unknown_option(flag: str, known: frozenset[str]) -> bool:
    """Return True for an option token (not a number) that the command does not declare."""
    return (
        flag.startswith("-")
        and len(flag) > 1
        and flag != "--"
        and not _NUMBER.match(flag)
        and flag not in known
    )


def masked_message(message: str, tokens: Sequence[str], known: frozenset[str] | None = None) -> str:
    """Return *message* (an argparse error quoting *tokens*) with the hidden values masked.

    Only whole tokens are replaced, as a word on its own or in quotes, so a short value
    such as 'a' does not garble the words around it.
    """
    for original, masked in zip(tokens, mask_tokens(tokens, known), strict=True):
        if original == masked or not original:
            continue
        edge = r"(?<![^\s'\"]){}(?![^\s'\"])"
        message = re.sub(edge.format(re.escape(original)), str(masked), message)
    return message
