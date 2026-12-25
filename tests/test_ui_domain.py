"""A name in front of the daemon: 'kdx ui domain' sets it up, and a refused name says so."""

from __future__ import annotations

import http.client
import json
from pathlib import Path
from typing import Any

import pytest

from kdx_core.config.editor import CORE_LIVE_KEYS, load_local
from kdx_core.modules.web_console import domain_cli

from .test_ipc import base_args
from .test_ipc_hardening import raw_call, start

BROWSER = "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8"


@pytest.fixture(autouse=True)
def addresses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(domain_cli, "machine_addresses", lambda: ["192.0.2.10"])


def domain(root: Path, *args: str) -> int:
    from kdx_core.cli.entry import main

    return main([*base_args(root), "ui", "domain", *args])


def saved(root: Path) -> dict[str, Any]:
    core = load_local(root / "kdx.local.yml")["core"]
    ipc = core.get("ipc", {})
    return {
        "hosts": ipc.get("allowed_hosts"),
        "proxies": ipc.get("trusted_proxies"),
        "url": core.get("ui", {}).get("public_url"),
    }


def test_one_command_sets_all_three(project_root: Path) -> None:
    assert domain(project_root, "kdx.example.org", "--proxy", "192.0.2.7") == 0
    assert saved(project_root) == {
        "hosts": ["192.0.2.10", "kdx.example.org"],  # the address people use keeps working
        "proxies": ["192.0.2.7"],
        "url": "https://kdx.example.org",
    }


def test_the_names_already_listed_stay(project_root: Path) -> None:
    (project_root / "kdx.local.yml").write_text(
        "core:\n  ipc:\n    allowed_hosts: [nas.lan]\n    trusted_proxies: [192.0.2.7]\n"
    )
    for _ in range(2):  # a second run adds nothing twice
        assert domain(project_root, "kdx.example.org", "--proxy", "192.0.2.8") == 0
    found = saved(project_root)
    assert found["hosts"] == ["nas.lan", "kdx.example.org"]
    assert found["proxies"] == ["192.0.2.7", "192.0.2.8"]


def test_plain_http_and_a_port(project_root: Path) -> None:
    assert domain(project_root, "KDX.example.org:8080", "--http") == 0
    found = saved(project_root)
    assert found["url"] == "http://kdx.example.org:8080"
    assert found["hosts"].count("kdx.example.org") == 1


def test_an_address_is_allowed_and_the_public_url_stays(project_root: Path) -> None:
    assert domain(project_root, "192.0.2.55") == 0
    assert "192.0.2.55" in saved(project_root)["hosts"] and saved(project_root)["url"] is None


@pytest.mark.parametrize(
    "args",
    [("a b",), ("https://kdx.example.org/x",), ("*",), ("-x.org",), ("ok.org", "--proxy", "nas")],
)
def test_what_is_no_name_is_refused_and_nothing_is_written(
    project_root: Path, args: tuple[str, ...]
) -> None:
    assert domain(project_root, *args) == 2
    assert not (project_root / "kdx.local.yml").exists()


def test_the_three_keys_apply_without_a_restart() -> None:
    assert {
        "core.ipc.allowed_hosts",
        "core.ipc.trusted_proxies",
        "core.ui.public_url",
    } <= CORE_LIVE_KEYS


def page(tmp_path: Path, host: str, language: str = "en", accept: str = BROWSER) -> Any:
    server, _ = start(tmp_path, host="0.0.0.0", allowed_hosts=("nas.lan",))
    try:
        assert server.discovery is not None
        line = http.client.HTTPConnection("127.0.0.1", server.discovery.port, timeout=5)
        line.putrequest("GET", "/ui/", skip_host=True)
        for key, value in (("Host", host), ("Accept", accept), ("Accept-Language", language)):
            line.putheader(key, value)
        line.endheaders()
        answer = line.getresponse()
        return answer, answer.read().decode()
    finally:
        server.stop()


def test_a_browser_gets_a_page_with_the_command(tmp_path: Path) -> None:
    answer, text = page(tmp_path, "kdx.example.org")
    assert answer.status == 403 and answer.headers["Content-Type"].startswith("text/html")
    assert "default-src 'none'" in answer.headers["Content-Security-Policy"]
    assert "kdx ui domain kdx.example.org<" in text
    assert "kdx ui domain kdx.example.org --proxy 127.0.0.1<" in text
    assert "nas.lan" not in text and str(tmp_path) not in text
    assert "<script" not in text and "<form" not in text and "<button" not in text


def test_the_page_speaks_the_readers_language(tmp_path: Path) -> None:
    _, text = page(tmp_path, "kdx.example.org", "sk-SK,sk;q=0.9")
    assert '<html lang="sk">' in text and "Run this on the server" not in text


def test_a_hostile_name_is_not_repeated_on_the_page(tmp_path: Path) -> None:
    _, text = page(tmp_path, "x<b>';rm.org")
    assert "rm.org" not in text and "kdx ui domain NAME<" in text


def test_a_program_gets_json_that_names_the_command(tmp_path: Path) -> None:
    server, _ = start(tmp_path, host="0.0.0.0", allowed_hosts=("nas.lan",))
    try:
        code, body = raw_call(server, "/health", headers={"Host": "kdx.example.org"})
    finally:
        server.stop()
    assert code == 403 and "nas.lan" not in json.dumps(body)
    assert "kdx ui domain kdx.example.org" in str(body["error"])
    assert "--proxy 127.0.0.1" in str(body["hint"])
