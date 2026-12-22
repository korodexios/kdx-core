"""A backup copy that did not finish says so, and retention does not count it as a copy.

Before, a cancelled run or a crash mid-copy left a folder with an ordinary stamp name that
looked exactly like a good backup, and the retention report counted it as one. Now the run
writes '.kdx-incomplete' into the folder before the first file and removes it only when
every planned file was copied.
"""

from __future__ import annotations

import contextlib
import json
from pathlib import Path

from kdx_core.modules.backup_engine.engine import BackupSettings, build_plan, execute_plan
from kdx_core.modules.backup_engine.marker import INCOMPLETE_MARKER, is_incomplete
from kdx_core.modules.backup_engine.module import BackupEngineModule


def _source(tmp_path: Path) -> Path:
    source = tmp_path / "src"
    source.mkdir()
    for index in range(5):
        (source / f"f{index}.txt").write_text("x" * 10, encoding="utf-8")
    return source


def test_a_finished_copy_has_no_marker(tmp_path: Path) -> None:
    settings = BackupSettings(source=_source(tmp_path), dest=tmp_path / "dest")
    result = execute_plan(build_plan(settings, stamp="2026-12-08T10-00-00"))
    assert result.copied == 5 and not result.cancelled
    assert not is_incomplete(result.plan.target)
    assert not (result.plan.target / INCOMPLETE_MARKER).exists()


def test_a_cancelled_copy_keeps_the_marker_and_is_not_counted(tmp_path: Path) -> None:
    settings = BackupSettings(source=_source(tmp_path), dest=tmp_path / "dest")
    good = execute_plan(build_plan(settings, stamp="2026-12-08T10-00-00"))
    asked = iter([False, False, True])
    cut = execute_plan(
        build_plan(settings, stamp="2026-12-08T11-00-00"), should_stop=lambda: next(asked, True)
    )
    assert cut.cancelled and cut.copied == 2
    assert is_incomplete(cut.plan.target) and not is_incomplete(good.plan.target)
    note = json.loads((cut.plan.target / INCOMPLETE_MARKER).read_text(encoding="utf-8"))
    assert note["reason"] == "cancelled" and note["planned"] == 5 and note["copied"] == 2

    module = BackupEngineModule()
    module._dest = tmp_path / "dest"
    report = module.retention_report()
    assert report.copies_standing == 1 and report.incomplete == 1
    assert report.newest_stamp == "2026-12-08T10-00-00"  # the cut copy is not the newest good one
    assert report.as_dict()["incomplete"] == 1


def test_a_crash_leaves_the_marker_from_the_start(tmp_path: Path) -> None:
    settings = BackupSettings(source=_source(tmp_path), dest=tmp_path / "dest")
    seen: list[bool] = []

    def crash() -> bool:  # the marker must already be there while files are copied
        seen.append(is_incomplete(plan.target))
        raise KeyboardInterrupt

    plan = build_plan(settings, stamp="2026-12-08T12-00-00")
    with contextlib.suppress(KeyboardInterrupt):
        execute_plan(plan, should_stop=crash)
    assert seen == [True] and is_incomplete(plan.target)
