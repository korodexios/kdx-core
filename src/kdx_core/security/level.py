"""``core.security.level``: one setting, and the table the core derives everything else from.

========================  =========  ==========  ========
                          basic      standard    strict
========================  =========  ==========  ========
console session idle      30 days    30 days     7 days
session key replaced      90 days    30 days     7 days
unused token switched off never      90 days     30 days
old token after rotate    7 days     7 days      1 day
config secrets sealed     no         yes         yes
queued secrets sealed     no         no          yes
backups encrypted         no         no          yes
========================  =========  ==========  ========

An unknown value reads as the default (``standard``) and ``kdx doctor`` says so.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final

LEVELS: Final[tuple[str, ...]] = ("basic", "standard", "strict")
DEFAULT_LEVEL: Final[str] = "standard"
LEVEL_KEY: Final[str] = "core.security.level"
DAY: Final[int] = 86_400


@dataclass(frozen=True, slots=True)
class SecurityPolicy:
    """What one level means, in numbers and switches."""

    level: str
    session_idle: int
    """Seconds a console session lives without being used; each use extends it."""
    session_key_days: int
    """The session signing key is replaced after this many days (the old one overlaps)."""
    token_sleep_days: int
    """A user token unused this many days is switched off; 0 never."""
    rotate_grace_days: int
    """'kdx users rotate' keeps the old token working this many days."""
    seal_secrets: bool
    """Secrets in the configuration and the session key are encrypted at rest."""
    seal_queue: bool
    """Values under secret keys in queued task payloads are encrypted at rest."""
    seal_backups: bool
    """Backups are encrypted to the recovery key; the server cannot open them."""

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-friendly view for 'kdx doctor --json' and 'kdx status'."""
        return {
            "level": self.level,
            "session_idle_days": round(self.session_idle / DAY, 2),
            "session_key_days": self.session_key_days,
            "token_sleep_days": self.token_sleep_days,
            "rotate_grace_days": self.rotate_grace_days,
            "seal_secrets": self.seal_secrets,
            "seal_queue": self.seal_queue,
            "seal_backups": self.seal_backups,
        }


POLICIES: Final[dict[str, SecurityPolicy]] = {
    "basic": SecurityPolicy("basic", 30 * DAY, 90, 0, 7, False, False, False),
    "standard": SecurityPolicy("standard", 30 * DAY, 30, 90, 7, True, False, False),
    "strict": SecurityPolicy("strict", 7 * DAY, 7, 30, 1, True, True, True),
}


def configured_level(config: Any) -> str:
    """Return the level as written (lower-cased), which may be unknown."""
    if config is None:
        return DEFAULT_LEVEL
    return str(config.get_str(LEVEL_KEY, DEFAULT_LEVEL) or DEFAULT_LEVEL).strip().lower()


def policy_for(config: Any) -> SecurityPolicy:
    """Return the policy of the configured level; an unknown level reads as the default."""
    return POLICIES.get(configured_level(config), POLICIES[DEFAULT_LEVEL])
