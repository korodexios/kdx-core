"""'kdx service --system': a systemd system unit, ordered, root only, on Linux only.

Nothing is registered with the host: a fake runner records the systemctl commands and the
system unit folder is redirected to a temporary one.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from korodexios_core.cli import service as service_module
from korodexios_core.cli import systemd_unit
from korodexios_core.cli.entry import main
from korodexios_core.cli.service import build_plan
from korodexios_core.cli.systemd_unit import UnitOptions
from korodexios_core.constants import ExitCode

from .test_ipc import base_args, ipc_chassis
from .test_service import FakeManager


@pytest.fixture()
def chassis(project_root):
    built = ipc_chassis(project_root)
    yield built
    built.shutdown()


@pytest.fixture()
def linux_root(monkeypatch, tmp_path: Path) -> Path:
    """Act as root on Linux, with /etc/systemd/system moved into tmp_path."""
    folder = tmp_path / "etc-systemd-system"
    monkeypatch.setattr(service_module, "_platform", lambda: "linux")
    monkeypatch.setattr(systemd_unit, "SYSTEM_UNIT_DIR", folder)
    monkeypatch.setattr(systemd_unit, "is_root", lambda: True)
    return folder


def test_system_unit_is_ordered_and_starts_at_boot(chassis, tmp_path: Path) -> None:
    options = UnitOptions(
        system=True,
        after=("zfs-mount.service",),
        before=("pve-guests.service",),
        wants=("zfs-mount.service",),
        stop_timeout=90,
    )
    plan = build_plan(chassis, "demo", platform="linux", home=tmp_path, unit=options)
    text = plan.definition
    assert plan.system and plan.definition_path == systemd_unit.SYSTEM_UNIT_DIR / "demo.service"
    assert "After=network-online.target zfs-mount.service\n" in text
    assert "Wants=network-online.target zfs-mount.service\n" in text
    assert "Before=pve-guests.service\n" in text
    assert "TimeoutStopSec=90\n" in text
    assert "SuccessExitStatus=130 143\n" in text
    assert "WantedBy=multi-user.target\n" in text
    assert ("systemctl", "enable", "--now", "demo.service") in plan.install
    assert plan.status == ("systemctl", "is-active", "demo.service")
    assert all("--user" not in command for command in (*plan.install, *plan.uninstall))
    assert "at boot" in plan.note


def test_user_unit_keeps_its_shape(chassis, tmp_path: Path) -> None:
    plan = build_plan(chassis, "demo", platform="linux", home=tmp_path)
    assert not plan.system
    assert "WantedBy=default.target\n" in plan.definition
    assert "TimeoutStopSec=30\n" in plan.definition
    assert "Wants=" not in plan.definition and "Before=" not in plan.definition
    assert ("systemctl", "--user", "enable", "--now", "demo.service") in plan.install


def test_ordering_works_for_a_user_unit_too(chassis, tmp_path: Path) -> None:
    options = UnitOptions(after=("app.service",), wants=("app.service",))
    plan = build_plan(chassis, "demo", platform="linux", home=tmp_path, unit=options)
    assert "After=network-online.target app.service\n" in plan.definition
    assert "Wants=app.service\n" in plan.definition


def test_install_status_uninstall_as_root(
    chassis, project_root, linux_root: Path, capsys, monkeypatch
) -> None:
    fake = FakeManager()
    monkeypatch.setattr(service_module, "run_command", fake)
    args = [*base_args(project_root), "service"]
    install = ["install", "--service", "demo", "--system", "--before", "pve-guests.service"]
    assert main([*args, *install, "--after", "a.service", "--after", "b.target"]) == 0
    out = capsys.readouterr().out
    assert "starts at boot" in out and "status --system" in out
    unit = (linux_root / "demo.service").read_text(encoding="utf-8")
    assert "After=network-online.target a.service b.target" in unit
    assert "Before=pve-guests.service" in unit
    assert fake.calls == [
        ["systemctl", "daemon-reload"],
        ["systemctl", "enable", "--now", "demo.service"],
    ]
    assert main([*args, "status", "--service", "demo", "--system"]) == 0
    assert fake.calls[-1] == ["systemctl", "is-active", "demo.service"]
    assert main([*args, "uninstall", "--service", "demo", "--system"]) == 0
    assert "no longer starts at boot" in capsys.readouterr().out
    assert fake.calls[-2] == ["systemctl", "disable", "--now", "demo.service"]
    assert not (linux_root / "demo.service").exists()


def test_system_needs_root_to_change_but_not_to_look(
    chassis, project_root, linux_root: Path, capsys, monkeypatch
) -> None:
    fake = FakeManager(code=3)
    monkeypatch.setattr(service_module, "run_command", fake)
    monkeypatch.setattr(systemd_unit, "is_root", lambda: False)
    args = [*base_args(project_root), "service"]
    for command in ("install", "uninstall"):
        assert main([*args, command, "--system"]) == int(ExitCode.USAGE_ERROR)
        assert "run it as root" in capsys.readouterr().out
    assert fake.calls == [] and not linux_root.exists()
    assert main([*args, "install", "--system", "--print"]) == 0
    printed = capsys.readouterr().out
    assert "WantedBy=multi-user.target" in printed and "--print changed nothing" in printed
    assert main([*args, "status", "--system"]) == 0
    assert "kdx service install --system" in capsys.readouterr().out


def test_system_and_unit_options_need_linux(chassis, project_root, capsys, monkeypatch) -> None:
    monkeypatch.setattr(service_module, "run_command", FakeManager())
    monkeypatch.setattr(service_module, "_platform", lambda: "windows")
    args = [*base_args(project_root), "service"]
    for extra in (["--system"], ["--after", "x.service"], ["--timeout-stop", "60"]):
        assert main([*args, "install", *extra]) == int(ExitCode.USAGE_ERROR)
        assert "need systemd (Linux)" in capsys.readouterr().out


@pytest.mark.parametrize("bad", ["", "a b.service", "-x.service", "x;y", "a\nb"])
def test_a_bad_unit_name_is_refused(
    chassis, project_root, linux_root: Path, capsys, monkeypatch, bad: str
) -> None:
    fake = FakeManager()
    monkeypatch.setattr(service_module, "run_command", fake)
    code = main([*base_args(project_root), "service", "install", "--system", f"--after={bad}"])
    assert code == int(ExitCode.USAGE_ERROR)
    assert "is not a systemd unit name" in capsys.readouterr().out
    assert fake.calls == []


@pytest.mark.parametrize("mode", ["control-group", "process", "mixed", "none"])
def test_kill_mode_is_written_when_asked(chassis, tmp_path: Path, mode: str) -> None:
    for system in (True, False):
        options = UnitOptions(system=system, kill_mode=mode)
        plan = build_plan(chassis, "demo", platform="linux", home=tmp_path, unit=options)
        assert f"KillSignal=SIGTERM\nKillMode={mode}\n" in plan.definition


def test_no_kill_mode_keeps_systemds_default(chassis, tmp_path: Path) -> None:
    plan = build_plan(chassis, "demo", platform="linux", home=tmp_path, unit=UnitOptions(True))
    assert "KillMode=" not in plan.definition


def test_kill_mode_from_the_command_line(
    chassis, project_root, linux_root: Path, capsys, monkeypatch
) -> None:
    monkeypatch.setattr(service_module, "run_command", FakeManager())
    args = [*base_args(project_root), "service", "install", "--system", "--service", "demo"]
    assert main([*args, "--kill-mode", "process"]) == 0
    assert "KillMode=process\n" in (linux_root / "demo.service").read_text(encoding="utf-8")
    capsys.readouterr()
    assert main([*args, "--kill-mode", "gentle"]) == int(ExitCode.USAGE_ERROR)


def test_kill_mode_needs_linux(chassis, project_root, capsys, monkeypatch) -> None:
    monkeypatch.setattr(service_module, "run_command", FakeManager())
    monkeypatch.setattr(service_module, "_platform", lambda: "macos")
    code = main([*base_args(project_root), "service", "install", "--kill-mode", "process"])
    assert code == int(ExitCode.USAGE_ERROR)
    assert "need systemd (Linux)" in capsys.readouterr().out


def test_each_unit_is_listed_once(chassis, tmp_path: Path) -> None:
    options = UnitOptions(
        system=True,
        after=("network-online.target", "pve-cluster.service", "lxc.service", "lxc.service"),
        wants=("network-online.target", "pve-cluster.service"),
        before=("pve-guests.service", "pve-guests.service"),
    )
    text = build_plan(chassis, "demo", platform="linux", home=tmp_path, unit=options).definition
    assert "After=network-online.target pve-cluster.service lxc.service\n" in text
    assert "Wants=network-online.target pve-cluster.service\n" in text
    assert "Before=pve-guests.service\n" in text


@pytest.mark.parametrize("bad", ["gentle", "process\nExecStartPre=/bin/sh"])
def test_a_kill_mode_that_skips_the_parser_is_refused(bad: str) -> None:
    """A caller that hands the handler its options directly cannot write any other line."""
    from korodexios_core.cli.systemd_unit import read_unit_options
    from korodexios_core.kernel.cli_contract import CliRequest

    request = CliRequest(context=None, command="service install", options={"kill_mode": bad})  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="is not a kill mode"):
        read_unit_options(request)
