"""'kdx ui' prints addresses other devices can open, and a refused Host says how to fix it."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from kdx_core.kernel.ipc_client import IpcDiscovery
from kdx_core.modules.web_console import addresses
from kdx_core.modules.web_console.addresses import reachable_urls

from .test_ipc import base_args
from .test_ipc_hardening import raw_call, start
from .test_login_link import chassis  # noqa: F401


def discovery(host: str = "127.0.0.1", bound: str = "", port: int = 18123) -> IpcDiscovery:
    return IpcDiscovery(pid=1, host=host, port=port, token="", started_at=0.0, bound_host=bound)


@pytest.fixture
def lan(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(addresses, "machine_addresses", lambda: ["192.0.2.10"])


def test_a_wildcard_bind_lists_the_lan_address_then_loopback(lan: None) -> None:
    found = reachable_urls(discovery(bound="0.0.0.0"), "")
    assert found == ["http://192.0.2.10:18123/ui/", "http://127.0.0.1:18123/ui/"]


def test_an_ipv6_address_is_bracketed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(addresses, "machine_addresses", lambda: ["2001:db8::10"])
    found = reachable_urls(discovery(bound="::"), "", "/ui/shell.html")
    assert found[0] == "http://[2001:db8::10]:18123/ui/shell.html"


def test_the_public_url_comes_first(lan: None) -> None:
    found = reachable_urls(discovery(bound="0.0.0.0"), "https://kdx.example.org")
    assert found[0] == "https://kdx.example.org/ui/"
    assert found[-1] == "http://127.0.0.1:18123/ui/" and len(found) == 3


def test_a_loopback_bind_lists_only_loopback(lan: None) -> None:
    assert reachable_urls(discovery(bound="127.0.0.1"), "") == ["http://127.0.0.1:18123/ui/"]
    assert reachable_urls(discovery(), "") == ["http://127.0.0.1:18123/ui/"]


def test_one_bound_address_is_listed_alone(lan: None) -> None:
    only = discovery(host="198.51.100.4", bound="198.51.100.4")
    assert reachable_urls(only, "") == ["http://198.51.100.4:18123/ui/"]


def test_machine_addresses_skip_loopback_and_link_local(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        addresses,
        "_candidates",
        lambda: ["127.0.0.1", "192.0.2.10", "fe80::1%eth0", "::1", "192.0.2.10", "0.0.0.0"],
    )
    assert addresses.machine_addresses() == ["192.0.2.10"]


def test_machine_addresses_are_found_without_raising() -> None:
    assert isinstance(addresses.machine_addresses(), list)


def test_an_old_discovery_file_loads_without_bound_host(tmp_path: Path) -> None:
    path = tmp_path / "d.ipc"
    path.write_text(json.dumps({"pid": 1, "host": "127.0.0.1", "port": 5, "token": "t"}))
    loaded = IpcDiscovery.load(path)
    assert loaded is not None and loaded.bound_host == ""


def test_a_refused_host_names_itself_and_the_fix(tmp_path: Path) -> None:
    server, _ = start(tmp_path, host="0.0.0.0", allowed_hosts=("nas.lan",))
    try:
        code, body = raw_call(server, "/health", headers={"Host": "kdx.example.org"})
        assert code == 403
        text = str(body["error"])
        assert "core.ipc.allowed_hosts" in text and "kdx.example.org" in text
        assert "kdx config set core.ipc.allowed_hosts" in text
        assert "core.ui.public_url" in text
    finally:
        server.stop()


def test_a_hostile_host_is_not_put_into_the_command(tmp_path: Path) -> None:
    server, _ = start(tmp_path, host="0.0.0.0", allowed_hosts=("nas.lan",))
    try:
        _, body = raw_call(server, "/health", headers={"Host": "x'; rm -rf ~ #.org"})
        text = str(body["error"])
        assert "rm -rf ~ #.org'" not in text.split("kdx config set", 1)[-1]
    finally:
        server.stop()


def test_kdx_ui_link_prints_the_lan_address(
    chassis: Any,  # noqa: F811
    project_root: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from kdx_core.cli.entry import main

    path = chassis.ipc.discovery.path
    data = json.loads(Path(path).read_text())
    Path(path).write_text(json.dumps({**data, "bound_host": "0.0.0.0"}))
    monkeypatch.setattr(addresses, "machine_addresses", lambda: ["192.0.2.10"])
    assert main([*base_args(project_root), "ui", "link"]) == 0
    out = capsys.readouterr().out
    assert "http://192.0.2.10:" in out and "#login=" in out
    assert out.index("192.0.2.10") < out.index("127.0.0.1")


def test_a_slow_host_name_lookup_does_not_stall(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket
    import time

    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: time.sleep(5) or [])
    started = time.monotonic()
    assert isinstance(addresses.machine_addresses(), list)
    assert time.monotonic() - started < 2.5


def test_an_ipv4_wildcard_lists_only_ipv4(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(addresses, "machine_addresses", lambda: ["192.0.2.10", "2001:db8::10"])
    v4 = reachable_urls(discovery(bound="0.0.0.0"), "")
    assert v4 == ["http://192.0.2.10:18123/ui/", "http://127.0.0.1:18123/ui/"]
    both = reachable_urls(discovery(bound="::"), "")
    assert len(both) == 3 and "http://[2001:db8::10]:18123/ui/" in both


def test_a_public_url_with_a_path_keeps_it() -> None:
    found = reachable_urls(discovery(), "https://example.org/kdx", "/ui/shell.html")
    assert found[0] == "https://example.org/kdx/ui/shell.html"
