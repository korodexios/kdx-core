"""'kdx service' never touches the service of another project."""

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest

from kdx_core.cli import launchd_plist, systemd_unit
from kdx_core.cli import service as service_module
from kdx_core.cli.entry import main
from kdx_core.cli.service_others import other_project, project_of, typed_path
from kdx_core.cli.systemd_unit import UnitOptions, unit_text
from kdx_core.cli.windows_task import task_xml
from kdx_core.constants import ExitCode

from .test_ipc import base_args, ipc_chassis
from .test_service import FakeManager
from .test_service_others import linux as linux


@pytest.fixture()
def chassis(project_root):
    built = ipc_chassis(project_root)
    yield built
    built.shutdown()


def unit(root: Path) -> str:
    command = ["/usr/bin/python3", "-m", "kdx_core", "--home", str(root), "run"]
    return unit_text("b", command, root, UnitOptions())


@pytest.fixture()
def neighbour(tmp_path: Path) -> Path:
    root = tmp_path / "project b"
    root.mkdir()
    return root


@pytest.mark.parametrize("command", ["uninstall", "install"])
@pytest.mark.parametrize("system", [False, True], ids=["user", "system"])
def test_the_service_of_another_project_is_left_alone(
    chassis, project_root: Path, linux: Path, neighbour: Path, capsys, monkeypatch, command, system
) -> None:
    fake = FakeManager(0)
    monkeypatch.setattr(service_module, "run_command", fake)
    monkeypatch.setattr(service_module, "_stop_daemon", lambda _chassis: pytest.fail("stopped"))
    folder = systemd_unit.SYSTEM_UNIT_DIR if system else linux
    (folder / "b.service").write_text(unit(neighbour), encoding="utf-8")
    argv = [*base_args(project_root), "service", command, "--service", "b"]
    assert main([*argv, "--system"] if system else argv) == int(ExitCode.ERROR)
    out = capsys.readouterr().out
    assert str(neighbour) in out and "nothing was changed" in out
    assert f"kdx --home {typed_path(neighbour)} service uninstall --service b" in out
    assert ("--service b --system" in out) is system
    assert (folder / "b.service").read_text(encoding="utf-8") == unit(neighbour)
    assert fake.calls == []


def test_the_projects_own_service_and_one_of_a_folder_that_is_gone_are_removed(
    chassis, project_root: Path, linux: Path, tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(service_module, "run_command", FakeManager(0))
    for root in (Path(chassis.paths.root), tmp_path / "moved away"):
        (linux / "b.service").write_text(unit(root), encoding="utf-8")
        argv = [*base_args(project_root), "service", "uninstall", "--service", "b"]
        assert main(argv) == 0
        assert not (linux / "b.service").exists()


def test_printing_the_definition_asks_nobody(
    chassis, project_root: Path, linux: Path, neighbour: Path, capsys, monkeypatch
) -> None:
    monkeypatch.setattr(service_module, "run_command", FakeManager(0))
    (linux / "b.service").write_text(unit(neighbour), encoding="utf-8")
    argv = [*base_args(project_root), "service", "install", "--service", "b", "--print"]
    assert main(argv) == 0


@pytest.mark.parametrize("command", ["uninstall", "install"])
def test_windows_asks_the_scheduler_whose_task_it_is(
    chassis, project_root: Path, neighbour: Path, capsys, monkeypatch, command: str
) -> None:
    calls: list[str] = []
    task = task_xml("python", ["-m", "kdx_core"], neighbour, "b", "me")

    def scheduler(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
        calls.append(argv[1])
        return subprocess.CompletedProcess(list(argv), 0, task if "/XML" in argv else "", "")

    monkeypatch.setattr(service_module, "this_platform", lambda: "windows")
    monkeypatch.setattr(service_module, "run_command", scheduler)
    monkeypatch.setattr(service_module, "_stop_daemon", lambda _chassis: pytest.fail("stopped"))
    argv = [*base_args(project_root), "service", command, "--service", "b"]
    assert main(argv) == int(ExitCode.ERROR)
    assert str(neighbour) in capsys.readouterr().out
    assert set(calls) == {"/Query"}


def test_a_definition_says_which_project_it_runs(tmp_path: Path) -> None:
    root = tmp_path / "pear 100% & co"
    plist = launchd_plist.launchd_plist("local.kdx.b", ["python"], root, tmp_path)
    assert project_of(unit(root), "linux") == root
    assert project_of(plist, "macos") == root
    assert project_of(task_xml("python", ["run"], root, "b", "me"), "windows") == root
    for platform in ("linux", "macos", "windows"):
        for text in ("", "<plist><array/></plist>", "WorkingDirectory=", "WorkingDirectory=~"):
            assert project_of(text, platform) is None


def test_a_path_is_quoted_the_way_the_terminal_wants_it() -> None:
    folder = Path("pear shop")
    assert typed_path(folder, windows=False) == "'pear shop'"
    assert typed_path(folder, windows=True) == '"pear shop"'


def test_a_link_to_the_project_is_the_project(tmp_path: Path) -> None:
    root, link = tmp_path / "real", tmp_path / "link"
    root.mkdir()
    try:
        link.symlink_to(root, target_is_directory=True)
    except OSError:
        pytest.skip("this host makes no links")
    assert other_project(unit(link), "linux", root) is None


def test_status_names_a_hand_written_system_unit_of_the_same_name(
    chassis, project_root: Path, linux: Path, capsys, monkeypatch
) -> None:
    monkeypatch.setattr(service_module, "run_command", FakeManager(3))
    root = Path(chassis.paths.root)
    text = f"[Service]\nWorkingDirectory={root}\nExecStart={root}/.venv/bin/shop run\n"
    (systemd_unit.SYSTEM_UNIT_DIR / "shop.service").write_text(text, encoding="utf-8")
    args = [*base_args(project_root), "service", "status", "--service"]
    assert main([*args, "shop"]) == 0
    out = capsys.readouterr().out
    assert "--service shop --system" in out and "register it with" not in out
    assert main([*args, "other"]) == 0  # another name in the folder may be the owner's own
    assert "register it with" in capsys.readouterr().out
