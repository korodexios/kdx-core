"""What a caller showed to be let in, so that nothing they open outlives it.

A token rotated out keeps working for its grace, a session lives until its person's token or
password changes. Whatever a caller opens with one of them - a console session, a sign-in code,
a WebSocket, an event feed - must end when it does. ``identify`` therefore notes the proof on the
caller (``Caller.proof``: kept in memory, never shown), and this module says whether it still holds.
"""

from __future__ import annotations

import time

from .user_records import UserRecord

GRACE = "grace"
"""First word of the proof of a token that was rotated out, and of a session made with it."""


def credentials_of(user: UserRecord) -> str:
    """Return what a session of *user* stands on: the token and the password, as stored."""
    return f"{user.token_hash}:{user.password_hash}"


def grace_credentials(user: UserRecord, now: float | None = None) -> str:
    """Return what a session made with the rotated-out token stands on; '' once its grace ended."""
    if not user.old_hash or (time.time() if now is None else now) >= user.old_until:
        return ""
    return f"{GRACE}:{user.old_hash}:{user.password_hash}"


def token_proof(user: UserRecord, *, old: bool = False) -> str:
    """Return the proof of a caller who presented a token of *user* (*old*: the rotated-out one)."""
    return f"{GRACE}-token:{user.old_hash}" if old else f"token:{user.token_hash}"


def in_grace(proof: str) -> bool:
    """Return True when *proof* rests on a token that was rotated out."""
    return proof.startswith(GRACE)


def holds(proof: str, user: UserRecord) -> bool:
    """Return True while *proof* still lets its caller in as *user*."""
    grace = grace_credentials(user)
    return proof in {token_proof(user), credentials_of(user)} or (
        bool(grace) and proof in {token_proof(user, old=True), grace}
    )
