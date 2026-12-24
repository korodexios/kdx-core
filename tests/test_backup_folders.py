"""The backup reads its folders against the project, and the doctor knows whose clock runs."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

import pytest

from kdx_core.kernel.chassis import Chassis, ChassisOptions
from kdx_core.kernel.diagnostics import DiagnosticSeverity
from kdx_core.modules.backup_engine.marker import mark_started
from kdx_core.modules.backup_engine.planning import default_stamp
from kdx_core.modules.backup_engine.sweep import GRACE, first_delay

from .test_backup_engine import sweep_chassis


def made(root: Path, **settings: object) -> Chassis:
    (root / "data").mkdir(parents=True, exist_ok=True)
    (root / "data" / "own.txt").write_text("own", encoding="utf-8")
    chassis = Chassis.create(
        ChassisOptions(
            home=root,
            environ={},
            install_signals=False,
            cli_overrides={"core.log.file_enabled": False, **settings},
        )
    )
    chassis.initialize()
    return chassis


def module_of(chassis: Chassis) -> Any:
    return chassis.registry.require("backup_engine").module


def test_a_relative_folder_is_the_projects_whatever_the_current_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "data").mkdir(parents=True)
    (elsewhere / "data" / "foreign.txt").write_text("foreign", encoding="utf-8")
    monkeypatch.chdir(elsewhere)
    root = tmp_path / "project"
    chassis = made(
        root, **{"modules.backup_engine.source": "data", "modules.backup_engine.dest": "copies"}
    )
    try:
        settings = module_of(chassis).settings()
        assert (settings.source, settings.dest) == (root / "data", root / "copies")
        rows = {check.name: check.message for check in module_of(chassis).diagnostics()}
        assert str(root / "data") in rows["source"]
    finally:
        chassis.shutdown()


@pytest.mark.parametrize(
    ("scheduler", "severity", "says"),
    [
        (True, DiagnosticSeverity.INFO, "runs in the daemon"),
        (False, DiagnosticSeverity.WARNING, "no clock to run on"),
    ],
)
def test_a_command_beside_the_daemon_does_not_miss_its_clock(
    tmp_path: Path, scheduler: bool, severity: DiagnosticSeverity, says: str
) -> None:
    chassis = made(
        tmp_path / "project",
        **{
            "core.scheduler.enabled": scheduler,
            "modules.backup_engine.schedule_interval": 86400.0,
            "modules.backup_engine.prune_interval": 86400.0,
            "modules.backup_engine.auto_prune_days": 7,
        },
    )
    try:
        rows = {check.name: check for check in module_of(chassis).diagnostics()}
        found = [check for check in rows.values() if "every 86400.0 s" in check.message]
        assert len(found) == 2, "the copy and the retention"
        assert all(says in check.message and check.severity is severity for check in found)
    finally:
        chassis.shutdown()


def copy_of(dest: Path, age: float, *, finished: bool = True) -> None:
    moment = time.time() - age
    folder = dest / default_stamp(moment)
    folder.mkdir(parents=True)
    if not finished:
        mark_started(folder, [])
    os.utime(folder, (moment, moment))


def test_the_wait_for_the_first_copy_counts_from_the_newest_one(tmp_path: Path) -> None:
    day = 86400.0
    copy_of(tmp_path, 20 * 3600)
    assert first_delay(tmp_path, day) == pytest.approx(4 * 3600, abs=5)
    copy_of(tmp_path, 3600, finished=False)
    assert first_delay(tmp_path, day) == pytest.approx(4 * 3600, abs=5), "that one never finished"


def test_an_overdue_copy_waits_only_until_the_daemon_settled(tmp_path: Path) -> None:
    assert first_delay(tmp_path / "none", 86400.0) == GRACE
    copy_of(tmp_path, 3 * 86400)
    assert first_delay(tmp_path, 86400.0) == GRACE
    assert first_delay(tmp_path, 0.05) == 0.05, "a short interval stays what it is"


def test_the_sweep_starts_with_that_wait(tmp_path: Path) -> None:
    chassis = sweep_chassis(tmp_path, **{"modules.backup_engine.schedule_interval": 86400.0})
    try:
        task = chassis.scheduler.task("auto_sweep")
        assert task is not None and chassis.scheduler.next_due_in() <= GRACE
    finally:
        chassis.shutdown()
