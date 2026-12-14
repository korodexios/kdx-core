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
from typing import NamedTuple

from ..config.layered import is_secret_key, redact_value
from ..constants import REDACTION


class Strict(NamedTuple):
    """What a command with a secret declares: the rest of its argv is hidden.

    *flags* are its options, *positionals* how many bare words it takes (None: any number),
    *skip* how many leading tokens are the command's own path words, which are left alone.
    """

    flags: frozenset[str]
    positionals: int | None
    skip: int = 0


_DECLARED: set[str] = set()
_COMMANDS: dict[tuple[str, ...], Strict] = {}
_NUMBER = re.compile(r"-\d")
_PATH_SPLIT = re.compile(r"[./]+")
_LOCK = threading.Lock()


def declare_flags(flags: Iterable[str]) -> None:
    """Remember these long flags as sensitive: their start hides a value too."""
    long_flags = {str(flag) for flag in flags if str(flag).startswith("--") and len(flag) > 2}
    with _LOCK:
        _DECLARED.update(long_flags)


def declare_command(path: Sequence[str], flags: Iterable[str], positionals: int | None) -> None:
    """Record a command that has a secret argument: *path* is its names from the top."""
    rules = Strict(frozenset(str(flag) for flag in flags), positionals)
    with _LOCK:
        _COMMANDS[tuple(path)] = rules


def known_flags(words: Sequence[object]) -> Strict | None:
    """Return the rules of the secret command *words* name, or None for any other.

    The first word may spell the path with dots or slashes, as the chassis reads it; the
    longest recorded path that starts the words wins, and its length is the rules' ``skip``.
    """
    texts = [str(word) for word in words]
    if not texts:
        return None
    seq = [part for part in _PATH_SPLIT.split(texts[0]) if part] + texts[1:]
    with _LOCK:
        for size in range(len(seq), 0, -1):
            found = _COMMANDS.get(tuple(seq[:size]))
            if found is not None:
                return found._replace(skip=size)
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


def mask_tokens(tokens: Sequence[object], strict: Strict | None = None) -> list[object]:
    """Return *tokens* with every value after a hiding flag replaced by the marker.

    With *strict* (the rules of a command that has a secret, whose argv did not parse or may
    not have) everything that is not a declared harmless option, that option's value or an
    expected positional is hidden: the value of an unknown option (also when another option
    follows it), the part after '=', what is stuck to a short option ('-pVALUE'), every
    token after a literal '--' and every positional beyond the declared ones.
    """
    if strict is not None:
        return _mask_strict(tokens, strict)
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


def _mask_strict(tokens: Sequence[object], strict: Strict) -> list[object]:
    masked: list[object] = list(tokens[: strict.skip])
    hide_next = after_dashes = False
    takes_value = False
    positionals = 0
    for item in tokens[strict.skip :]:
        text = item if isinstance(item, str) else ""
        flag, equals, _value = text.partition("=")
        is_option = flag.startswith("-") and len(flag) > 1 and not _NUMBER.match(flag)
        if after_dashes or (hide_next and not is_option):
            masked.append(redact_value(item))
            hide_next = takes_value = False
        elif text == "--":
            masked.append(item)
            after_dashes = True
            hide_next = takes_value = False
        elif not is_option:
            if takes_value:
                masked.append(item)
            else:
                positionals += 1
                over = strict.positionals is not None and positionals > strict.positionals
                masked.append(redact_value(item) if over else item)
            takes_value = False
        elif hides_value(flag) or flag not in strict.flags:
            hide_next, takes_value = not equals, False
            if equals:
                masked.append(f"{flag}={REDACTION}")
            elif not hides_value(flag) and not flag.startswith("--") and len(flag) > 2:
                masked.append(f"{flag[:2]}{REDACTION}")  # '-pVALUE': the value is in the token
                hide_next = False
            else:
                masked.append(item)
        else:  # a declared harmless option; its value (if any) is the next non-option token
            hide_next, takes_value = False, not equals
            masked.append(item)
    return masked


def masked_message(message: str, tokens: Sequence[str], strict: Strict | None = None) -> str:
    """Return *message* (an argparse error quoting *tokens*) with the hidden values masked.

    Only whole tokens are replaced, as a word on its own or in quotes, so a short value
    such as 'a' does not garble the words around it.
    """
    for original, masked in zip(tokens, mask_tokens(tokens, strict), strict=True):
        if original == masked or not original:
            continue
        edge = r"(?<![^\s'\"]){}(?![^\s'\"])"
        message = re.sub(edge.format(re.escape(original)), str(masked), message)
    return message
