"""A quiet terminal: one-shot commands show warnings only, and 'kdx status' finds its own token."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from korodexios_core.cli.entry import main
from korodexios_core.constants import STATE_DIR_NAME
from korodexios_core.kernel.ipc import DISCOVERY_NAME, IpcDiscovery

CONFIG = """
core:
  name: quietcli
  log:
    level: INFO
    file_enabled: false
  ipc:
    enabled: true
    port: 0
"""
FOUND = "discovery-secret"
CONFIGURED = "config-secret"
PORT = 18999
OTHER_PORT = 18998
Seen = list[tuple[str, int, str]]


def _args(root: Path) -> list[str]:
    return ["--home", str(root), "--no-log-file", "--no-color"]


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "kdx.yml").write_text(CONFIG, encoding="utf-8")
    return tmp_path


def test_a_one_shot_command_prints_no_info_line_without_v(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main([*_args(root), "ui", "setup-code"])
    assert "[INFO" not in capsys.readouterr().err
    main([*_args(root), "-v", "ui", "setup-code"])
    assert "[INFO" in capsys.readouterr().err


def test_an_explicit_log_level_still_shows_info_on_a_one_shot_command(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main([*_args(root), "--log-level", "INFO", "ui", "setup-code"])
    assert "[INFO" in capsys.readouterr().err


def test_kdx_run_keeps_its_console_output(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main([*_args(root), "run", "--once"])
    err = capsys.readouterr().err
    assert "[INFO" in err and "chassis started" in err


@pytest.fixture
def daemon(root: Path, monkeypatch: pytest.MonkeyPatch) -> Seen:
    """Record (host, port, token) of every status request instead of opening a socket."""
    seen: Seen = []

    def request(self: IpcDiscovery, route: str = "", **_: object) -> tuple[int, object]:
        seen.append((self.host, self.port, self.token))
        return 200, {"app": {"state": "running"}, "modules": {}, "bus": {}}

    monkeypatch.setattr(IpcDiscovery, "request", request)
    state = root / STATE_DIR_NAME
    state.mkdir(parents=True, exist_ok=True)
    found = {"pid": os.getpid(), "host": "127.0.0.1", "port": PORT, "token": FOUND}
    (state / DISCOVERY_NAME).write_text(json.dumps(found), encoding="utf-8")
    return seen


def _status(root: Path, *words: str) -> int:
    return main([*_args(root), "status", "--json", *words])


def test_status_reads_the_discovery_token_for_loopback_and_the_discovery_port(
    root: Path, daemon: Seen
) -> None:
    assert _status(root, "--host", "127.0.0.1", "--port", str(PORT)) == 0
    assert _status(root, "--target", f"http://localhost:{PORT}") == 0
    assert [row[2] for row in daemon] == [FOUND, FOUND]


@pytest.mark.parametrize(
    ("host", "port"),
    [("127.0.0.1", OTHER_PORT), ("127.0.0.2", PORT), ("10.1.2.3", PORT), ("example.test", PORT)],
)
def test_status_sends_no_discovery_token_to_another_port_or_host(
    root: Path, daemon: Seen, host: str, port: int
) -> None:
    _status(root, "--host", host, "--port", str(port))
    assert len(daemon) == 1
    assert daemon[0][2] == ""


def test_the_configured_token_is_not_the_discovery_token(root: Path, daemon: Seen) -> None:
    (root / "kdx.yml").write_text(
        CONFIG.replace("    port: 0", f"    port: 0\n    token: {CONFIGURED}"), encoding="utf-8"
    )
    _status(root, "--host", "127.0.0.1", "--port", str(OTHER_PORT))
    assert [row[2] for row in daemon] == [CONFIGURED]


def test_an_explicit_token_wins_over_the_discovery_file(root: Path, daemon: Seen) -> None:
    _status(root, "--host", "127.0.0.1", "--port", str(PORT), "--token", "mine")
    assert [row[2] for row in daemon] == ["mine"]
