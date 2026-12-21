"""What an independent review found in the console's gate: one test per finding."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from korodexios_core.kernel import console_access
from korodexios_core.kernel.chassis import Chassis
from korodexios_core.kernel.console_access import application_event
from korodexios_core.kernel.ipc_wire import MAX_STREAMS, IpcStaticMount
from korodexios_core.kernel.ui_theme import ThemeStore
from korodexios_core.kernel.users import Caller

from .test_console_port import ports, split  # noqa: F401 - split is a fixture
from .test_console_role import Feed, Socket, add_shop, fetch, people, port_of, rpc, set_role, until
from .test_console_token import TOKEN, build


@pytest.fixture
def chassis(project_root: Path) -> Iterator[Chassis]:
    add_shop(project_root)
    (project_root / "kdx.local.yml").write_text("{}\n", encoding="utf-8")
    extra = {"core.modules.extra_paths": [str(project_root / "modules")]}
    built = build(project_root, **extra)
    yield built
    built.shutdown()


def test_a_mount_marked_for_the_console_asks_for_the_role(chassis: Chassis, tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("private", encoding="utf-8")
    assert chassis.ipc is not None
    chassis.ipc.add_static_dir(
        IpcStaticMount(route_prefix="/books", directory=tmp_path, auth=False, console=True)
    )
    tokens = people(chassis)
    port = port_of(chassis)
    assert fetch(port, "GET", "/books/", tokens["viewer"])[0] == 200
    set_role(chassis, "admin")
    assert fetch(port, "GET", "/books/", tokens["viewer"])[0] == 403
    assert fetch(port, "GET", "/books/")[0] == 401
    assert fetch(port, "GET", "/books/", tokens["admin"])[0] == 200
    assert fetch(port, "GET", "/ui/")[0] == 200  # the sign-in page stays


def test_a_sign_in_is_never_an_event_of_the_project(chassis: Chassis) -> None:
    heard = []
    chassis.bus.subscribe("ui.*", heard.append)
    body = {"name": "nobody", "password": "wrong-password"}
    fetch(port_of(chassis), "POST", "/api/v1/ui/password-login", "", body)
    (event,) = [item for item in heard if item.name == "ui.sign_in"]
    assert event.source == "web_console"

    class ProjectHasUi:  # a project may call a module "ui"
        def get(self, name: str) -> object:
            return chassis.registry.get("shop")

    assert not application_event(ProjectHasUi(), event)


def test_the_main_port_cancels_only_one_s_own_job(split: Chassis) -> None:  # noqa: F811
    console, application = ports(split)
    token = people(split)["operator"]
    body = {"command": "shop", "background": True}
    job = fetch(application, "POST", "/api/v1/rpc", token, body)[1]["job"]["id"]
    ask = {"cancel": job}
    status, answer, _ = fetch(application, "POST", "/api/v1/jobs", TOKEN, ask)
    unknown = fetch(application, "POST", "/api/v1/jobs", TOKEN, {"cancel": "job-999"})
    assert status == unknown[0] == 404 and "shop" not in str(answer).replace(job, "")
    assert fetch(application, "POST", "/api/v1/jobs", token, ask)[0] == 200
    assert fetch(console, "POST", "/api/v1/jobs", TOKEN, ask)[0] == 200


def test_a_token_for_the_socket_runs_no_command(chassis: Chassis) -> None:
    assert chassis.users is not None
    token = chassis.users.add("bot", "operator", paths=["/api/v1/ws"])
    wire = Socket(port_of(chassis), token)
    try:
        wire.send({"type": "rpc", "id": 7, "command": "shop"})
        assert until(lambda: any(r.get("id") == 7 for r in wire.replies))
        answer = next(r for r in wire.replies if r.get("id") == 7)
        assert answer["type"] == "error" and "does not open /api/v1/rpc" in answer["error"]
    finally:
        wire.close()


def test_a_limited_admin_makes_no_unlimited_one(chassis: Chassis) -> None:
    assert chassis.users is not None
    token = chassis.users.add("bot", "admin", paths=["/api/v1/rpc"])
    for command, args in (
        ("ui users add", {"argv": ["eve", "--role", "admin"], "password": "long-enough-1"}),
        ("ui users role", {"argv": ["bot", "viewer"]}),
        ("ui users passwd", {"argv": ["bot"], "password": "long-enough-1"}),
        ("ui users remove", {"argv": ["bot"]}),
    ):
        status, answer = rpc(chassis, token, command, args=args)
        assert "manages no people" in str(answer), (command, status, answer)
    assert [user.name for user in chassis.users.users()] == ["bot"]


def test_other_people_s_feeds_leave_room_for_an_admin(
    chassis: Chassis, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert console_access.stream_slots() == MAX_STREAMS  # in a terminal
    monkeypatch.setattr(console_access, "MAX_STREAMS", 8)
    tokens, port = people(chassis), port_of(chassis)
    feeds = [Feed(port, "/api/v1/events", tokens["viewer"]) for _ in range(7)]
    try:
        assert fetch(port, "GET", "/api/v1/events", tokens["viewer"])[0] == 503
        feeds.append(Feed(port, "/api/v1/events", tokens["admin"]))
        assert fetch(port, "GET", "/api/v1/events", tokens["admin"])[0] == 503
    finally:
        for feed in feeds:
            feed.close()


def test_a_themes_folder_nobody_can_read_leaves_the_built_in_ones(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(self: Path) -> Iterator[Path]:
        raise PermissionError("no")

    monkeypatch.setattr(Path, "iterdir", refuse)
    found, problems = ThemeStore(tmp_path).themes()
    assert "graphite" in found and problems == [
        "the project themes cannot be read: PermissionError"
    ]


def test_a_limited_admin_lifts_no_limit_by_a_setting(chassis: Chassis) -> None:
    assert chassis.users is not None
    token = chassis.users.add("bot", "admin", paths=["/api/v1/ui/config", "/api/v1/rpc"])
    port, path = port_of(chassis), "/api/v1/ui/config/edit"
    for key in ("core.ipc.token", "core.ui.console_role", "modules.web_console.theme"):
        status, answer, _ = fetch(port, "POST", path, token, {"set": {key: "admin"}})
        assert status == 400 and "changes no settings" in answer["error"], key
    status, _, _ = fetch(port, "POST", path, TOKEN, {"set": {"core.ui.console_role": "admin"}})
    assert status == 200
    chassis.users.add("boss", "viewer")
    asked = {"argv": ["amber", "--user", "boss"]}
    assert rpc(chassis, token, "ui theme set", args=asked)[0] == 403


def test_a_theme_file_that_cannot_be_read_is_named_without_its_path(tmp_path: Path) -> None:
    (tmp_path / "broken.css").write_bytes(b"\xff\xfe")
    _, problems = ThemeStore(tmp_path).themes()
    assert problems == ["broken.css: cannot be read (UnicodeDecodeError)"]


def test_a_limited_admin_makes_no_sign_in_link_for_anybody_else(chassis: Chassis) -> None:
    assert chassis.users is not None
    chassis.users.add("boss", "admin")
    port, path = port_of(chassis), "/api/v1/ui/login-code"
    for number, limit in enumerate((path, "/api/v1/ui")):
        token = chassis.users.add(f"bot{number}", "admin", paths=[limit])
        for name in ("owner", "boss"):
            status, answer, _ = fetch(port, "POST", path, token, {"user": name})
            assert status == 403 and "code" not in answer, (limit, name)
    assert fetch(port, "POST", path, TOKEN, {"user": "boss"})[0] == 200


def test_a_full_admin_is_one_without_a_limit() -> None:
    assert Caller("boss", "admin", "user").full_admin
    assert not Caller("bot", "admin", "user", ("/api/v1/shop",)).full_admin
    assert not Caller("eve", "operator", "user").full_admin


def test_nothing_asks_for_the_role_alone_before_acting_for_others() -> None:
    """A new ``caller.allows("admin")`` must be looked at: is it ``caller.full_admin``?"""
    root = Path(console_access.__file__).resolve().parents[1]
    found = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*.py")
        if 'allows("admin")' in path.read_text(encoding="utf-8")
    }
    # the audit log: reading what the listed path itself holds; users.py: the property's text
    assert found == {"kernel/users.py", "modules/web_console/module.py"}
