"""Ask for a new password in a terminal: two hidden prompts that must match, or one stdin line."""

from __future__ import annotations

import sys

from ..kernel.passwords import PasswordError, check_strength
from ..kernel.prompts import ask_hidden
from ..kernel.users import UserError
from .render import tr


def ask_new_password(stdin: bool) -> str:
    """Return a new password that passes the length rules.

    With *stdin* one line is read (its line end is cut, nothing else); otherwise the person is
    asked twice and both answers must match. Raises UserError, never printing the password.
    """
    if stdin:
        password = sys.stdin.readline().rstrip("\r\n")
        if not password:
            raise UserError("no password on stdin; send one line")
    else:
        if not sys.stdin.isatty():
            raise UserError("no terminal; use --password-stdin")
        password = ask_hidden(tr("New password: "))
        if ask_hidden(tr("Repeat the password: ")) != password:
            raise UserError("the two passwords differ")
    try:
        return check_strength(password)
    except PasswordError as exc:
        raise UserError(str(exc)) from exc
