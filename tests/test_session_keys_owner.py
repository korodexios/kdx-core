"""Owner sessions are keyed by data/owner.key; a user's by token and password."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from kdx_core.kernel import session_keys
from kdx_core.kernel.owner_secret import owner_secret, shared_base
from kdx_core.kernel.ui_session import caller_for, mint, signing_key
from kdx_core.kernel.user_passwords import set_password
from kdx_core.kernel.users import UserStore


def _server(tmp_path: Path, token: str, source: str) -> SimpleNamespace:
    return SimpleNamespace(
        users=UserStore(tmp_path / "users.json"), discovery_token=token, token_source=source
    )


def _owner_value(server: SimpleNamespace) -> str:
    return mint("owner", signing_key("owner", shared_base(server), server.users), 3600)


def test_an_owner_session_survives_a_new_ephemeral_token(tmp_path: Path) -> None:
    first, second = _server(tmp_path, "t1", "ephemeral"), _server(tmp_path, "t2", "ephemeral")
    value = _owner_value(first)
    caller = caller_for(value, shared_base(second), second.users)
    assert caller is not None and caller.role == "admin"


def test_a_changed_static_token_signs_the_owner_out(tmp_path: Path) -> None:
    first, second = _server(tmp_path, "t1", "static"), _server(tmp_path, "t2", "static")
    value = _owner_value(first)
    assert caller_for(value, shared_base(first), first.users) is not None
    assert caller_for(value, shared_base(second), second.users) is None


def test_a_new_password_signs_the_user_out_everywhere(tmp_path: Path) -> None:
    users = UserStore(tmp_path / "users.json")
    users.add("ana", "operator", password="first password 1")
    value = mint("ana", signing_key("ana", "", users), 3600)
    assert caller_for(value, "", users) is not None
    set_password(users, "ana", "second password 2")
    assert caller_for(value, "", users) is None


def test_a_rotated_token_signs_the_user_out(tmp_path: Path) -> None:
    users = UserStore(tmp_path / "users.json")
    users.add("ana", "operator")
    value = mint("ana", signing_key("ana", "", users), 3600)
    users.rotate("ana")
    assert caller_for(value, "", users) is None


def test_deleting_owner_key_signs_the_owner_out(tmp_path: Path) -> None:
    server = _server(tmp_path, "t1", "ephemeral")
    value = _owner_value(server)
    (tmp_path / "owner.key").unlink()
    assert caller_for(value, shared_base(server), server.users) is None
    assert len(owner_secret(server.users)) == 32


def test_without_a_store_the_secret_lives_with_the_process() -> None:
    assert owner_secret(None) == owner_secret(None)


def test_an_unwritable_data_dir_keeps_one_secret_for_the_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(path: Path, data: bytes) -> None:
        raise OSError("read-only")

    monkeypatch.setitem(session_keys._IO, "write", refuse)
    session_keys.forget()
    users = UserStore(tmp_path / "users.json")
    assert owner_secret(users) == owner_secret(users)
    assert not (tmp_path / "owner.key").exists()


def test_forgetting_the_keys_forgets_the_cached_owner_secret(tmp_path: Path) -> None:
    users = UserStore(tmp_path / "users.json")
    first = owner_secret(users)
    (tmp_path / "owner.key").write_bytes(b"x" * 32)
    session_keys.forget()
    assert owner_secret(users) == b"x" * 32 != first


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes")
def test_owner_key_is_private(tmp_path: Path) -> None:
    owner_secret(UserStore(tmp_path / "users.json"))
    assert (tmp_path / "owner.key").stat().st_mode & 0o777 == 0o600
