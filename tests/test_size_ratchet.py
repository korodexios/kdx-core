"""Size ratchet: conventions section 2 sizes are triggers, and the excess may only shrink.

Every file over 400 lines, function over 40 lines and signature over 5 arguments is recorded
below with its measured size. The test fails when a new one appears, when a recorded one
grows, or when a recorded number is left higher than reality: clean something, lower the
number; never raise it (the same ratchet the coverage floor uses). Splitting a module is a
decision about jobs, never about lines; nothing here asks permission or stops anyone.
"""

from __future__ import annotations

import ast
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "src" / "korodexios_core"
FILE_LINES = 400
FUNCTION_LINES = 40
ARGUMENTS = 5

FILES: dict[str, int] = {
    "cli/commands.py": 1550,
    "cli/entry.py": 722,
    "cli/init_project.py": 1739,
    "cli/language.py": 617,
    "cli/proposal.py": 498,
    "cli/service.py": 469,
    "config/layered.py": 921,
    "kernel/chassis.py": 1524,
    "kernel/contract.py": 411,
    "kernel/discovery.py": 624,
    "kernel/instance_lock.py": 424,
    "kernel/ipc.py": 880,
    "kernel/ipc_handler.py": 683,
    "kernel/ipc_wire.py": 524,
    "kernel/limiter.py": 439,
    "kernel/locks.py": 561,
    "kernel/mcp.py": 530,
    "kernel/module_reload.py": 401,
    "kernel/process.py": 418,
    "kernel/queue.py": 465,
    "kernel/registry.py": 808,
    "kernel/scheduler.py": 675,
    "kernel/txn.py": 452,
    "kernel/ui_manifest.py": 504,
    "logging/engine.py": 567,
    "modules/backup_engine/engine.py": 418,
    "modules/backup_engine/module.py": 1277,
    "modules/job_queue/module.py": 464,
    "modules/mcp_server/module.py": 666,
    "modules/system_info/module.py": 501,
    "modules/web_console/module.py": 915,
    "modules/web_console/personal_commands.py": 418,
    "modules/webhooks/module.py": 539,
    "modules/wiki/module.py": 832,
    "modules/wiki/pages.py": 577,
    "paths.py": 533,
}
"""File (relative to the package) -> its line count, for files over FILE_LINES."""
FUNCTIONS: dict[str, int] = {
    "cli/agents.py::_sync": 43,
    "cli/agents.py::agents_command": 44,
    "cli/brief.py::questions": 52,
    "cli/commands.py::_config_check_command": 73,
    "cli/commands.py::_contracts_check_command": 85,
    "cli/commands.py::_doctor_command": 225,
    "cli/commands.py::_logs_command": 112,
    "cli/commands.py::_modules_create_command": 66,
    "cli/commands.py::_modules_list_command": 62,
    "cli/commands.py::_modules_show_command": 42,
    "cli/commands.py::_reload_command": 41,
    "cli/commands.py::_rpc_command": 48,
    "cli/commands.py::_status_command": 118,
    "cli/commands.py::core_commands": 403,
    "cli/config_edit.py::_run_edit": 43,
    "cli/config_edit.py::apply_edits": 59,
    "cli/container.py::_dockerfile": 73,
    "cli/container_doctor.py::_doctor": 50,
    "cli/container_doctor.py::_fix": 60,
    "cli/container_doctor.py::container_command": 44,
    "cli/db.py::db_command": 61,
    "cli/entry.py::_add_global_flags": 264,
    "cli/entry.py::_cli_overrides": 92,
    "cli/entry.py::main": 115,
    "cli/init_project.py::_agents": 89,
    "cli/init_project.py::_cli_source": 45,
    "cli/init_project.py::_config_yml": 58,
    "cli/init_project.py::_docs_agents_guide": 211,
    "cli/init_project.py::_docs_architecture": 132,
    "cli/init_project.py::_i18n_source": 69,
    "cli/init_project.py::_pyproject": 55,
    "cli/init_project.py::_readme": 109,
    "cli/init_project.py::_smoke_test": 111,
    "cli/init_project.py::build_files": 46,
    "cli/init_project.py::project_from_inputs": 76,
    "cli/init_project.py::prompt_project": 51,
    "cli/jobs.py::_events": 42,
    "cli/language.py::_check": 52,
    "cli/language.py::_extract": 63,
    "cli/language.py::_set": 54,
    "cli/language.py::_todo": 42,
    "cli/language.py::locale_command": 131,
    "cli/limiter.py::limiter_command": 44,
    "cli/proposal.py::_send": 96,
    "cli/proposal.py::proposal_command": 87,
    "cli/remote.py::daemon_command": 68,
    "cli/reset.py::_reset": 69,
    "cli/scaffold.py::_module_source": 77,
    "cli/scaffold.py::scaffold_module": 43,
    "cli/secrets.py::secrets_command": 43,
    "cli/service.py::_install": 42,
    "cli/service.py::_task_xml": 43,
    "cli/service.py::build_plan": 60,
    "cli/service.py::service_command": 44,
    "cli/txn.py::txn_command": 42,
    "cli/ui_test.py::run_gui_tests": 77,
    "cli/users.py::_list": 63,
    "cli/users.py::act": 60,
    "cli/users.py::users_command": 54,
    "cli/ux.py::menu": 45,
    "config/layered.py::__init__": 49,
    "config/layered.py::load": 46,
    "config/schema.py::validate": 45,
    "events/bus.py::publish": 72,
    "kernel/chassis.py::_chassis_diagnostics": 134,
    "kernel/chassis.py::_rpc_namespace": 41,
    "kernel/chassis.py::create": 157,
    "kernel/chassis.py::health_report": 69,
    "kernel/chassis.py::prepare_rpc": 99,
    "kernel/chassis.py::start_ipc": 85,
    "kernel/chassis.py::submit_job": 53,
    "kernel/cli_contract.py::add_command_arguments": 44,
    "kernel/container_probe.py::_advice": 44,
    "kernel/container_probe.py::probe_container_host": 85,
    "kernel/database.py::migrate": 47,
    "kernel/discovery.py::_build_spec": 57,
    "kernel/discovery.py::_load_candidate": 76,
    "kernel/discovery.py::scan": 43,
    "kernel/i18n_extract.py::compose_po": 60,
    "kernel/ipc.py::__init__": 42,
    "kernel/ipc.py::api_contract": 98,
    "kernel/ipc.py::start": 74,
    "kernel/ipc_handler.py::_refuse": 44,
    "kernel/ipc_handler.py::_route_as": 103,
    "kernel/ipc_handler.py::_serve_module_route": 58,
    "kernel/ipc_handler.py::_websocket": 64,
    "kernel/jobs.py::submit": 43,
    "kernel/locks.py::acquire": 60,
    "kernel/mcp.py::command_tools": 54,
    "kernel/process.py::_attach": 43,
    "kernel/process.py::run": 41,
    "kernel/process.py::run_json": 41,
    "kernel/registry.py::_run": 41,
    "kernel/reset.py::plan_reset": 67,
    "kernel/scheduler.py::schedule": 72,
    "kernel/scheduler.py::schedule_at": 41,
    "kernel/ui_personal.py::validate_layout": 41,
    "kernel/ui_tiers.py::probe_environment": 48,
    "kernel/ui_tree.py::node": 48,
    "kernel/websocket.py::receive": 42,
    "logging/engine.py::build_logger": 61,
    "modules/backup_engine/engine.py::build_plan": 65,
    "modules/backup_engine/engine.py::execute_plan": 45,
    "modules/backup_engine/module.py::_configure_command": 44,
    "modules/backup_engine/module.py::_prune_check": 80,
    "modules/backup_engine/module.py::_run_command": 48,
    "modules/backup_engine/module.py::_sweep_check": 41,
    "modules/backup_engine/module.py::config_schema": 72,
    "modules/backup_engine/module.py::diagnostics": 43,
    "modules/backup_engine/module.py::health": 41,
    "modules/backup_engine/module.py::init": 46,
    "modules/backup_engine/module.py::register_cli": 56,
    "modules/backup_engine/module.py::retention_report": 50,
    "modules/heartbeat/module.py::diagnostics": 50,
    "modules/job_queue/module.py::register_cli": 84,
    "modules/mcp_server/agents_view.py::agents_route": 42,
    "modules/mcp_server/module.py::_stdio_server": 47,
    "modules/mcp_server/module.py::register_cli": 74,
    "modules/mcp_server/module.py::tools": 82,
    "modules/metrics/module.py::chassis_samples": 105,
    "modules/system_info/module.py::diagnostics": 81,
    "modules/system_info/module.py::register_cli": 63,
    "modules/web_console/module.py::ipc_routes": 80,
    "modules/web_console/module.py::register_cli": 179,
    "modules/web_console/personal_commands.py::personal_commands": 49,
    "modules/web_console/tier_commands.py::tier_commands": 46,
    "modules/webhooks/module.py::deliver": 56,
    "modules/webhooks/module.py::diagnostics": 44,
    "modules/wiki/export.py::apply_export": 45,
    "modules/wiki/export.py::plan_export": 72,
    "modules/wiki/module.py::_export": 60,
    "modules/wiki/module.py::_ingest": 56,
    "modules/wiki/module.py::_new": 46,
    "modules/wiki/module.py::register_cli": 191,
    "modules/wiki/pages.py::check_pages": 90,
    "modules/wiki/pages.py::schema_text": 42,
    "paths.py::discover": 63,
    "security/doctor.py::token_checks": 46,
}
"""'file::function' -> its line count, for functions over FUNCTION_LINES."""
SIGNATURES: dict[str, int] = {
    "cli/config_edit.py::apply_edits": 6,
    "cli/init_project.py::project_from_inputs": 9,
    "cli/init_project.py::prompt_project": 9,
    "cli/ui_test.py::_run": 6,
    "cli/ui_test.py::run_gui_tests": 9,
    "config/layered.py::__init__": 10,
    "config/layered.py::load": 7,
    "kernel/audit.py::record": 6,
    "kernel/container_probe.py::probe_container_host": 7,
    "kernel/discovery.py::__init__": 6,
    "kernel/discovery.py::_build_spec": 6,
    "kernel/discovery.py::_load_candidate": 7,
    "kernel/ipc.py::__init__": 14,
    "kernel/ipc.py::audit_event": 6,
    "kernel/limiter.py::__init__": 12,
    "kernel/scheduler.py::__init__": 8,
    "kernel/scheduler.py::schedule": 10,
    "kernel/ui_tiers.py::probe_environment": 6,
    "kernel/ui_tree.py::node": 8,
    "logging/engine.py::__init__": 6,
    "modules/web_console/module.py::visit": 6,
    "modules/webhooks/module.py::verify": 6,
    "modules/wiki/export.py::plan_export": 8,
    "modules/wiki/pages.py::render_page": 8,
}
"""'file::function' -> its argument count, for signatures over ARGUMENTS."""


