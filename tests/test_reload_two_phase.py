"""A reload is all or nothing: modules may refuse it first, and a failure while applying undoes it.

Before (team finding S1), the chassis switched to the new configuration and only then told
the modules; a module that could not use it logged an error and the new configuration stayed
live anyway. Now:

1. check: every module with ``check_config_reload(config)`` sees its new view first and may
   refuse (return a reason, or raise). One refusal and nothing changes.
2. apply: the chassis switches and calls ``on_config_reload``. If one module fails here,
   the modules already switched get their old view back and the chassis keeps its old one.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from kdx_core.kernel.contract import Module
from kdx_core.kernel.discovery import ModuleSpec
from kdx_core.kernel.reload import reload_guarded

from .test_chassis_v2 import make_chassis, write_root


class Probe(Module):
    """Records each view it gets; refuses or fails on a chosen limit value."""

    name = "probe"
    description = "reload probe"
    version = "0.1.0"

    def __init__(self, *, refuse: int = -1, fail: int = -1) -> None:
        super().__init__()
        self.refuse, self.fail = refuse, fail
        self.checked: list[Any] = []
        self.applied: list[Any] = []

    def check_config_reload(self, config: Any) -> str | None:
        limit = config.get_int("limit", 0)
        self.checked.append(limit)
        return f"limit {limit} is too high" if limit == self.refuse else None

    def on_config_reload(self, config: Any) -> None:
        limit = config.get_int("limit", 0)
        if limit == self.fail:
            raise RuntimeError("cannot resize")
        self.applied.append(limit)


class First(Probe):
    name = "first"


class Second(Probe):
    name = "second"


def _boot(root: Path, *probes: Probe) -> Any:
    write_root(root, "modules:\n  first:\n    limit: 1\n  second:\n    limit: 1\n")
    chassis = make_chassis(root)
    for priority, probe in enumerate(probes):
        chassis.registry.register(
            probe,
            ModuleSpec(
                name=probe.name,
                description="probe",
                version="0.1.0",
                priority=10 + priority,
                origin="test",
            ),
        )
    chassis.initialize()
    return chassis


def _set(root: Path, limit: int) -> None:
    (root / "kdx.yml").write_text(
        f"modules:\n  first:\n    limit: {limit}\n  second:\n    limit: {limit}\n", encoding="utf-8"
    )


def test_a_refusal_in_the_check_changes_nothing(project_root: Path) -> None:
    first, second = First(), Second(refuse=7)
    chassis = _boot(project_root, first, second)
    try:
        _set(project_root, 7)
        answer = reload_guarded(chassis)
        assert answer["reloaded"] is False and "second: limit 7 is too high" in answer["error"]
        assert first.applied == [] and second.applied == []  # nobody switched
        assert chassis.config.get_int("modules.first.limit", 0) == 1 and chassis.reloads == 0
        _set(project_root, 3)
        assert reload_guarded(chassis).get("reloaded", True) is not False
        assert first.applied == [3] and second.applied == [3]
    finally:
        chassis.shutdown()


def test_a_failure_while_applying_gives_everyone_the_old_view_back(project_root: Path) -> None:
    first, second = First(), Second(fail=9)
    chassis = _boot(project_root, first, second)
    try:
        _set(project_root, 9)
        answer = reload_guarded(chassis)
        assert answer["reloaded"] is False and "second" in answer["error"]
        assert first.applied == [9, 1]  # switched, then handed the old view back
        assert chassis.config.get_int("modules.first.limit", 0) == 1 and chassis.reloads == 0
    finally:
        chassis.shutdown()
