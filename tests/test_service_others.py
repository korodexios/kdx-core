"""'kdx service' with a wrong name: it says which service runs the project and touches nothing."""

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest

from kdx_core.cli import launchd_plist, systemd_unit
from kdx_core.cli import service as service_module
from kdx_core.cli.entry import main
from kdx_core.cli.service import build_plan
from kdx_core.cli.service_others import MAX_DEFINITION, Registered, services_of
from kdx_core.cli.systemd_unit import UnitOptions, unit_text
from kdx_core.constants import ExitCode

from .test_ipc import base_args, ipc_chassis
from .test_service import FakeManager


@pytest.fixture()
def chassis(project_root):
    built = ipc_chassis(project_root)
    yield built
    built.shutdown()


@pytest.fixture()
def linux(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Act as root on Linux with both unit folders under tmp_path; return the user's one."""
    monkeypatch.setattr(service_module, "this_platform", lambda: "linux")
    monkeypatch.setattr(systemd_unit, "SYSTEM_UNIT_DIR", tmp_path / "system")
    monkeypatch.setattr(systemd_unit, "is_root", lambda: True)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    folder = tmp_path / "home" / ".config" / "systemd" / "user"
    folder.mkdir(parents=True)
    (tmp_path / "system").mkdir()
    return folder


def manager(monkeypatch: pytest.MonkeyPatch, code: int = 3) -> FakeManager:
    fake = FakeManager(code)
    monkeypatch.setattr(service_module, "run_command", fake)
    return fake


def unit(root: Path, name: str = "x", module: str = "kdx_core") -> str:
    command = ["/usr/bin/python3", "-m", module, "--home", str(root), "run"]
    return unit_text(name, command, root, UnitOptions())


# -- the global --name -------------------------------------------------------------------


@pytest.mark.parametrize("command", ["install", "uninstall", "status"])
@pytest.mark.parametrize("before", [True, False], ids=["before", "after"])
def test_the_display_name_is_no_service_name(
    chassis, project_root: Path, linux: Path, capsys, monkeypatch, command: str, before: bool
) -> None:
    fake = manager(monkeypatch)
    monkeypatch.setattr(service_module, "_stop_daemon", lambda _chassis: pytest.fail("stopped"))
    base = base_args(project_root)
    name = ["--name", "shop"]
    argv = [*base, *name, "service", command] if before else [*base, "service", command, *name]
    assert main(argv) == int(ExitCode.USAGE_ERROR)
    assert "did you mean --service shop?" in capsys.readouterr().out
    assert fake.calls == [] and not list(linux.iterdir())


def test_the_display_name_is_not_repeated_when_it_fits_no_service(
    chassis, project_root: Path, linux: Path, capsys, monkeypatch
) -> None:
    manager(monkeypatch)
    for name in ("My Shop; rm", ""):
        argv = [*base_args(project_root), "service", "uninstall", "--name", name]
        assert main(argv) == int(ExitCode.USAGE_ERROR)
        assert "did you mean --service NAME?" in capsys.readouterr().out


# -- a name that is not registered ---------------------------------------------------------


def test_uninstall_of_a_wrong_name_leaves_the_running_service_alone(
    chassis, project_root: Path, linux: Path, capsys, monkeypatch
) -> None:
    fake = manager(monkeypatch)
    monkeypatch.setattr(service_module, "_stop_daemon", lambda _chassis: pytest.fail("stopped"))
    root = Path(chassis.paths.root)
    (linux / "shop.service").write_text(unit(root, module="older_name"), encoding="utf-8")
    (systemd_unit.SYSTEM_UNIT_DIR / "shop-boot.service").write_text(unit(root), encoding="utf-8")
    assert main([*base_args(project_root), "service", "uninstall"]) == int(ExitCode.ERROR)
    out = capsys.readouterr().out
    assert "is not registered; nothing was changed" in out
    assert "kdx service uninstall --service shop\n" in out
    assert "kdx service uninstall --service shop-boot --system" in out
    assert all({"is-active", "show"} & set(call) for call in fake.calls), "only asked"
    assert (linux / "shop.service").exists()


def test_uninstall_says_where_a_system_unit_of_the_same_name_is(
    chassis, project_root: Path, linux: Path, capsys, monkeypatch
) -> None:
    manager(monkeypatch)
    text = unit(Path(chassis.paths.root))
    (systemd_unit.SYSTEM_UNIT_DIR / "demo.service").write_text(text, encoding="utf-8")
    argv = [*base_args(project_root), "service", "uninstall", "--service", "demo"]
    assert main(argv) == int(ExitCode.ERROR)
    assert "--service demo --system" in capsys.readouterr().out


def test_uninstall_with_nothing_registered_still_succeeds(
    chassis, project_root: Path, linux: Path, capsys, monkeypatch
) -> None:
    manager(monkeypatch)
    assert main([*base_args(project_root), "service", "uninstall"]) == 0
    assert "was not registered" in capsys.readouterr().out


def scheduler(monkeypatch: pytest.MonkeyPatch, load: str, active: str) -> list[list[str]]:
    """A systemd that knows (or not) the unit; like the real one it reloads whatever happens."""
    calls: list[list[str]] = []

    def run(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
        calls.append(list(argv))
        if "show" in argv:
            return subprocess.CompletedProcess(
                argv, 0, f"LoadState={load}\nActiveState={active}\n", ""
            )
        missing = load == "not-found" and "daemon-reload" not in argv
        return subprocess.CompletedProcess(argv, int(missing), "", "Unit does not exist")

    monkeypatch.setattr(service_module, "run_command", run)
    return calls


def test_uninstall_of_a_service_that_is_not_there_changes_nothing(
    chassis, project_root: Path, linux: Path, capsys, monkeypatch
) -> None:
    calls = scheduler(monkeypatch, "not-found", "inactive")
    monkeypatch.setattr(service_module, "_stop_daemon", lambda _chassis: pytest.fail("stopped"))
    argv = [*base_args(project_root), "service", "uninstall", "--service", "nothere"]
    assert main(argv) == 0
    out = capsys.readouterr().out
    assert "nothere.service was not registered; nothing to remove" in out
    assert "no longer starts" not in out
    assert all("show" in call for call in calls), "only asked"


@pytest.mark.parametrize(
    ("load", "active"), [("not-found", "active"), ("not-found", "failed"), ("loaded", "inactive")]
)
def test_a_unit_that_is_still_loaded_or_lies_elsewhere_is_removed(
    chassis, project_root: Path, linux: Path, capsys, monkeypatch, load: str, active: str
) -> None:
    calls = scheduler(monkeypatch, load, active)
    argv = [*base_args(project_root), "service", "uninstall", "--service", "gone"]
    assert main(argv) == 0
    assert "gone.service removed" in capsys.readouterr().out
    assert any("disable" in call for call in calls)


def test_status_and_install_name_the_other_service(
    chassis, project_root: Path, linux: Path, capsys, monkeypatch
) -> None:
    manager(monkeypatch)
    (linux / "shop.service").write_text(unit(Path(chassis.paths.root)), encoding="utf-8")
    args = [*base_args(project_root), "service"]
    assert main([*args, "status"]) == 0
    out = capsys.readouterr().out
    assert "--service shop" in out and "register it with" not in out
    manager(monkeypatch, 0)
    assert main([*args, "install", "--service", "second"]) == 0
    out = capsys.readouterr().out
    assert "uninstall --service shop" in out and "uninstall --service second" not in out


# -- what counts as ours -------------------------------------------------------------------


def test_only_units_that_run_this_project_are_found(linux: Path, tmp_path: Path) -> None:
    root = tmp_path / "pear 100% $HOME"
    other = tmp_path / "pear 100% $HOME 2"
    ours = unit(root)
    foreign = ours.replace('"--home"', '"serve"')  # the owner's own, in the same folder
    files = {
        "a": ours,
        "b": ours.replace("$$", "$"),  # as written up to 0.17
        "Mine_1": ours,
        "c": unit(other),
        "d": foreign,
        "e": "#" + ours.replace("ExecStart=", "#ExecStart="),
        "f": ours + "#" * MAX_DEFINITION,
    }
    for name, text in files.items():
        (linux / f"{name}.service").write_text(text, encoding="utf-8")
    (linux / "g.service").write_bytes(b"\xff\xfe\x00")
    (linux / "h.service").mkdir()
    found = services_of(root, "linux", tmp_path / "home", tmp_path, lambda _name: True)
    removals = {one.name: one.removal() for one in found}
    assert set(removals) == {"Mine_1", "a", "b"}
    assert removals["Mine_1"] == "" and removals["a"].endswith("--service a")


def test_launch_agents_are_read_as_plists(tmp_path: Path) -> None:
    agents = tmp_path / "Library" / "LaunchAgents"
    agents.mkdir(parents=True)
    root = tmp_path / "pear & co"

    def put(label: str, command: Sequence[str]) -> None:
        text = launchd_plist.launchd_plist(label, command, root)
        (agents / f"{label}.plist").write_text(text, encoding="utf-8")

    daemon = ["/usr/bin/python3", "-m", "kdx_core", "--home", str(root), "run"]
    put("local.kdx.pear", daemon)
    put("local.older.pear", daemon)
    put("com.example.tool", ["/usr/bin/tool"])
    (agents / "broken.plist").write_text("<plist><dict>", encoding="utf-8")
    (agents / "list.plist").write_text("<plist><array/></plist>", encoding="utf-8")
    found = services_of(root, "macos", tmp_path, tmp_path, lambda _name: True)
    assert [(one.name, bool(one.removal())) for one in found] == [
        ("pear", True),
        ("local.older.pear", False),
    ]


def test_windows_asks_the_scheduler_about_the_definitions_of_the_project(tmp_path: Path) -> None:
    folder = tmp_path / "service"
    folder.mkdir()
    for name in ("live", "gone"):
        (folder / f"{name}.xml").write_text("<Task/>", encoding="utf-16")
    found = services_of(tmp_path, "windows", tmp_path, tmp_path, lambda name: name == "live")
    assert found == [Registered("live", folder / "live.xml")]


def test_windows_from_install_to_a_wrong_name(
    chassis, project_root: Path, capsys, monkeypatch
) -> None:
    known: set[str] = set()
    calls: list[list[str]] = []

    def scheduler(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
        calls.append(list(argv))
        name = argv[argv.index("/TN") + 1]
        if "/Create" in argv:
            known.add(name)
        return subprocess.CompletedProcess(list(argv), 0 if name in known else 1, "", "nope")

    monkeypatch.setattr(service_module, "this_platform", lambda: "windows")
    monkeypatch.setattr(service_module, "run_command", scheduler)
    monkeypatch.setattr(service_module, "_stop_daemon", lambda _chassis: pytest.fail("stopped"))
    args = [*base_args(project_root), "service"]
    assert main([*args, "install", "--service", "shop"]) == 0
    assert [call[1] for call in calls] == ["/Query", "/Create", "/Run"], "asked whose it is"
    assert "started by" not in capsys.readouterr().out
    assert main([*args, "uninstall"]) == int(ExitCode.ERROR)
    assert "kdx service uninstall --service shop" in capsys.readouterr().out
    assert not [call for call in calls if "/Delete" in call]


def test_a_manager_that_cannot_run_is_reported_not_guessed(
    chassis, project_root: Path, linux: Path, capsys, monkeypatch
) -> None:
    def broken(argv: Sequence[str]) -> None:
        raise FileNotFoundError("systemctl")

    monkeypatch.setattr(service_module, "run_command", broken)
    (linux / "shop.service").write_text(unit(Path(chassis.paths.root)), encoding="utf-8")
    assert main([*base_args(project_root), "service", "uninstall"]) == int(ExitCode.ERROR)
    assert "could not run" in capsys.readouterr().out
    assert build_plan(chassis, "shop").definition_path.exists()