def _measure() -> tuple[dict[str, int], dict[str, int], dict[str, int]]:
    files: dict[str, int] = {}
    functions: dict[str, int] = {}
    signatures: dict[str, int] = {}
    for path in sorted(SOURCE.rglob("*.py")):
        name = path.relative_to(SOURCE).as_posix()
        text = path.read_text(encoding="utf-8")
        if len(text.splitlines()) > FILE_LINES:
            files[name] = len(text.splitlines())
        for node in ast.walk(ast.parse(text)):
            if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            key = f"{name}::{node.name}"
            length = (node.end_lineno or node.lineno) - node.lineno + 1
            if length > FUNCTION_LINES:
                functions[key] = max(functions.get(key, 0), length)
            args = node.args
            named = [a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs)]
            count = len([n for n in named if n not in ("self", "cls")])
            count += int(args.vararg is not None) + int(args.kwarg is not None)
            if count > ARGUMENTS:
                signatures[key] = max(signatures.get(key, 0), count)
    return files, functions, signatures


def _problems(kind: str, actual: dict[str, int], recorded: dict[str, int]) -> list[str]:
    problems: list[str] = []
    for name, size in sorted(actual.items()):
        if name not in recorded:
            problems.append(f"{kind} {name}: {size} is over the trigger and not recorded")
        elif size > recorded[name]:
            problems.append(f"{kind} {name}: grew from {recorded[name]} to {size}")
    for name, size in sorted(recorded.items()):
        now = actual.get(name, 0)
        if now < size:
            problems.append(f"{kind} {name}: recorded {size}, now {now}; lower the entry")
    return problems


def test_size_debt_only_shrinks() -> None:
    """No new excess, no growth, and no recorded number left higher than reality."""
    files, functions, signatures = _measure()
    problems = [
        *_problems("file", files, FILES),
        *_problems("function", functions, FUNCTIONS),
        *_problems("signature", signatures, SIGNATURES),
    ]
    assert not problems, "\n".join(problems)
