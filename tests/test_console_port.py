"""core.ui.port: the console on a port of its own, the application on both; core.ui.home."""

from __future__ import annotations

import http.client
import json
import socket
import ssl
from collections.abc import Iterator
from pathlib import Path

import pytest

from korodexios_core.cli.entry import main
from korodexios_core.kernel.chassis import Chassis
from korodexios_core.kernel.ipc_client import IpcDiscovery
from korodexios_core.kernel.users import ROLES
from korodexios_core.security.console_doctor import console_checks

from .test_console_role import (
    ADMIN_ANYWAY,
    CONSOLE,
    READS_GET,
    Feed,
    add_shop,
    fetch,
    hears,
    people,
    port_of,
    set_role,
    until,
)
from .test_console_token import TOKEN, build
from .test_tls import make_pair, needs_openssl


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@pytest.fixture
def split(project_root: Path) -> Iterator[Chassis]:
    add_shop(project_root)
    (project_root / "kdx.local.yml").write_text("{}\n", encoding="utf-8")
    built = build(
        project_root,
        **{
            "core.modules.extra_paths": [str(project_root / "modules")],
            "core.ui.port": free_port(),
            "core.ui.home": "/app/",
        },
    )
    yield built
    built.shutdown()


def ports(chassis: Chassis) -> tuple[int, int]:
    """Return (the console's port, the application's port)."""
    assert chassis.ipc is not None and chassis.ipc.discovery is not None
    found = chassis.ipc.discovery
    assert found.application_port and found.application_port != found.port
    return found.port, found.application_port


def test_the_table_of_roles_and_paths_on_both_ports(split: Chassis) -> None:
    (console, application), tokens = ports(split), people(split)
    rank = {role: number for number, role in enumerate(ROLES)}
    for console_role in ROLES:
        set_role(split, console_role)
        for role, token in {**tokens, "owner": TOKEN}.items():
            level = rank["admin" if role == "owner" else role]
            for path, needed in CONSOLE.items():
                if path == "/api/v1/ui/setup-code" and role == "admin":
                    continue  # only the owner's token opens it
                method = "POST" if path.endswith(("cancel", "retry", "reload", "edit")) else "GET"
                body = {} if method == "POST" else None
                where = f"{role} {method} {path}, console_role {console_role}"
                status, data, _ = fetch(application, method, path, token, body)
                assert status == 404 and "no such endpoint" in data["error"], where
                status, _, _ = fetch(console, method, path, token, body)
                allowed = level >= max(rank[console_role], rank[needed])
                assert (status not in (401, 403)) is allowed, f"{where}: {status}"
            for path in (*READS_GET, "/api/v1/shop/stock"):
                for port in (console, application):
                    assert fetch(port, "GET", path, token)[0] == 200, f"{role} {path}"
            assert fetch(application, "GET", "/api/v1/shop/admin", token)[0] == 404


def test_the_main_port_shows_the_console_to_nobody(split: Chassis) -> None:
    console, application = ports(split)
    for path in ("/ui/", "/ui/shell.js", "/ui", *CONSOLE, *ADMIN_ANYWAY):
        for token in ("", TOKEN):
            method = "POST" if path in ADMIN_ANYWAY else "GET"
            assert fetch(application, method, path, token)[0] == 404, path
    assert fetch(console, "GET", "/ui/")[0] == 200
    _, contract, _ = fetch(application, "GET", "/api/v1/schema")
    told = json.dumps(contract)
    for path in ("/api/v1/status", "/metrics", "/api/v1/ui/manifest", '"/ui"'):
        assert path not in told
    assert "/api/v1/ui/manifest" in json.dumps(fetch(console, "GET", "/api/v1/schema")[1])


