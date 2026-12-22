"""The console's session cookie is signed with the daemon's own secret, kept across restarts.

Before, the signing key was the token hash stored in users.json: anyone who could read that
file (a backup, a copied data directory) could mint a valid session cookie for any user
without knowing the token. Now the key mixes a random secret in data/session.key (owner-only)
with that hash. A restart keeps the person signed in; rotating a token still ends its sessions.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from kdx_core.kernel import session_keys
from kdx_core.kernel.ui_session import caller_for, mint, signing_key
from kdx_core.kernel.users import UserStore


def test_users_json_alone_cannot_forge_a_session(tmp_path: Path) -> None:
    users = UserStore(tmp_path / "users.json")
    users.add("ana", "admin")
    stolen = users.get("ana").token_hash  # type: ignore[union-attr]
    forged = mint("ana", stolen, 3600)
    assert caller_for(forged, "", users) is None
    genuine = mint("ana", signing_key("ana", "", users), 3600)
    assert caller_for(genuine, "", users).name == "ana"  # type: ignore[union-attr]


def test_a_session_survives_a_restart_and_ends_with_its_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    users = UserStore(tmp_path / "users.json")
    users.add("ana", "operator")
    value = mint("ana", signing_key("ana", "", users), 3600)
    session_keys.forget()  # a new process: nothing in memory
    again = UserStore(tmp_path / "users.json")
    assert caller_for(value, "", again).role == "operator"  # type: ignore[union-attr]
    secret = tmp_path / "session.key"
    assert secret.is_file() and session_keys.ring(secret)
    if os.name != "nt":
        assert secret.stat().st_mode & 0o077 == 0  # owner-only
    again.rotate("ana")
    assert caller_for(value, "", again) is None


def test_the_owner_session_follows_the_shared_token(tmp_path: Path) -> None:
    users = UserStore(tmp_path / "users.json")
    value = mint("owner", signing_key("owner", "shared-1", users), 3600)
    assert caller_for(value, "shared-1", users).role == "admin"  # type: ignore[union-attr]
    assert caller_for(value, "shared-2", users) is None  # a new shared token ends it
