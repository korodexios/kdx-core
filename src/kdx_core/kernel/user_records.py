"""One stored user and the reading of the users file; kept apart so the store stays small."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from .read_grants import clean_grants
from .token_paths import clean_paths
from .user_names import validate_name, validate_role


def hash_token(token: str) -> str:
    """Return the stored form of a token: its SHA-256, hex encoded.

    Tokens are 256 random bits, so a fast hash is the right one: there is no dictionary
    to grind through, and the comparison stays cheap on every request.
    """
    return hashlib.sha256(str(token).encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class UserRecord:
    """One stored user; the token itself is never kept."""

    name: str
    role: str
    token_hash: str
    created_at: float
    enabled_at: float = 0.0
    """When 'kdx users enable' last woke the token: it counts as a use for the idle limit."""
    old_hash: str = ""
    old_until: float = 0.0
    """The token a rotation replaced keeps working until then (0: it stopped at once)."""
    password_hash: str = ""
    """The scrypt hash of the console password; empty when the user has none."""
    paths: tuple[str, ...] = ()
    """The only path prefixes this user's token opens (token_paths.py); empty: no limit."""
    grants: tuple[str, ...] = ()
    """What this user may read of the console beside their role (read_grants.py)."""

    @property
    def full_admin(self) -> bool:
        """Return True for an admin who can open everything: a limited token runs no daemon."""
        return self.role == "admin" and not self.paths

    def as_dict(self, *, secret: bool = False) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "name": self.name,
            "role": self.role,
            "created_at": round(self.created_at, 3),
        }
        if self.enabled_at:
            payload["enabled_at"] = round(self.enabled_at, 3)
        if self.old_until:
            payload["old_until"] = round(self.old_until, 3)
        if self.paths:
            payload["paths"] = list(self.paths)
        if self.grants:
            payload["grants"] = list(self.grants)
        if not secret:
            payload["has_password"] = bool(self.password_hash)
        if secret:
            payload["token_sha256"] = self.token_hash
            if self.password_hash:
                payload["password_scrypt"] = self.password_hash
            if self.old_hash:
                payload["old_token_sha256"] = self.old_hash
        return payload


@dataclass(frozen=True, slots=True)
class Unreadable:
    """One entry of the users file the store cannot use, and why (never a hash)."""

    position: int
    """1 for the first entry of the list; 0 when the file holds no list of users at all."""
    name: str
    """The entry's name when it has a text one, else ''."""
    kind: str
    """'no-list', 'not-a-record', 'missing' (a field), 'invalid' (a value), 'twice' or
    'not-json' (the whole file)."""
    detail: str = ""


def _record(item: dict[str, Any]) -> UserRecord:
    """Return one entry as a record; KeyError or ValueError when it cannot be used."""
    return UserRecord(
        name=validate_name(item["name"]),
        role=validate_role(item["role"]),
        token_hash=str(item["token_sha256"]),
        created_at=float(item.get("created_at", 0.0)),
        enabled_at=float(item.get("enabled_at", 0.0)),
        old_hash=str(item.get("old_token_sha256", "")),
        old_until=float(item.get("old_until", 0.0)),
        password_hash=str(item.get("password_scrypt", "")),
        paths=clean_paths(item.get("paths", [])),  # a damaged limit is no "no limit"
        grants=clean_grants(item.get("grants", [])),
    )


def read_records(raw: Any) -> tuple[dict[str, UserRecord], list[Unreadable]]:
    """Return (the usable users by name, every entry that could not be used and why).

    Anything unusable is reported, never dropped silently: a file that lost an admin's record
    must not look like a file that never had one. A name listed twice counts too (the first
    record is the one the store uses).
    """
    items = raw.get("users", []) if isinstance(raw, dict) else None
    if not isinstance(items, list):
        return {}, [Unreadable(0, "", "no-list")]
    users: dict[str, UserRecord] = {}
    bad: list[Unreadable] = []
    for position, item in enumerate(items, start=1):
        name = item.get("name") if isinstance(item, dict) else None
        name = name[:40] if isinstance(name, str) else ""
        if not isinstance(item, dict):
            bad.append(Unreadable(position, "", "not-a-record"))
            continue
        try:
            record = _record(item)
        except KeyError as exc:
            bad.append(Unreadable(position, name, "missing", str(exc.args[0])))
            continue
        except (TypeError, ValueError, AttributeError) as exc:
            bad.append(Unreadable(position, name, "invalid", str(exc)[:120]))
            continue
        if record.name in users:  # a doubled name: the first record wins, the file is damaged
            bad.append(Unreadable(position, name, "twice"))
            continue
        users[record.name] = record
    return users, bad


def parse_records(raw: Any) -> tuple[dict[str, UserRecord], int]:
    """Return (the usable users by name, how many entries could not be used); see above."""
    users, bad = read_records(raw)
    return users, len(bad)


def records_text(users: Iterable[UserRecord]) -> str:
    """Return the users file's text for *users*, the one format every writer uses."""
    payload = {"schema": 1, "users": [user.as_dict(secret=True) for user in users]}
    return json.dumps(payload, indent=2, sort_keys=True) + "\n"


def damaged_message(path: Any, skipped: int) -> str:
    """Say which file holds unreadable records and how a person repairs it."""
    return (
        f"{path} holds {skipped} record(s) that cannot be read (a missing or bad field, or a "
        "name listed twice); nothing is written to it until it is repaired: 'kdx users repair' "
        "shows what it keeps, keeps the original aside and writes the readable records back"
    )
