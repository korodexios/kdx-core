"""A quiet terminal: one-shot commands show warnings only, and 'kdx status' finds its own token."""

from __future__ import annotations

import argparse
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


def _write_discovery(root: Path, **changes: object) -> None:
    path = root / STATE_DIR_NAME / DISCOVERY_NAME
    found = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**found, **changes}), encoding="utf-8")


def test_status_accepts_an_ipv6_loopback_host(root: Path, daemon: Seen) -> None:
    assert _status(root, "--host", "::1", "--port", str(PORT)) == 0
    assert [row[2] for row in daemon] == [FOUND]


def test_a_dead_discovery_file_gives_no_token(root: Path, daemon: Seen) -> None:
    _write_discovery(root, pid=2**22 + 12345)
    _status(root, "--host", "127.0.0.1", "--port", str(PORT))
    assert [row[2] for row in daemon] == [""]


@pytest.mark.parametrize(
    ("changes", "token"),
    [
        ({"host": "10.1.2.3"}, ""),
        ({"bound_host": "10.1.2.3"}, ""),
        ({"bound_host": "0.0.0.0"}, FOUND),
    ],
)
def test_the_discovery_token_needs_a_daemon_that_listens_on_this_machine(
    root: Path, daemon: Seen, changes: dict[str, object], token: str
) -> None:
    _write_discovery(root, **changes)
    _status(root, "--host", "127.0.0.1", "--port", str(PORT))
    assert [row[2] for row in daemon] == [token]


def test_status_against_a_real_daemon_needs_no_token(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from korodexios_core.kernel.chassis import Chassis, ChassisOptions

    (root / "kdx.yml").write_text(
        CONFIG.replace("    port: 0", "    port: 0\n    auth: true"), encoding="utf-8"
    )
    chassis = Chassis.create(ChassisOptions(home=root, install_signals=False))
    chassis.initialize()
    chassis.start()
    try:
        port = chassis.ipc.discovery.port  # type: ignore[union-attr]
        capsys.readouterr()
        assert _status(root, "--host", "127.0.0.1", "--port", str(port)) == 0
        assert _status(root, "--host", "127.0.0.1", "--port", str(port + 1)) == 1
    finally:
        chassis.shutdown()


def test_a_foreground_ui_daemon_keeps_its_info_lines(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """'kdx ui' with no daemon boots one here: its console is a daemon's console."""
    import threading
    import time

    from korodexios_core.kernel.chassis import Chassis

    result: list[int] = []
    real = Chassis.run_forever

    def stop_soon(self: Chassis, **kw: object) -> None:
        threading.Timer(0.3, self.signals.request_shutdown).start()
        real(self, **kw)  # type: ignore[arg-type]

    Chassis.run_forever = stop_soon  # type: ignore[method-assign]
    try:
        started = time.monotonic()
        result.append(main([*_args(root), "ui", "--no-browser"]))
    finally:
        Chassis.run_forever = real  # type: ignore[method-assign]
    err = capsys.readouterr().err
    assert "chassis started" in err and "ipc control plane ready" in err, err
    assert time.monotonic() - started < 30


def test_a_reload_neither_requiets_a_daemon_nor_unquiets_a_one_shot(root: Path) -> None:
    import logging

    from korodexios_core.kernel.chassis import Chassis, ChassisOptions
    from korodexios_core.logging.quiet import quiet_one_shot

    chassis = Chassis.create(ChassisOptions(home=root, install_signals=False))
    logger = chassis.context.logs.root_logger
    console = next(h for h in logger.handlers if type(h) is logging.StreamHandler)
    quiet_one_shot(logger, argparse.Namespace(command="status"))
    chassis._apply_log_level("DEBUG")
    assert console.level == logging.WARNING  # one-shot: a reload cannot unquiet it
    chassis.start(ipc=False)
    try:
        assert console.level == logger.level
        chassis._apply_log_level("INFO")
        assert console.level == logging.INFO  # daemon: the reload sets it
    finally:
        chassis.shutdown()
