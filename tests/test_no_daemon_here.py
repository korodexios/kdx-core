"""'kdx ui setup-code' in the wrong folder says where it looked and where a daemon runs."""

from __future__ import annotations

from pathlib import Path

import pytest

from kdx_core.cli import service as service_module
from kdx_core.cli.entry import main
from kdx_core.cli.launchd_plist import launchd_plist
from kdx_core.cli.service_others import registered_projects, typed_path
from kdx_core.constants import ExitCode
from kdx_core.kernel.chassis import Chassis
from kdx_core.modules.web_console import no_daemon

from .test_ipc import base_args, ipc_chassis
from .test_service_foreign import unit
from .test_service_others import linux as linux


@pytest.fixture()
def running(project_root: Path):
    chassis = ipc_chassis(project_root)
    chassis.initialize()
    chassis.start()
    yield chassis
    chassis.shutdown()


@pytest.mark.parametrize("command", ["setup-code", "link"])
def test_the_error_leads_to_the_folder_where_a_daemon_runs(
    running: Chassis, linux: Path, tmp_path: Path, capsys, monkeypatch, command: str
) -> None:
    monkeypatch.setattr(no_daemon, "this_platform", lambda: "linux")
    root = Path(running.paths.root)
    (linux / "kdx-demo.service").write_text(unit(root), encoding="utf-8")
    (linux / "kdx-idle.service").write_text(unit(tmp_path / "idle"), encoding="utf-8")
    elsewhere = tmp_path / "home of the person"
    elsewhere.mkdir()
    assert main([*base_args(elsewhere), "ui", command]) == int(ExitCode.ERROR)
    out = capsys.readouterr().out
    assert f"no daemon is running in {elsewhere}" in out
    assert f"kdx --home {typed_path(root)} ui {command}" in out
    assert "idle" not in out and "kdx run" not in out, "a second daemon is not the way out"


def test_without_any_daemon_it_says_how_to_name_the_folder(
    linux: Path, project_root: Path, capsys
) -> None:
    assert main([*base_args(project_root), "ui", "setup-code"]) == int(ExitCode.ERROR)
    out = capsys.readouterr().out
    assert "kdx run" in out and "kdx --home FOLDER ui setup-code" in out


def test_registered_projects_of_a_mac(tmp_path: Path, monkeypatch) -> None:
    agents = tmp_path / "Library" / "LaunchAgents"
    agents.mkdir(parents=True)
    root = tmp_path / "pear"
    text = launchd_plist("local.kdx.pear", ["python"], root, tmp_path)
    (agents / "local.kdx.pear.plist").write_text(text, encoding="utf-8")
    assert registered_projects("macos", tmp_path) == [root]
    assert registered_projects("windows", tmp_path) == []


def test_the_sign_in_page_says_where_to_type_it() -> None:
    page = Path(service_module.__file__).parents[1] / "modules/web_console/static/shell.html"
    assert "in the project's folder" in page.read_text(encoding="utf-8")