def test_rpc_and_mcp_on_the_main_port_hold_only_the_application(split: Chassis) -> None:
    console, application = ports(split)
    ask = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}

    def tools(port: int) -> set[str]:
        listed = fetch(port, "POST", "/api/v1/mcp", TOKEN, ask)[1]
        return {tool["name"] for tool in listed["result"]["tools"]}

    assert tools(application) == {"shop"} and "kdx_config" in tools(console)
    status, data, _ = fetch(application, "POST", "/api/v1/rpc", TOKEN, {"command": "metrics"})
    assert status == 403 and "port" in data["error"]
    assert fetch(application, "POST", "/api/v1/rpc", TOKEN, {"command": "shop"})[0] == 200
    assert fetch(console, "POST", "/api/v1/rpc", TOKEN, {"command": "metrics"})[0] == 200
    assert fetch(application, "GET", "/api/v1/whoami", TOKEN)[1]["console"] is False
    assert fetch(console, "GET", "/api/v1/whoami", TOKEN)[1]["console"] is True


def test_a_feed_of_the_main_port_carries_only_the_project_s_events(split: Chassis) -> None:
    console, application = ports(split)
    feeds = [Feed(console, "/api/v1/ui/events", TOKEN), Feed(application, "/api/v1/events", TOKEN)]
    try:
        hears(split, feeds, "shop.sold", "shop")
        split.bus.publish("core.job.finished", {}, source="chassis")
        hears(split, feeds, "shop.closed", "shop")
        assert "core.job.finished" in feeds[0].names
        assert "core.job.finished" not in feeds[1].names
    finally:
        for feed in feeds:
            feed.close()


def test_a_job_s_output_is_its_owner_s_on_the_main_port(split: Chassis) -> None:
    console, application = ports(split)
    token = people(split)["operator"]
    body = {"command": "shop", "background": True}
    job = fetch(application, "POST", "/api/v1/rpc", token, body)[1]["job"]["id"]
    assert fetch(application, "GET", f"/api/v1/jobs?id={job}", token)[0] == 200
    assert fetch(application, "GET", f"/api/v1/jobs?id={job}", TOKEN)[0] == 404
    assert fetch(console, "GET", f"/api/v1/jobs?id={job}", TOKEN)[0] == 200


def test_where_the_first_address_leads(split: Chassis) -> None:
    console, application = ports(split)
    status, _, headers = fetch(application, "GET", "/")
    assert (status, headers["Location"]) == (302, "/app/")
    assert fetch(console, "GET", "/")[2]["Location"] == "/ui/"


def test_home_on_one_port_and_without_a_home(project_root: Path) -> None:
    built = build(project_root)
    try:
        assert fetch(port_of(built), "GET", "/")[0] == 404
        assert built.ipc is not None
        built.ipc.home = "/app/"
        assert fetch(port_of(built), "GET", "/")[2]["Location"] == "/app/"
        assert fetch(port_of(built), "POST", "/", "", {})[0] in (404, 405)
    finally:
        built.shutdown()


