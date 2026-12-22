"""A reload reads a settings file that was not there when the daemon started."""

from __future__ import annotations

from pathlib import Path

import pytest

from kdx_core.kernel.reload import reload_guarded

from .test_hardening_mcp_ceiling import started, tool_names

LOCAL = "modules:\n  mcp:\n    tools_off: [kdx_logs]\n"
ENV = "KDX_MODULES__MCP__TOOLS_OFF=kdx_logs\n"


@pytest.mark.parametrize(("name", "text"), [("kdx.local.yml", LOCAL), (".env", ENV)])
def test_a_first_settings_file_counts_at_once(project_root: Path, name: str, text: str) -> None:
    chassis = started(project_root)
    try:
        assert not (project_root / name).exists() and "kdx_logs" in tool_names(chassis)
        (project_root / name).write_text(text, encoding="utf-8")
        assert "modules.mcp.tools_off" in reload_guarded(chassis)["changed"]
        assert "kdx_logs" not in tool_names(chassis)
        (project_root / name).write_text("", encoding="utf-8")
        assert reload_guarded(chassis)["changed"]
        assert "kdx_logs" in tool_names(chassis)
    finally:
        chassis.shutdown()


def test_a_broken_first_file_leaves_the_daemon_as_it_was(project_root: Path) -> None:
    chassis = started(project_root)
    try:
        before = chassis.paths
        (project_root / "kdx.local.yml").write_text("modules: [", encoding="utf-8")
        assert reload_guarded(chassis)["reloaded"] is False
        assert chassis.paths == before and "kdx_logs" in tool_names(chassis)
    finally:
        chassis.shutdown()
