"""A users file with records that cannot be read is never written over.

Writing it back would drop those records for good; if one of them was the only admin, the
daemon would then believe no admin ever existed and open first-account setup again.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from kdx_core.kernel.user_names import UsersDamaged
from kdx_core.kernel.user_passwords import set_password
from kdx_core.kernel.users import UserStore
from kdx_core.modules.web_console.first_account import SETUP_PATH
from kdx_core.modules.web_console.password_change import PASSWORD_CHANGE_PATH
from kdx_core.modules.web_console.password_login import (
    PASSWORD_LOGIN_PATH,
    SIGN_IN_INFO_PATH,
)

from .test_console_token import build, call

OLD = "correct horse battery"
NEW = "another staple clip"


def _store(tmp_path: Path, *, admin_role: str = "Admin", duplicate: bool = False) -> UserStore:
    """A store with a readable viewer 'bob' and a damaged or doubled admin record."""
    store = UserStore(tmp_path / "users.json")
    store.add("bob", "viewer")
    store.add("ada", "admin")
    document = json.loads(store.path.read_text())
    admin = next(item for item in document["users"] if item["name"] == "ada")
    if duplicate:
        document["users"].append(dict(admin, role="viewer"))
    else:
        admin["role"] = admin_role
    store.path.write_text(json.dumps(document))
    return store


WRITERS: dict[str, Callable[[UserStore], Any]] = {
    "add": lambda store: store.add("cleo", "viewer"),
    "add_unless_admin": lambda store: store.add("cleo", "admin", OLD, unless_admin=True),
    "remove": lambda store: store.remove("bob"),
    "rotate": lambda store: store.rotate("bob"),
    "set_role": lambda store: store.set_role("bob", "operator"),
    "update": lambda store: store.update("bob", enabled_at=1.0),
    "enable": lambda store: store.enable("bob"),
    "set_password": lambda store: set_password(store, "bob", NEW),
}


@pytest.mark.parametrize("writer", sorted(WRITERS))
def test_every_writer_refuses_a_damaged_file_and_leaves_it_alone(
    tmp_path: Path, writer: str
) -> None:
    store = _store(tmp_path)
    before = store.path.read_text()
    with pytest.raises(UsersDamaged) as raised:
        WRITERS[writer](store)
    message = str(raised.value)
    assert str(store.path) in message
    assert "1 record" in message and "repair" in message
    assert store.path.read_text() == before
    assert store.skipped == 1


@pytest.mark.parametrize("writer", sorted(WRITERS))
def test_a_doubled_name_counts_as_unreadable_and_blocks_writes(tmp_path: Path, writer: str) -> None:
    store = _store(tmp_path, duplicate=True)
    names = [user.name for user in store.users()]
    assert names == ["ada", "bob"] and store.skipped == 1
    kept = store.get("ada")
    assert kept is not None and kept.role == "admin", "the first record wins"
    before = store.path.read_text()
    with pytest.raises(UsersDamaged):
        WRITERS[writer](store)
    assert store.path.read_text() == before


def test_writes_work_again_once_the_file_is_repaired(tmp_path: Path) -> None:
    store = _store(tmp_path)
    document = json.loads(store.path.read_text())
    for item in document["users"]:
        item["role"] = item["role"].lower()
    store.path.write_text(json.dumps(document))
    store.rotate("bob")
    assert store.skipped == 0 and {user.name for user in store.users()} == {"ada", "bob"}


def test_a_viewers_password_change_over_a_damaged_admin_is_refused_and_setup_stays_shut(
    project_root: Path,
) -> None:
    built = build(project_root)
    try:
        assert built.ipc is not None and built.ipc.users is not None
        users = built.ipc.users
        users.add("bob", "viewer")
        set_password(users, "bob", OLD)
        users.add("ada", "admin")
        status, _, response = call(
            built, "POST", PASSWORD_LOGIN_PATH, {}, {"name": "bob", "password": OLD}
        )
        assert status == 200
        cookie = (response.getheader("Set-Cookie") or "").split(";", 1)[0]
        document = json.loads(users.path.read_text())
        next(item for item in document["users"] if item["name"] == "ada")["role"] = "Admin"
        users.path.write_text(json.dumps(document))
        before = users.path.read_text()

        status, data, _ = call(
            built, "POST", PASSWORD_CHANGE_PATH, {"Cookie": cookie}, {"old": OLD, "new": NEW}
        )
        assert status == 503, data
        assert "users.json" in data["error"] and "repair" in data["error"]
        assert OLD not in str(data) and NEW not in str(data)
        assert users.path.read_text() == before
        assert call(built, "GET", SIGN_IN_INFO_PATH)[1]["setup_needed"] is False
        fields = {"name": "eve", "password": OLD}
        assert call(built, "POST", SETUP_PATH, {}, fields)[0] == 503
        assert users.path.read_text() == before
    finally:
        built.shutdown()
