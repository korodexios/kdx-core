"""Hide the value typed after a secret flag, even a shortened or mistyped one.

A command line, or an argv list sent over the control plane, may carry a secret after its
flag: '--password VALUE' or '--password=VALUE'. The audit log, the status argv and the error
answer of a delegated command that did not parse must not show that value. A flag hides its
value when its name is secret-looking (see ``is_secret_key``: '--token', '--api-key', ...) or
when it is the start of a long flag some command declared sensitive (a secret-looking or
``body_only`` argument: '--pass' and '--p' for '--password'). ``add_command_arguments``
declares those flags as it builds a parser, so the rule knows every flag of every command
that was parsed in this process.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Iterable, Sequence

from ..config.layered import is_secret_key, redact_value
from ..constants import REDACTION

_DECLARED: set[str] = set()
_LOCK = threading.Lock()


def declare_flags(flags: Iterable[str]) -> None:
    """Remember these long flags as sensitive: their start hides a value too."""
    long_flags = {str(flag) for flag in flags if str(flag).startswith("--") and len(flag) > 2}
    with _LOCK:
        _DECLARED.update(long_flags)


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


def masked_message(message: str, tokens: Sequence[str]) -> str:
    """Return *message* (an argparse error quoting *tokens*) with the hidden values masked.

    Only whole tokens are replaced, as a word on its own or in quotes, so a short value
    such as 'a' does not garble the words around it.
    """
    for original, masked in zip(tokens, mask_tokens(tokens), strict=True):
        if original == masked or not original:
            continue
        edge = r"(?<![^\s'\"]){}(?![^\s'\"])"
        message = re.sub(edge.format(re.escape(original)), str(masked), message)
    return message
