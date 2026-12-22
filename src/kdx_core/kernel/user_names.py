"""User names, roles and the error the user store raises; kept apart so the store stays small."""

from __future__ import annotations

import re
from typing import Any, Final

ROLES: Final[tuple[str, ...]] = ("viewer", "contributor", "operator", "admin")
"""Every role, weakest first; a role holds every right of the roles before it."""

OWNER_NAME: Final[str] = "owner"
"""The name the shared core.ipc.token answers to; it always holds the admin role."""

NAME_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,31}$")


class UserError(ValueError):
    """Raised for a bad user name, an unknown role, or a user that does not exist."""


class AdminExists(UserError):
    """Raised when a first admin is asked for and one already exists (the setup is done)."""


def validate_name(name: Any) -> str:
    """Return *name* when it is a lower-case user name of 1-32 characters."""
    text = str(name or "").strip()
    if text == OWNER_NAME:
        raise UserError(f"{OWNER_NAME!r} is the shared token's name; pick another")
    if not NAME_PATTERN.match(text):
        raise UserError(
            f"user name {text!r} must be 1-32 characters: a-z, 0-9, '.', '_', '-', "
            "starting with a letter or digit"
        )
    return text


def validate_role(role: Any) -> str:
    """Return *role* when it is one of ROLES."""
    text = str(role or "").strip()
    if text not in ROLES:
        raise UserError(f"role {text!r} is not one of {', '.join(ROLES)}")
    return text


class LastAdmin(UserError):
    """Raised when a change would leave no admin and the caller asked to keep one."""


class UsersDamaged(UserError):
    """Raised when the users file holds records that cannot be read: nothing may be made yet."""
