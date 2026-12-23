"""core.ui.console: false - the project's own pages, without the console, with all it gives them."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from kdx_core.cli.entry import main
from kdx_core.config.ui_fields import front_page
from kdx_core.kernel.chassis import Chassis
from kdx_core.kernel.ipc_client import IpcDiscovery
from kdx_core.modules.web_console import addresses
from kdx_core.modules.web_console.addresses import reachable_urls

from .test_console_role import fetch, port_of
from .test_console_token import TOKEN, build

OFF = {"core.ui.console": False}


@pytest.fixture
def off(project_root: Path) -> Iterator[Chassis]:
    built = build(project_root, **OFF, **{"core.ui.home": "/app/"})
    yield built
    built.shutdown()


def local(root: Path, text: str) -> list[str]:
    (root / "kdx.local.yml").write_text(text)
    return ["--home", str(root), "--no-log-file"]


@pytest.mark.parametrize("path", ["/ui/", "/ui", "/ui/shell.html", "/ui/shell.js"])
def test_the_console_s_page_is_gone_for_everybody(off: Chassis, path: str) -> None:
    assert fetch(port_of(off), "GET", path, TOKEN)[0] == 404


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/ui/theme.css",
        "/api/v1/ui/ui.css",
        "/api/v1/ui/sign-in",
        "/api/v1/ui/token-policy",
    ],
)
def test_a_page_of_the_project_keeps_the_look_and_the_sign_in(off: Chassis, path: str) -> None:
    assert fetch(port_of(off), "GET", path, "")[0] == 200


@pytest.mark.parametrize(
    "path",
    ["/api/v1/status", "/api/v1/ui/manifest", "/api/v1/ui/prefs", "/api/v1/ui/theme"],
)
def test_the_terminal_and_the_core_s_parts_keep_their_data(off: Chassis, path: str) -> None:
    assert fetch(port_of(off), "GET", path, TOKEN)[0] == 200


def test_the_start_page_is_the_project_s(off: Chassis) -> None:
    status, _, headers = fetch(port_of(off), "GET", "/", "")
    assert status == 302 and headers["Location"] == "/app/"


def test_everything_stays_as_it_was_while_the_setting_is_on(project_root: Path) -> None:
    built = build(project_root)
    try:
        assert fetch(port_of(built), "GET", "/ui/", "")[0] == 200
    finally:
        built.shutdown()


class Config:
    def __init__(self, **values: object) -> None:
        self.values = {key.replace("__", "."): value for key, value in values.items()}

    def get_bool(self, key: str, default: bool) -> bool:
        return bool(self.values.get(key, default))

    def get(self, key: str, default: object = None) -> object:
        return self.values.get(key, default)


@pytest.mark.parametrize(
    ("console", "home", "front"),
    [
        (True, "", "/ui/"),
        (True, "/app/", "/ui/"),
        (False, "/app/", "/app/"),
        (False, "/app", "/app"),
        (False, "", ""),
        (False, "https://example.org/", ""),
    ],
)
def test_the_front_page(console: object, home: str, front: str) -> None:
    assert front_page(Config(core__ui__console=console, core__ui__home=home)) == front


def test_the_printed_addresses_lead_to_the_project_s_page(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(addresses, "machine_addresses", lambda: ["192.0.2.10"])
    found = IpcDiscovery(
        pid=1, host="127.0.0.1", port=18123, token="", started_at=0.0, bound_host="0.0.0.0"
    )
    assert reachable_urls(found, "https://shop.example", path="/app/") == [
        "https://shop.example/app/",
        "http://192.0.2.10:18123/app/",
        "http://127.0.0.1:18123/app/",
    ]


def test_a_sign_in_link_opens_the_project_s_page(
    off: Chassis, project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base = local(project_root, "core: {ui: {console: false, home: /app/}}\n")
    assert main([*base, "ui", "link"]) == 0
    out = capsys.readouterr().out
    assert f":{port_of(off)}/app/#login=" in out and "/ui/" not in out
    assert main([*base, "ui", "--no-browser"]) == 0
    assert f":{port_of(off)}/app/#login=" in capsys.readouterr().out


@pytest.mark.parametrize("command", [["ui"], ["ui", "link"]])
def test_without_a_page_the_command_says_what_to_set(
    project_root: Path, capsys: pytest.CaptureFixture[str], command: list[str]
) -> None:
    base = local(project_root, "core: {ui: {console: false}}\n")
    assert main([*base, *command]) == 1
    printed = capsys.readouterr()
    said = printed.out + printed.err
    assert "core.ui.console" in said and "kdx config set core.ui.home /app/" in said


def test_asking_for_the_shell_says_that_it_is_off(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base = local(project_root, "core: {ui: {console: false, home: /app/}}\n")
    assert main([*base, "ui", "--shell"]) == 1
    printed = capsys.readouterr()
    assert "core.ui.console" in printed.out + printed.err


def test_the_first_account_is_announced_where_it_can_be_made(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    build(project_root, **OFF, **{"core.ui.home": "/app/"}).shutdown()
    err = capsys.readouterr().err
    assert "first account: open http://127.0.0.1" in err and "/app/" in err and "/ui/" not in err


def test_without_a_page_the_first_account_is_made_in_the_terminal(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    build(project_root, **OFF).shutdown()
    err = capsys.readouterr().err
    assert "kdx users add NAME --role admin --password" in err and "/ui/" not in err


def test_a_new_person_is_not_sent_to_a_page_that_is_off(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base = local(project_root, "core: {ui: {console: false, home: /app/}}\n")
    assert main([*base, "users", "add", "ann"]) == 0
    out = capsys.readouterr().out
    assert "/app/" in out and "/ui/" not in out
