"""A token limited to some paths ('kdx users add NAME --only PATH') opens those and no more."""

from __future__ import annotations

import http.client
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from korodexios_core.cli.entry import main
from korodexios_core.kernel.audit import read_audit
from korodexios_core.kernel.chassis import Chassis
from korodexios_core.kernel.ipc import ROUTES
from korodexios_core.kernel.token_paths import clean_paths, opens
from korodexios_core.kernel.user_passwords import set_password
from korodexios_core.kernel.users import UserError, UserStore

from .test_console_role import Feed, Socket, add_shop, fetch, port_of, rpc, until
from .test_console_token import TOKEN, build

BOX = "/api/v1/shop/agent/"


@pytest.fixture
def chassis(project_root: Path) -> Iterator[Chassis]:
    add_shop(project_root)
    built = build(project_root, **{"core.modules.extra_paths": [str(project_root / "modules")]})
    yield built
    built.shutdown()


def limited(chassis: Chassis, *paths: str, role: str = "admin") -> str:
    assert isinstance(chassis.users, UserStore)
    return chassis.users.add("bot", role, paths=paths or (BOX,))


@pytest.mark.parametrize("role", ["viewer", "operator", "admin"])
def test_every_other_path_is_refused_whatever_the_role(chassis: Chassis, role: str) -> None:
    token, port = limited(chassis, role=role), port_of(chassis)
    assert chassis.ipc is not None
    assert fetch(port, "GET", BOX + "box", token)[:2] == (200, {"box": 1})
    assert fetch(port, "GET", "/health", token)[0] == 200
    paths = {*ROUTES, *(route.path for route in chassis.ipc.module_routes())}
    paths |= {"/ui/", "/ui/shell.js", "/", "/api/v1/none"}
    for path in sorted(paths - {"/health", BOX + "box"}):
        for method in ("GET", "POST"):
            status, data, _ = fetch(port, method, path, token, {} if method == "POST" else None)
            assert status == 403, f"{method} {path}: {status}"
            assert "limited" in data["hint"]


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/shop/agent/../stock",
        "/api/v1/shop/agent/%2e%2e/stock",
        "/api/v1/shop/agent/..%2fstock",
        "/api/v1/shop/agent//../stock",
        "/api/v1/shop/agent\\..\\stock",
        "/api/v1/shop/agents",
        "/api/v1/shop/stock?x=/api/v1/shop/agent/",
        "/api/v1/shop/stock#/api/v1/shop/agent/",
        "//api/v1/shop/agent/../../status",
        "/health/../api/v1/status",
        "/HEALTH",
    ],
)
def test_no_spelling_climbs_out(chassis: Chassis, path: str) -> None:
    status, _, _ = fetch(port_of(chassis), "GET", path, limited(chassis))
    assert status in (400, 403), status


def test_not_through_rpc_mcp_or_the_feeds(chassis: Chassis) -> None:
    token, port = limited(chassis), port_of(chassis)
    assert rpc(chassis, token, "shop")[0] == 403
    assert rpc(chassis, token, "shop", background=True)[0] == 403
    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    assert fetch(port, "POST", "/api/v1/mcp", token, call)[0] == 403
    for path in ("/api/v1/events", "/api/v1/ui/events", "/api/v1/ws"):
        assert fetch(port, "GET", path, token)[0] == 403
    assert chassis.audit is not None
    refused = [e for e in read_audit(chassis.audit.path) if "limited token" in str(e["outcome"])]
    assert {e["action"] for e in refused} >= {"rpc", "mcp"}


def test_a_listed_mcp_path_opens_mcp_alone(chassis: Chassis) -> None:
    token, port = limited(chassis, "/api/v1/mcp", role="viewer"), port_of(chassis)
    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    assert fetch(port, "POST", "/api/v1/mcp", token, call)[0] == 200
    assert fetch(port, "GET", "/api/v1/status", token)[0] == 403


