"""The kdx_health tool: a short summary by default, one module, or the whole report."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from ...kernel.mcp import ToolResult


def json_result(payload: Any) -> ToolResult:
    """Return *payload* as a tool result: indented JSON text and the structured value."""
    structured = payload if isinstance(payload, Mapping) else {"value": payload}
    return (json.dumps(payload, indent=2, default=str), structured, False)


HEALTH_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "detail": {
            "type": "boolean",
            "description": "Return the whole report, every module and check [false].",
            "default": False,
        },
        "module": {
            "type": "string",
            "description": "Return this one module in full, with its checks.",
        },
    },
    "additionalProperties": False,
}


def health_tool(report: Any, values: Mapping[str, Any]) -> ToolResult:
    """Answer kdx_health: a summary by default, one module, or the whole report."""
    if values.get("detail") is True or not isinstance(report, Mapping) or "app" not in report:
        return json_result(report)
    name = str(values.get("module") or "").strip()
    if not name:
        return json_result(health_summary(report))
    modules = report.get("modules") or {}
    for entry in modules.get("modules") or ():
        if isinstance(entry, Mapping) and entry.get("name") == name:
            return json_result(entry)
    known = ", ".join(
        str(entry.get("name"))
        for entry in modules.get("modules") or ()
        if isinstance(entry, Mapping)
    )
    return (f"no module {name!r}; loaded: {known or '(none)'}", {"error": "unknown module"}, True)


def health_summary(report: Mapping[str, Any]) -> dict[str, Any]:
    """Return the few hundred characters of a health report an agent needs first."""
    app = report.get("app") or {}
    modules = report.get("modules") or {}
    diagnostics = report.get("diagnostics") or {}
    ipc = report.get("ipc") or {}
    instance = report.get("instance") or {}
    problems = [
        {
            "module": check.get("module") or "core",
            "name": check.get("name"),
            "severity": check.get("severity"),
            "message": _first_line(check.get("message")),
        }
        for check in diagnostics.get("checks") or ()
        if isinstance(check, Mapping) and check.get("severity") in ("warning", "error")
    ]
    config = report.get("config") or {}
    return {
        "app": app.get("name"),
        "version": app.get("version"),
        "core_api": app.get("core_api"),
        "state": app.get("state"),
        "daemon": bool(ipc.get("running") or instance.get("daemon")),
        "modules": {
            "total": modules.get("total"),
            **{state: count for state, count in (modules.get("by_state") or {}).items() if count},
        },
        "failed": list(modules.get("failed") or ()),
        "unknown_config_keys": len(config.get("unknown") or ()),
        "problems": problems,
        "more": "kdx_health with module=NAME for one module, detail=true for everything",
    }


def _first_line(value: Any) -> str:
    lines = str(value or "").strip().splitlines()
    return lines[0] if lines else ""
