"""Users screen fixes: secret arguments, the last-admin guard in the store, the catalogue rule."""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from kdx_core.kernel.chassis import Chassis
from kdx_core.kernel.cli_contract import CliArgument, CliCommand
from kdx_core.kernel.ui_manifest import build_manifest
from kdx_core.kernel.users import UserError, UserStore
from kdx_core.modules.web_console.describe import describe_argument

from .test_console_token import build
from .test_web_console import console_of


@pytest.fixture
def chassis(project_root: Path) -> Iterator[Chassis]:
    built = build(project_root)
    yield built
    built.shutdown()


def test_the_catalogue_marks_the_password_argument_secret(chassis: Chassis) -> None:
    commands = {c["path"]: c for c in console_of(chassis).catalog()["commands"]}
    for path in ("ui users add", "ui users passwd"):
        flags = {a["dest"]: a["secret"] for a in commands[path]["args"]}
        assert flags["password"] is True and flags["name"] is False
    assert describe_argument(CliArgument(("--api-key",), dest="api_key"))["secret"] is True
    assert describe_argument(CliArgument(("--mode",), dest="mode"))["secret"] is False


def _old_paths(chassis: Chassis) -> set[str]:
    """The catalogue paths under the earlier rule: a hidden command hides its children."""
    found: set[str] = set()

    def visit(command: CliCommand, path: str) -> None:
        if not command.show_in_wizard:
            return
        if command.handler is not None:
            found.add(path)
        for child in command.subcommands:
            visit(child, f"{path} {child.name}")

    for top in chassis.registry.commands():
        visit(top, top.name)
    return found


def test_the_catalogue_differs_from_the_old_rule_by_the_four_users_commands(
    chassis: Chassis,
) -> None:
    new = {c["path"] for c in console_of(chassis).catalog()["commands"]}
    assert new - _old_paths(chassis) == {
        f"ui users {n}" for n in ("add", "passwd", "role", "remove")
    }
    assert _old_paths(chassis) <= new


def test_a_hidden_group_lists_only_the_children_that_show_in_the_wizard(
    chassis: Chassis,
) -> None:
    def leaf(name: str, shown: bool) -> CliCommand:
        return CliCommand(name=name, help=name, handler=lambda r: 0, show_in_wizard=shown)

    group = CliCommand(
        name="hidden-group",
        help="g",
        show_in_wizard=False,
        subcommands=(leaf("kept", True), leaf("dropped", False)),
    )
    commands = chassis.registry.commands()
    chassis.registry.commands = lambda: (*commands, group)  # type: ignore[method-assign]
    paths = {c["path"] for c in console_of(chassis).catalog()["commands"]}
    assert "hidden-group kept" in paths
    assert "hidden-group dropped" not in paths and "hidden-group" not in paths


def _store(tmp_path: Path, *admins: str) -> UserStore:
    store = UserStore(tmp_path / "users.json")
    for name in admins:
        store.add(name, "admin")
    return store


def test_the_store_refuses_to_drop_the_last_admin_when_asked(tmp_path: Path) -> None:
    store = _store(tmp_path, "a")
    with pytest.raises(UserError, match="last admin"):
        store.set_role("a", "viewer", keep_admin=True)
    with pytest.raises(UserError, match="last admin"):
        store.remove("a", keep_admin=True)
    assert store.get("a").role == "admin"  # type: ignore[union-attr]
    store.add("b", "viewer")
    store.remove("b", keep_admin=True)  # not an admin: allowed
    store.set_role("a", "viewer")  # the terminal path stays free
    assert store.get("a").role == "viewer"  # type: ignore[union-attr]


def _race(store: UserStore) -> list[str]:
    """Demote a and remove b at the same moment; return how each of the two ended."""
    barrier = threading.Barrier(2)
    results: list[str] = []

    def act(change: Callable[[], Any]) -> None:
        barrier.wait()
        try:
            change()
        except UserError:
            results.append("refused")
        else:
            results.append("done")

    changes = (
        lambda: store.set_role("a", "viewer", keep_admin=True),
        lambda: store.remove("b", keep_admin=True),
    )
    threads = [threading.Thread(target=act, args=(change,)) for change in changes]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return sorted(results)


def test_two_admins_cannot_remove_each_other_into_zero_admins(tmp_path: Path) -> None:
    for round_ in range(25):
        store = _store(tmp_path / str(round_), "a", "b")
        results = _race(store)
        assert any(u.role == "admin" for u in store.users()), results
        assert results == ["done", "refused"]


def test_a_secret_must_be_a_name_the_masking_knows() -> None:
    def action(secret: str) -> dict[str, Any]:
        return {"id": "go", "command": "x y", "secret": secret}

    declared = {
        "title": "T",
        "panels": [
            {
                "id": "t",
                "type": "table",
                "source": "/api/v1/p",
                "path": "p",
                "actions": [action("password"), action("argv"), action("pin")],
            },
            {
                "id": "f",
                "type": "form",
                "command": "x y",
                "fields": {
                    "argv": {"kind": "password"},
                    "pin": {"kind": "password"},
                    "new_password": {"kind": "password"},
                },
            },
        ],
    }
    manifest = build_manifest([("m", declared)])
    panels = {p["id"]: p for p in manifest["modules"][0]["panels"]}
    assert [a["secret"] for a in panels["t"]["actions"]] == ["password"]
    assert set(panels["f"]["fields"]) == {"new_password"}
    text = " ".join(issue["message"] for issue in manifest["issues"])
    assert "argv" in text and "pin" in text