def test_a_session_of_a_limited_user_is_limited_too(chassis: Chassis) -> None:
    limited(chassis)
    assert chassis.users is not None and chassis.ipc is not None
    set_password(chassis.users, "bot", "violet-harbour-77")
    port = port_of(chassis)
    status, _, headers = fetch(
        port,
        "POST",
        "/api/v1/ui/password-login",
        "",
        {"name": "bot", "password": "violet-harbour-77"},
    )
    assert status == 200

    link = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    link.request("GET", "/api/v1/status", headers={"Cookie": headers["Set-Cookie"].split(";")[0]})
    assert link.getresponse().status == 403
    link.close()


def test_an_open_feed_ends_when_its_user_is_limited(chassis: Chassis) -> None:
    users, port = chassis.users, port_of(chassis)
    assert users is not None
    token = users.add("eve", "admin")
    feeds = [Feed(port, "/api/v1/events", token), Socket(port, token)]
    try:
        users.update("eve", paths=(BOX.rstrip("/"),))
        chassis.bus.publish("shop.sold", {}, source="shop")

        def ended() -> bool:
            chassis.bus.publish("shop.sold", {}, source="shop")
            return all(feed.ended.is_set() for feed in feeds)

        assert until(ended)
        assert all(not feed.names for feed in feeds)
    finally:
        for feed in feeds:
            feed.close()


def test_the_paths_a_limit_takes() -> None:
    assert clean_paths(["/a/b/", "/a/b", "/c"]) == ("/a/b", "/c")
    for bad in ("", "/", "a/b", "/a/../b", "/a//b", "/a b", "/a%2f", "/a?x", "/a*", "/a\nb", "//a"):
        with pytest.raises(UserError):
            clean_paths([bad])
    for bad in (None, "/a", {"/a": 1}, [None], [["/a"]], [f"/{n}" for n in range(40)]):
        with pytest.raises(UserError):
            clean_paths(bad)
    assert opens((), "/anything") and opens(("/a",), "/a") and opens(("/a",), "/a/b?c=..")
    assert not opens(("/a",), "/ab") and opens(("/a",), "/health")


def test_a_damaged_limit_is_no_token_at_all(tmp_path: Path) -> None:
    store = UserStore(tmp_path / "users.json")
    token = store.add("bot", "operator", paths=["/api/v1/shop"])
    assert store.authenticate(token) is not None
    text = (tmp_path / "users.json").read_text().replace('"/api/v1/shop"', '"/"')
    (tmp_path / "users.json").write_text(text)
    again = UserStore(tmp_path / "users.json")
    assert again.authenticate(token) is None and again.skipped == 1


def test_a_limited_admin_is_not_the_admin_who_keeps_the_keys(tmp_path: Path) -> None:
    store = UserStore(tmp_path / "users.json")
    store.add("boss", "admin")
    store.add("bot", "admin", paths=["/api/v1/shop"])
    with pytest.raises(UserError):
        store.remove("boss", keep_admin=True)


def run(home: Path, *words: str) -> int:
    return main(["--home", str(home), "--no-log-file", *words])


def test_the_terminal_makes_and_shows_a_limit(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(project_root, "users", "add", "bot", "--role", "operator", "--only", BOX) == 0
    assert "/api/v1/shop/agent" in capsys.readouterr().out
    assert run(project_root, "users", "add", "eve") == 0
    capsys.readouterr()
    assert run(project_root, "users", "list", "--json") == 0
    rows: dict[str, Any] = {u["name"]: u for u in json.loads(capsys.readouterr().out)["users"]}
    assert rows["bot"]["paths"] == ["/api/v1/shop/agent"] and rows["bot"]["console"] is False
    assert "paths" not in rows["eve"] and rows["eve"]["console"] is True
    assert run(project_root, "users", "list") == 0
    text = capsys.readouterr().out
    assert "/api/v1/shop/agent" in text and "application and console" in text
    assert run(project_root, "users", "add", "x", "--only", "/../etc") != 0
    assert run(project_root, "users", "add", "x", "--only", BOX, "--password") != 0
    assert "x" not in {u.name for u in UserStore(find(project_root)).users()}


def find(home: Path) -> Path:
    return next(home.rglob("users.json"))


def test_the_owner_is_never_limited(chassis: Chassis) -> None:
    assert fetch(port_of(chassis), "GET", "/api/v1/status", TOKEN)[0] == 200
