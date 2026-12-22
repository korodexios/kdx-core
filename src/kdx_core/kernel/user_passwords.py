"""Passwords of named users: set one, check one, and tell whether anyone can administer."""

from __future__ import annotations

from .passwords import check_strength, dummy_hash, hash_password, verify_password
from .users import UserRecord, UserStore

NOT_FOR_OWNER = "the shared token has no password; create a user"


def set_password(store: UserStore, name: str, password: str) -> UserRecord:
    """Store the scrypt hash of *password* for *name*; PasswordError if its length is off."""
    return store.update(name, password_hash=hash_password(check_strength(password)))


def check_password(store: UserStore, name: str, password: str) -> UserRecord | None:
    """Return the user when *password* is theirs; always runs exactly one scrypt verify."""
    user = store.get(name)
    stored = user.password_hash if user is not None else ""
    ok = verify_password(password, stored or dummy_hash())
    return user if user is not None and stored and ok else None


def has_admin(store: UserStore) -> bool:
    """True when at least one stored user holds the admin role, with or without a password."""
    return any(user.role == "admin" for user in store.users())