def test_the_terminal_finds_the_console_s_port(
    split: Chassis, project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert split.ipc is not None and split.ipc.discovery is not None
    path = split.ipc.discovery.path
    assert path is not None
    found = IpcDiscovery.load(path)
    assert found is not None and (found.port, found.application_port) == ports(split)
    assert main(["--home", str(project_root), "--no-log-file", "status", "--json"]) == 0
    assert '"application_port"' in path.read_text()


def test_both_ports_close(split: Chassis) -> None:
    both = ports(split)
    split.shutdown()

    def closed(port: int) -> bool:
        with socket.socket() as probe:
            return probe.connect_ex(("127.0.0.1", port)) != 0

    assert until(lambda: all(closed(port) for port in both))


def test_a_port_that_is_taken_or_the_same_never_opens_the_console_elsewhere(
    project_root: Path,
) -> None:
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        built = build(project_root, **{"core.ui.port": taken.getsockname()[1]})
        assert built.ipc is None  # no control plane at all, never the console on the main port
        built.shutdown()
    same = free_port()
    built = build(project_root, **{"core.ui.port": same, "core.ipc.port": same})
    assert built.ipc is None
    built.shutdown()


def test_a_limited_token_opens_its_paths_and_nothing_else_on_both_ports(split: Chassis) -> None:
    assert split.users is not None
    token = split.users.add("bot", "admin", paths=["/api/v1/shop"])
    ask = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    for port in ports(split):
        assert fetch(port, "GET", "/api/v1/shop/stock", token)[0] == 200
        for path in ("/api/v1/whoami", "/api/v1/ui/events", "/api/v1/events", "/api/v1/ws"):
            assert fetch(port, "GET", path, token)[0] in (403, 404), path
        for path in (*CONSOLE, "/api/v1/shopping", "/api/v1/shop/../status"):
            assert fetch(port, "GET", path, token)[0] in (403, 404), path
        assert fetch(port, "POST", "/api/v1/rpc", token, {"command": "shop"})[0] == 403
        assert fetch(port, "POST", "/api/v1/mcp", token, ask)[0] == 403


@pytest.mark.parametrize(
    "value",
    ["//evil.example", "https://evil.example/", "/", "app/", "/a/../b", "/a\r\nX: y", "/%2f"],
)
def test_a_home_that_is_no_page_of_ours_is_refused(project_root: Path, value: str) -> None:
    base = ["--home", str(project_root), "--no-log-file"]
    assert main([*base, "config", "set", "core.ui.home", value]) != 0
    built = build(project_root, **{"core.ui.home": value})
    try:
        assert fetch(port_of(built), "GET", "/")[0] == 404
        assert "console-home" in {check.name for check in console_checks(built.config, None)}
    finally:
        built.shutdown()


def test_the_editor_knows_the_new_settings(project_root: Path) -> None:
    base = ["--home", str(project_root), "--no-log-file", "config", "set"]
    assert main([*base, "core.ui.home", "/app/"]) == 0
    assert main([*base, "core.ui.console_role", "admin"]) == 0
    assert main([*base, "core.ui.console_role", "boss"]) != 0
    assert main([*base, "core.ui.port", "70000"]) != 0


def test_doctor_warns_about_an_open_console_only_when_it_matters(project_root: Path) -> None:
    built = build(project_root, **{"core.ui.public_url": "https://shop.example"})
    try:
        assert built.users is not None

        def names() -> set[str]:
            return {check.name for check in console_checks(built.config, built.users)}

        built.users.add("boss", "admin")
        built.users.add("bot", "operator", paths=["/api/v1/shop"])
        assert "console-open" not in names()  # nobody below admin can look
        built.users.add("eve", "viewer")
        assert "console-open" in names()
        (project_root / "kdx.local.yml").write_text("core: {ui: {console_role: operator}}\n")
    finally:
        built.shutdown()
    closed = build(
        project_root,
        **{"core.ui.public_url": "https://shop.example", "core.ui.console_role": "operator"},
    )
    try:
        checks = {check.name for check in console_checks(closed.config, closed.users)}
        assert "console-open" not in checks
    finally:
        closed.shutdown()
    local = build(project_root)
    try:
        checks = {check.name for check in console_checks(local.config, local.users)}
        assert "console-open" not in checks  # only this machine reaches it
    finally:
        local.shutdown()


@needs_openssl
def test_tls_covers_both_ports(project_root: Path, tmp_path: Path) -> None:
    cert, key = make_pair(tmp_path)
    built = build(
        project_root,
        **{
            "core.ui.port": free_port(),
            "core.ipc.tls": True,
            "core.ipc.tls_cert": str(cert),
            "core.ipc.tls_key": str(key),
        },
    )
    try:
        trusted = ssl.create_default_context(cafile=str(cert))
        for port, path in zip(ports(built), ("/ui/", "/health"), strict=True):
            link = http.client.HTTPSConnection("127.0.0.1", port, timeout=5, context=trusted)
            link.request("GET", path)
            assert link.getresponse().status == 200
            link.close()
            plain = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            with pytest.raises((OSError, http.client.HTTPException)):
                plain.request("GET", path)
                plain.getresponse()
            plain.close()
    finally:
        built.shutdown()
