"""The owner's lasting session secret: random bytes in ``data/owner.key``, next to users.json.

Like ``data/session.key`` it is a plain owner-only file (0600, in the owner-only ``data/``
folder), not encrypted: whoever can read files as the daemon's user can mint the owner's
sessions, exactly as they could read the token itself. The file permissions are the protection.

The shared token may be new on every start (``token_source`` "ephemeral"), so it cannot key
the owner's sessions: a restart would sign the owner out. The sessions are keyed by this
secret instead; a *static* token still takes part, so changing it signs the owner out.
Deleting ``data/owner.key`` (then restarting) signs the owner out too. Backups never carry
the file (``modules/backup_engine/withheld.py``).
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from pathlib import Path
from typing import Any

from .session_keys import SECRET_BYTES, lasting_secret
from .users import UserStore, hash_token

OWNER_FILE = "owner.key"
_PROCESS_SECRET = secrets.token_bytes(SECRET_BYTES)
"""Used only without a user store: such sessions end with the process."""


def owner_secret(users: UserStore | None) -> bytes:
    """Return the owner's secret; make and keep it the first time."""
    if users is None:
        return _PROCESS_SECRET
    return lasting_secret(Path(users.path).with_name(OWNER_FILE))


def shared_base(server: Any) -> str:
    """Return what keys the owner's sessions: the secret, plus the token only when it is static."""
    users = getattr(server, "users", None)
    base = hmac.new(owner_secret(users), b"owner", hashlib.sha256).hexdigest()
    if str(getattr(server, "token_source", "")) == "static":
        token = str(getattr(server, "discovery_token", "") or "")
        return f"{base}:{hash_token(token)}"
    return base
