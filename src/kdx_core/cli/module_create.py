"""'kdx modules create' and 'kdx module new': ask, scaffold, and say what landed on disk."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..constants import TAG_ERROR, TAG_NOTE, ExitCode
from ..kernel.cli_contract import CliRequest
from ..kernel.contract import ModuleState
from .render import dump_json, print_key_values, tr, write_line, write_status
from .scaffold import (
    ScaffoldError,
    ScaffoldResult,
    Surroundings,
    scaffold_module,
    validate_module_name,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ..kernel.chassis import Chassis
    from .ux import UserExperience


def create_module(request: CliRequest, chassis: Chassis) -> int:
    """Scaffold a new module package and report what landed on disk."""
    from .ux import UserExperience

    ux = UserExperience(chassis.config)
    raw_name = str(request.option("name") or "").strip()
    if not raw_name:
        raw_name = ux.ask_text("Module name", default="", required=True, example="backup_engine")
    try:
        name = validate_module_name(raw_name)
        parent = _parent(request, chassis)
        if (code := _keep_existing(request, ux, parent / name)) is not None:
            return code
        result = scaffold_module(
            parent,
            name,
            title=str(request.option("title") or "").strip(),
            force=bool(request.flag("force")),
            within=Surroundings(chassis.paths.root, _commands_beside(chassis, name)),
        )
    except ScaffoldError as exc:
        write_line(f"{TAG_ERROR} {exc}")
        if exc.hint:
            write_line(f"{TAG_NOTE} {exc.hint}")
        return int(ExitCode.ERROR)
    if request.flag("as_json"):
        dump_json({"module": name, **result.as_dict()})
    else:
        _describe(chassis, name, result)
    return int(ExitCode.SUCCESS)


def _parent(request: CliRequest, chassis: Chassis) -> Path:
    raw_path = str(request.option("path") or "").strip()
    parent = Path(raw_path).expanduser() if raw_path else _default_module_root(chassis)
    return parent if parent.is_absolute() else Path.cwd() / parent


def _keep_existing(request: CliRequest, ux: UserExperience, directory: Path) -> int | None:
    """Return the exit code when a module is there and stays, None when it may be written."""
    exists = directory.exists() and any(directory.iterdir())
    if not exists or request.flag("force"):
        return None
    if not ux.interactive:
        write_line(f"{TAG_ERROR} " + tr("{directory} already holds a module", directory=directory))
        write_line(f"{TAG_NOTE} pass --force to replace its files")
        return int(ExitCode.ERROR)
    if not ux.confirm(tr("Replace existing module {name}?", name=directory.name), default=False):
        write_line(f"{TAG_NOTE} nothing written")
        return int(ExitCode.SUCCESS)
    return None


def _describe(chassis: Chassis, name: str, result: ScaffoldResult) -> None:
    rows: list[tuple[str, Any]] = [
        ("directory", str(result.directory)),
        ("files", ", ".join(item.name for item in result.created)),
    ]
    if result.test_file is not None:
        rows.append(("test", str(result.test_file)))
    write_status(tr("module {name} created", name=name))
    print_key_values(rows)
    builtin = Path(chassis.paths.builtin_modules_dir)
    seen = {builtin.resolve(), *(Path(item) for item in chassis.paths.extra_module_dirs)}
    if result.directory.parent.resolve() not in seen:
        write_line(
            f"{TAG_NOTE} "
            + tr(
                "discovery needs {parent} in core.modules.extra_paths or passed as --modules-dir",
                parent=result.directory.parent,
            )
        )
    write_line(f"{TAG_NOTE} next: kdx modules list")


def _default_module_root(chassis: Chassis) -> Path:
    """Return where a new module goes: the project's own ``src/<pkg>/modules``, else the chassis."""
    src = Path(chassis.paths.root) / "src"
    found = sorted(src.glob("*/modules")) if src.is_dir() else []
    found = [item for item in found if item.is_dir() and item.parent.name != "kdx_core"]
    return found[0] if len(found) == 1 else Path(chassis.paths.builtin_modules_dir)


def _commands_beside(chassis: Chassis, name: str) -> set[str]:
    """Return every top-level command except those of module *name* (it may be replaced).

    A module that is switched off is not asked for its commands: the two a scaffold would have
    given it count as taken, so that switching it on again stops nothing.
    """
    others = [item for item in chassis.registry.ordered() if item.spec.name != name]
    found = {*chassis.reserved_cli, *(cmd.name for item in others for cmd in item.commands)}
    asleep = {str(item) for item in chassis.config.get_list("core.modules.disabled", []) or []}
    asleep |= {item.spec.name for item in others if item.state is ModuleState.DISABLED}
    for other in asleep - {name}:
        found |= {other.split("_")[0], other.replace("_", "-")}
    return found


__all__ = ["create_module"]
