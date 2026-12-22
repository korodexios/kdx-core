"""A reload cut short by Ctrl+C (or SystemExit) is undone like any refused one (review S7)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from kdx_core.kernel import reload as reload_module
from kdx_core.kernel.chassis import Chassis, ChassisOptions

from .test_reload_safety import GOOD


@pytest.fixture
def chassis(tmp_path: Path) -> Iterator[tuple[Chassis, Path]]:
    config = tmp_path / "kdx.yml"
    config.write_text(GOOD, encoding="utf-8")
    built = Chassis.create(ChassisOptions(home=tmp_path, environ={}, install_signals=False))
    built.initialize()
    built.start()
    try:
        yield built, config
    finally:
        built.shutdown()


@pytest.mark.parametrize("stop", [KeyboardInterrupt, SystemExit])
def test_an_interrupted_reload_leaves_the_running_config(
    chassis: tuple[Chassis, Path], monkeypatch: pytest.MonkeyPatch, stop: type[BaseException]
) -> None:
    running, config = chassis
    config.write_text(GOOD.replace("WARNING", "INFO"), encoding="utf-8")
    level_before = running.context.logs.root_logger.level

    def interrupted(ipc: Any, cfg: Any, changed: list[str]) -> None:
        raise stop()

    monkeypatch.setattr(reload_module, "apply_live_ipc", interrupted)
    with pytest.raises(stop):
        running.reload_config()
    assert running.config.get_str("core.log.level") == "WARNING"
    assert running.context.config.get_str("core.log.level") == "WARNING"
    assert running.reloads == 0 and running.last_reload is None
    assert running.context.logs.root_logger.level == level_before
