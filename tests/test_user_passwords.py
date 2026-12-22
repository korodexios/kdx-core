"""Passwords stored on users."""

from __future__ import annotations

import json

import pytest

from kdx_core.kernel import user_passwords
from kdx_core.kernel.passwords import PasswordError
from kdx_core.kernel.user_passwords import check_password, has_admin, set_password
from kdx_core.kernel.users import UserError, UserStore


def test_a_password_set_by_the_admin_signs_the_user_in(tmp_path):
    store = UserStore(tmp_path / "users.json")
    store.add("ana", "operator")
    set_password(store, "ana", "long enough")
    found = check_password(store, "ana", "long enough")
    assert found is not None and found.name == "ana"
    assert check_password(store, "ana", "wrong one!") is None


def test_users_json_never_holds_the_password_in_clear(tmp_path):
    store = UserStore(tmp_path / "users.json")
    store.add("ana", "viewer", password="sekret-heslo")
    text = (tmp_path / "users.json").read_text()
    assert "sekret-heslo" not in text and "password_scrypt" in text
    public = store.get("ana").as_dict()
    assert public["has_password"] is True
    assert "password_scrypt" not in public
    assert "password_scrypt" in store.get("ana").as_dict(secret=True)


def test_unknown_name_and_passwordless_user_each_cost_one_verify(tmp_path, monkeypatch):
    store = UserStore(tmp_path / "users.json")
    store.add("ana", "viewer")
    calls = []
    real = user_passwords.verify_password
    monkeypatch.setattr(
        user_passwords, "verify_password", lambda p, s: calls.append(s) or real(p, s)
    )
    assert check_password(store, "nobody", "long enough") is None
    assert len(calls) == 1
    assert check_password(store, "ana", "long enough") is None
    assert len(calls) == 2
    set_password(store, "ana", "long enough")
    assert check_password(store, "ana", "long enough") is not None
    assert len(calls) == 3


def test_has_admin_counts_token_only_admins(tmp_path):
    store = UserStore(tmp_path / "users.json")
    assert has_admin(store) is False
    store.add("viewer1", "viewer")
    assert has_admin(store) is False
    store.add("root1", "admin")
    assert has_admin(store) is True


def test_a_users_json_without_passwords_still_loads(tmp_path):
    path = tmp_path / "users.json"
    path.write_text(
        json.dumps(
            {
                "schema": 1,
                "users": [
                    {"name": "ana", "role": "admin", "token_sha256": "ab", "created_at": 1.0},
                    {"name": "bo", "role": "viewer", "token_sha256": "cd", "created_at": 2.0},
                ],
            }
        )
    )
    store = UserStore(path)
    assert [u.password_hash for u in store.users()] == ["", ""]
    assert store.get("ana").as_dict()["has_password"] is False


def test_password_rules_and_unknown_names(tmp_path):
    store = UserStore(tmp_path / "users.json")
    store.add("ana", "viewer")
    with pytest.raises(PasswordError):
        set_password(store, "ana", "short")
    with pytest.raises(PasswordError):
        store.add("bo", "viewer", password="short")
    assert store.get("bo") is None
    with pytest.raises(UserError):
        set_password(store, "ghost", "long enough")
    with pytest.raises(UserError):
        store.update("ghost", role="admin")


def test_a_password_survives_other_edits(tmp_path):
    store = UserStore(tmp_path / "users.json")
    store.add("ana", "viewer", password="long enough")
    store.set_role("ana", "admin")
    store.rotate("ana")
    assert check_password(UserStore(tmp_path / "users.json"), "ana", "long enough") is not None
