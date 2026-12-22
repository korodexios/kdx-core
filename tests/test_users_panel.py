"""The Users screen: admins add people, set passwords and change roles from the browser."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from kdx_core.kernel.chassis import Chassis
from kdx_core.kernel.ipc import TOKEN_HEADER
from kdx_core.kernel.ui_manifest import build_manifest
from kdx_core.kernel.user_passwords import check_password
from kdx_core.modules.web_console.users_screen import USERS_PATH

from .test_console_token import TOKEN, build, call

SECRET = "tangerine-mountain-91"
OTHER = "violet-harbour-77"


@pytest.fixture
def chassis(project_root: Path) -> Iterator[Chassis]:
    built = build(project_root)
    yield built
    built.shutdown()


def _tokens(chassis: Chassis) -> dict[str, dict[str, str]]:
    assert chassis.ipc is not None and chassis.ipc.users is not None
    store = chassis.ipc.users
    return {
        name: {TOKEN_HEADER: store.add(name, role)}
        for name, role in (("boss", "admin"), ("eve", "viewer"), ("olga", "operator"))
    } | {"owner": {TOKEN_HEADER: TOKEN}}


def _run(chassis: Chassis, who: dict[str, str], command: str, argv: list[str], **named: Any) -> Any:
    body = {"command": command, "args": {"argv": argv, **named}}
    return call(chassis, "POST", "/api/v1/rpc", who, body)


def _area(chassis: Chassis, who: dict[str, str]) -> dict[str, Any] | None:
    status, manifest, _ = call(chassis, "GET", "/api/v1/ui/manifest", who)
    assert status == 200
    found = [m for m in manifest["modules"] if m["module"] == "web_console"]
    return found[0] if found else None


def test_the_manifest_holds_the_users_panels_for_an_admin(chassis: Chassis) -> None:
    who = _tokens(chassis)
    area = _area(chassis, who["boss"])
    assert area is not None
    panels = {panel["id"]: panel for panel in area["panels"]}
    assert panels["people"]["type"] == "table"
    actions = {action["id"]: action for action in panels["people"]["actions"]}
    assert actions["passwd"]["secret"] == "password"
    assert actions["remove"]["danger"] is True
    assert {"viewer", "operator", "admin"} <= {a["id"] for a in actions.values()}
    assert panels["add"]["command"] == "ui users add"
    assert panels["add"]["fields"]["password"]["kind"] == "password"
    _, manifest, _ = call(chassis, "GET", "/api/v1/ui/manifest", who["boss"])
    assert [i for i in manifest["issues"] if i["module"] == "web_console"] == []


def test_a_viewer_and_an_operator_see_no_users_area(chassis: Chassis) -> None:
    who = _tokens(chassis)
    assert _area(chassis, who["eve"]) is None
    assert _area(chassis, who["olga"]) is None
    assert _area(chassis, who["owner"]) is not None


def test_ui_manifest_json_holds_the_panel(
    chassis: Chassis, capsys: pytest.CaptureFixture[str]
) -> None:
    from kdx_core.cli.entry import main

    assert chassis.paths.root is not None
    code = main(["--home", str(chassis.paths.root), "--no-log-file", "ui", "manifest", "--json"])
    assert code == 0
    text = capsys.readouterr().out
    assert '"people"' in text


def test_the_list_needs_an_admin_and_shows_people_without_secrets(chassis: Chassis) -> None:
    who = _tokens(chassis)
    assert call(chassis, "GET", USERS_PATH, who["eve"])[0] == 403
    assert call(chassis, "GET", USERS_PATH, who["olga"])[0] == 403
    assert chassis.ipc is not None and chassis.ipc.users is not None
    _run(chassis, who["boss"], "ui users passwd", ["eve"], password=SECRET)
    status, data, _ = call(chassis, "GET", USERS_PATH, who["boss"])
    assert status == 200
    rows = {row["name"]: row for row in data["users"]}
    assert set(rows) == {"boss", "eve", "olga"}  # the shared owner token is not a row
    assert rows["eve"]["has_password"] is True and rows["olga"]["has_password"] is False
    assert rows["eve"]["password"] == "set" and rows["olga"]["password"] == "not set"
    assert "scrypt" not in json.dumps(data) and SECRET not in json.dumps(data)


def test_adding_a_person_sets_the_password_and_never_echoes_it(chassis: Chassis) -> None:
    who = _tokens(chassis)
    status, data, _ = _run(
        chassis, who["boss"], "ui users add", ["anna", "--role", "operator"], password=SECRET
    )
    assert status == 200 and data["result"]["exit_code"] == 0
    assert SECRET not in json.dumps(data)
    store = chassis.ipc.users  # type: ignore[union-attr]
    assert store.get("anna").role == "operator"  # type: ignore[union-attr]
    assert check_password(store, "anna", SECRET) is not None
    status, who_am_i, _ = call(
        chassis, "POST", "/api/v1/ui/password-login", {}, {"name": "anna", "password": SECRET}
    )
    assert status == 200, who_am_i


def test_the_password_reaches_no_audit_log_job_or_event_line(
    chassis: Chassis, project_root: Path
) -> None:
    who = _tokens(chassis)
    seen: list[Any] = []
    chassis.bus.subscribe("*", seen.append)
    _run(chassis, who["boss"], "ui users add", ["anna"], password=SECRET)
    body = {
        "command": "ui users passwd",
        "args": {"argv": ["anna"], "password": OTHER},
        "background": True,
    }
    status, started, _ = call(chassis, "POST", "/api/v1/rpc", who["boss"], body)
    assert status == 202
    _, job, _ = call(chassis, "GET", f"/api/v1/jobs?id={started['job']['id']}", who["boss"])
    assert SECRET not in json.dumps(job) and OTHER not in json.dumps(job)
    chassis.shutdown()
    audit = [p for p in project_root.rglob("*") if p.is_file() and "audit" in p.name]
    assert audit and "ui users add" in audit[0].read_text(encoding="utf-8")
    for path in project_root.rglob("*"):
        if path.is_file() and path.suffix in {".jsonl", ".log", ".json", ".txt", ".yml"}:
            text = path.read_text(encoding="utf-8", errors="replace")
            assert SECRET not in text and OTHER not in text, path
    assert SECRET not in repr(seen) and OTHER not in repr(seen)


def test_a_weak_password_is_refused_without_creating_the_person(chassis: Chassis) -> None:
    who = _tokens(chassis)
    status, data, _ = _run(chassis, who["boss"], "ui users add", ["anna"], password="short")
    assert status == 200 and data["result"]["exit_code"] != 0
    assert "at least 8 characters" in data["result"]["output"]
    assert chassis.ipc.users.get("anna") is None  # type: ignore[union-attr]


def test_adding_needs_a_password_because_the_token_is_not_shown(chassis: Chassis) -> None:
    who = _tokens(chassis)
    _, data, _ = _run(chassis, who["boss"], "ui users add", ["anna"])
    assert data["result"]["exit_code"] != 0
    assert chassis.ipc.users.get("anna") is None  # type: ignore[union-attr]


def test_only_an_admin_may_run_the_users_commands(chassis: Chassis) -> None:
    who = _tokens(chassis)
    for name in ("eve", "olga"):
        status, data, _ = _run(chassis, who[name], "ui users add", ["x1"], password=SECRET)
        assert status == 403, data
    assert chassis.ipc.users.get("x1") is None  # type: ignore[union-attr]


def test_a_role_changes_and_an_unknown_person_is_named(chassis: Chassis) -> None:
    who = _tokens(chassis)
    _, data, _ = _run(chassis, who["boss"], "ui users role", ["eve", "operator"])
    assert data["result"]["exit_code"] == 0
    assert chassis.ipc.users.get("eve").role == "operator"  # type: ignore[union-attr]
    _, data, _ = _run(chassis, who["boss"], "ui users role", ["nobody", "viewer"])
    assert data["result"]["exit_code"] != 0 and "nobody" in data["result"]["output"]


def test_an_admin_cannot_remove_themselves(chassis: Chassis) -> None:
    who = _tokens(chassis)
    _run(chassis, who["boss"], "ui users role", ["olga", "admin"])
    _, data, _ = _run(chassis, who["boss"], "ui users remove", ["boss"])
    assert data["result"]["exit_code"] != 0 and "yourself" in data["result"]["output"]
    assert chassis.ipc.users.get("boss") is not None  # type: ignore[union-attr]


def test_the_last_admin_cannot_be_demoted_or_removed(chassis: Chassis) -> None:
    who = _tokens(chassis)
    _, data, _ = _run(chassis, who["owner"], "ui users role", ["boss", "viewer"])
    assert data["result"]["exit_code"] != 0 and "last admin" in data["result"]["output"]
    _, data, _ = _run(chassis, who["owner"], "ui users remove", ["boss"])
    assert data["result"]["exit_code"] != 0 and "last admin" in data["result"]["output"]
    assert chassis.ipc.users.get("boss").role == "admin"  # type: ignore[union-attr]
    _run(chassis, who["owner"], "ui users role", ["olga", "admin"])
    _, data, _ = _run(chassis, who["owner"], "ui users remove", ["boss"])
    assert data["result"]["exit_code"] == 0
    assert chassis.ipc.users.get("boss") is None  # type: ignore[union-attr]


def _cookie(chassis: Chassis, name: str, password: str) -> dict[str, str]:
    status, _, response = call(
        chassis, "POST", "/api/v1/ui/password-login", {}, {"name": name, "password": password}
    )
    assert status == 200
    return {"Cookie": (response.getheader("Set-Cookie") or "").split(";", 1)[0]}


def _who(chassis: Chassis, headers: dict[str, str]) -> str | None:
    """Return the name the daemon knows the caller by; None when it is not signed in."""
    status, data, _ = call(chassis, "GET", "/api/v1/whoami", headers)
    assert status == 200
    return data["name"]  # type: ignore[no-any-return]


def test_a_removed_person_and_a_new_password_end_old_sessions(chassis: Chassis) -> None:
    who = _tokens(chassis)
    assert chassis.ipc is not None and chassis.ipc.users is not None
    token = {TOKEN_HEADER: chassis.ipc.users.add("dora", "viewer", SECRET)}
    old = _cookie(chassis, "dora", SECRET)
    assert _who(chassis, old) == "dora"
    _run(chassis, who["boss"], "ui users passwd", ["dora"], password=OTHER)
    assert _who(chassis, old) is None  # the old session ended
    assert _who(chassis, token) == "dora"  # the token is not a session
    fresh = _cookie(chassis, "dora", OTHER)
    assert _who(chassis, fresh) == "dora"
    _, data, _ = _run(chassis, who["boss"], "ui users remove", ["dora"])
    assert data["result"]["exit_code"] == 0
    assert _who(chassis, fresh) is None
    assert _who(chassis, token) is None
    status, _, _ = call(
        chassis, "POST", "/api/v1/ui/password-login", {}, {"name": "dora", "password": OTHER}
    )
    assert status == 401
    _, data, _ = _run(chassis, who["boss"], "ui users passwd", ["boss"], password="x")
    assert data["result"]["exit_code"] != 0


def test_the_manifest_reads_a_secret_action_and_a_password_field() -> None:
    declared = {
        "title": "People",
        "panels": [
            {
                "id": "t",
                "type": "table",
                "source": "/api/v1/people",
                "path": "people",
                "role": "admin",
                "actions": [
                    {
                        "id": "pw",
                        "command": "x y",
                        "args": {"name": "{name}"},
                        "secret": "password",
                    },
                    {"id": "bad", "command": "x y", "secret": "Not A Name"},
                ],
            },
            {
                "id": "f",
                "type": "form",
                "command": "x y",
                "fields": {"password": {"kind": "password"}},
            },
        ],
    }
    manifest = build_manifest([("m", declared)])
    panels = {p["id"]: p for p in manifest["modules"][0]["panels"]}
    assert panels["t"]["role"] == "admin"
    assert [a["id"] for a in panels["t"]["actions"]] == ["pw"]
    assert panels["t"]["actions"][0]["secret"] == "password"
    assert panels["f"]["fields"]["password"]["kind"] == "password"
    assert any("secret" in issue["message"] for issue in manifest["issues"])
