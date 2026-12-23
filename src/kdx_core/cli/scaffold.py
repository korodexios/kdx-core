"""Scaffolding for new modules: one command, one directory, no placeholders."""

from __future__ import annotations

import json
import keyword
import re
from collections.abc import Collection
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..said import said
from ..version import __version__
from .seeded_lines import LINE_LENGTH, described, docstring, wired

MODULE_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")
PACKAGE_MODULES_DIR = "kdx_core/modules"
RESERVED_VERBS = frozenset(
    {
        "version",
        "doctor",
        "logs",
        "init",
        "status",
        "reload",
        "rpc",
        "modules",
        "module",
        "config",
        "run",
        "contracts",
        "wizard",
        "tls",
        "users",
        "audit",
        "jobs",
        "events",
        "stop",
        "service",
        "locale",
        "playbook",
        "guide",
        "agents",
        "conventions",
        "docs",
        "brief",
        "proposal",
        "reset",
        "txn",
        "limiter",
        "db",
        "container",
        "whoami",
        "api",
        "publish",
        "daemon",
        "secrets",
    }
)
"""Top-level commands the chassis owns: a module of that name would shadow or be shadowed."""

MAX_NAME = 40
"""Longest module or project name: the files a name is written into keep their line length."""


def builtin_module_names() -> frozenset[str]:
    """Return the names of the modules that ship with the core."""
    root = Path(__file__).resolve().parent.parent / "modules"
    return frozenset(item.name for item in root.iterdir() if (item / "kdx_module.toml").is_file())


class ScaffoldError(ValueError):
    """Raised when a module directory cannot be scaffolded safely."""

    def __init__(self, message: str, *, hint: str | None = None) -> None:
        super().__init__(message)
        self.hint = hint


@dataclass(slots=True)
class ScaffoldResult:
    """Where a scaffolded module lives and which files were written."""

    directory: Path
    created: list[Path] = field(default_factory=list)
    replaced: bool = False
    test_file: Path | None = None

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-friendly view for the CLI."""
        return {
            "directory": str(self.directory),
            "created": [str(item) for item in self.created],
            "replaced": self.replaced,
            "test_file": str(self.test_file) if self.test_file else None,
        }


def pascal_case(name: str) -> str:
    """Return the class-name spelling for a module name (backup_engine -> BackupEngine)."""
    parts = [part for part in re.split(r"[^a-z0-9]+", str(name).lower()) if part]
    return "".join(part[:1].upper() + part[1:] for part in parts) or "Plugin"


def validate_module_name(name: str) -> str:
    """Return the cleaned name or raise ScaffoldError with a friendly hint."""
    cleaned = str(name).strip()
    if not cleaned:
        raise ScaffoldError(
            said("a module name is required"),
            hint=said("use lower_case with digits or underscores, for example 'backup_engine'"),
        )
    if len(cleaned) > MAX_NAME:
        raise ScaffoldError(said("a module name has at most {count} characters", count=MAX_NAME))
    if keyword.iskeyword(cleaned):
        raise ScaffoldError(
            said("{name} is a word of Python itself; nothing could import it", name=repr(cleaned))
        )
    if not MODULE_NAME_PATTERN.match(cleaned):
        raise ScaffoldError(
            said("{name} is not a valid module name", name=repr(cleaned)),
            hint=said("use lower_case with digits or underscores, for example 'backup_engine'"),
        )
    return cleaned


def check_not_reserved(parent: Path, name: str) -> Path:
    """Refuse a project module that would collide with the core's modules or commands.

    Scaffolding into the core's own modules directory is how a built-in module is born, so
    that one place is exempt.
    """
    own = Path(__file__).resolve().parent.parent / "modules"
    if Path(parent).resolve() == own:
        return parent
    if name in builtin_module_names() or name in RESERVED_VERBS:
        raise ScaffoldError(
            said(
                "{name} is already taken by the core (a built-in module or a command)",
                name=repr(name),
            ),
            hint=said("pick another name, for example 'sampler' or 'orders'"),
        )
    return parent


def module_command(name: str, taken: Collection[str]) -> str:
    """Return the module's top-level command: its first word, or all of them when that is taken."""
    for command in (name.split("_")[0], name.replace("_", "-")):
        if command not in taken:
            return command
    raise ScaffoldError(
        said("the command {name} already exists", name=repr(name.replace("_", "-"))),
        hint=said("pick another module name; 'kdx --help' lists the commands"),
    )


def _one_line(text: str) -> str:
    """Return *text* fit for one line of a docstring: no line break, no double quote."""
    return " ".join(str(text).split()).replace("\\", "/").replace('"', "'")


@dataclass(frozen=True, slots=True)
class Surroundings:
    """What is around a new module: its project's root (for the test file) and its commands."""

    root: Path | None = None
    commands: Collection[str] = ()
    """Top-level commands the program has already: two owners of one command stop every
    'kdx' call, so the module gets another one, or is refused."""


def _claim(directory: Path, force: bool) -> bool:
    """Make the module's folder; return whether files in it are replaced."""
    try:
        directory.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ScaffoldError(
            said(
                "{path} cannot be made: {reason}", path=directory.parent, reason=exc.strerror or exc
            ),
            hint=said("pick a writable folder with --path"),
        ) from exc
    existed = directory.exists() and any(directory.iterdir())
    if existed and not force:
        raise ScaffoldError(
            said("{path} already holds a module", path=directory),
            hint=said("pass --force to replace the files, or choose another name"),
        )
    directory.mkdir(parents=True, exist_ok=True)
    return existed


def scaffold_module(
    parent: Path,
    name: str,
    *,
    title: str = "",
    force: bool = False,
    within: Surroundings | None = None,
) -> ScaffoldResult:
    """Create a working module package in *parent*/*name* and return what was written."""
    within = within or Surroundings()
    cleaned = validate_module_name(name)
    parent = check_not_reserved(Path(parent), cleaned)
    command = module_command(cleaned, {*RESERVED_VERBS, *within.commands})
    directory = parent / cleaned
    existed = _claim(directory, force)
    class_name = pascal_case(cleaned)
    description = _one_line(title) or f"{cleaned} module for the kdx chassis."
    result = ScaffoldResult(directory=directory, replaced=existed)
    files = {
        "kdx_module.toml": _manifest(cleaned, description),
        "module.py": _module_source(cleaned, class_name, description, command),
        "__init__.py": _package_source(cleaned, class_name, description),
    }
    for filename, content in files.items():
        target = directory / filename
        target.write_text(content, encoding="utf-8")
        result.created.append(target)
    test_file = _write_test(parent, cleaned, within.root, description)
    if test_file is not None:
        result.test_file = test_file
    return result


def _requires_core() -> str:
    """Return the core range the scaffold pins: this release's minor up to the next major."""
    major, _, rest = __version__.partition(".")
    minor = rest.partition(".")[0] or "0"
    return f">={major}.{minor},<{int(major) + 1}.0"


def _manifest(name: str, description: str) -> str:
    return (
        "[module]\n"
        f'name = "{name}"\n'
        f"description = {json.dumps(description, ensure_ascii=False)}\n"
        'version = "0.1.0"\n'
        'entrypoint = "module.MODULE"\n'
        "priority = 100\n"
        f'requires_core = "{_requires_core()}"\n'
        "depends_on = []\n"
    )


def _package_source(name: str, class_name: str, description: str) -> str:
    exported = f"{class_name}Module"
    return (
        f"{docstring('', f'{name}: {description}', name)}\n"
        f"from .module import MODULE, {exported}\n\n"
        f'__all__ = ["MODULE", "{exported}"]\n'
        f'\n\n__version__ = "0.1.0"\n'
    )


def _module_source(name: str, class_name: str, description: str, command: str) -> str:
    return (
        f"{docstring('', f'{name} module: {description}', name)}\n"
        "from __future__ import annotations\n\n"
        "from typing import Any\n\n"
        "from kdx_core.cli.render import dump_json, write_status\n"
        "from kdx_core.config.schema import ConfigField, ConfigKind, ConfigSchema\n"
        "from kdx_core.kernel.cli_contract import CliArgument, CliCommand\n"
        "from kdx_core.kernel.contract import Module\n\n\n"
        f"class {class_name}Module(Module):\n"
        f"{docstring('    ', description, name)}\n"
        f'    name = "{name}"\n'
        f"{described(description)}"
        '    version = "0.1.0"\n\n'
        "    reports = 0\n\n"
        "    def init(self, context: Any) -> None:\n"
        "        super().init(context)\n"
        "        self.reports = 0\n\n"
        "    def config_schema(self) -> ConfigSchema:\n"
        '        """Declare the keys this module reads (kdx config show lists them)."""\n'
        "        return ConfigSchema(\n"
        "            module=self.name,\n"
        "            fields=(\n"
        "                ConfigField(\n"
        '                    "greeting",\n'
        "                    kind=ConfigKind.STR,\n"
        '                    default="alive",\n'
        '                    description="Text the ping command reports.",\n'
        "                ),\n"
        "            ),\n"
        "        )\n\n"
        "    def register_cli(self, surface: Any) -> None:\n"
        "        surface.add_command(\n"
        "            CliCommand(\n"
        f'                name="{command}",\n'
        f'                help="{name} commands.",\n'
        "                subcommands=(\n"
        "                    CliCommand(\n"
        '                        name="ping",\n'
        f'                        help="Confirm {name} {wired(name)}.",\n'
        "                        args=(\n"
        "                            CliArgument(\n"
        '                                ("--json",),\n'
        '                                dest="as_json",\n'
        '                                action="store_true",\n'
        '                                help="Emit the report as JSON.",\n'
        "                            ),\n"
        "                        ),\n"
        "                        handler=self._ping,\n"
        "                        module_name=self.name,\n"
        "                    ),\n"
        "                ),\n"
        "            )\n"
        "        )\n\n"
        "    def start(self) -> None:\n"
        f'        self.logger.info("[✓] {name} ready")\n\n'
        "    def stop(self) -> None:\n"
        f'        self.logger.info("[i] {name} released")\n\n'
        "    def health(self) -> dict[str, Any]:\n"
        '        """Return counters the chassis can surface."""\n'
        '        return {"reports": self.reports}\n\n'
        "    def _ping(self, request: Any) -> int:\n"
        "        self.reports += 1\n"
        "        payload = {\n"
        '            "module": self.name,\n'
        '            "reports": self.reports,\n'
        '            "alive": True,\n'
        '            "greeting": self.config.get_str("greeting", "alive"),\n'
        "        }\n"
        '        if request.flag("as_json"):\n'
        "            dump_json(payload)\n"
        "            return 0\n"
        '        write_status(f"{self.name} answered {self.reports}")\n'
        "        return 0\n\n\n"
        f"MODULE = {class_name}Module()\n"
    )


def _import_path(root: Path, parent: Path) -> str | None:
    """Return the dotted package of *parent* when it is a module root of the project."""
    try:
        relative = parent.resolve().relative_to((root / "src").resolve())
    except ValueError:
        relative = None
    if relative is not None and len(relative.parts) >= 2 and relative.parts[-1] == "modules":
        return ".".join(relative.parts)
    try:
        inside = parent.resolve().relative_to((root / PACKAGE_MODULES_DIR).resolve())
    except ValueError:
        return None
    return ".".join(("kdx_core", "modules", *inside.parts))


def _write_test(
    parent: Path,
    name: str,
    project_root: Path | None,
    description: str,
) -> Path | None:
    """Add a real smoke test when the module lives inside the chassis package."""
    root = Path(project_root) if project_root is not None else None
    if root is None:
        return None
    dotted = _import_path(root, parent)
    if dotted is None:
        return None
    tests_dir = root / "tests"
    if not tests_dir.is_dir():
        tests_dir.mkdir(parents=True, exist_ok=True)
    target = tests_dir / f"test_{name}.py"
    imported = f"from {dotted}.{name}.module import MODULE\n"
    if len(imported) > LINE_LENGTH + 1:  # what 'ruff format' makes of a long import
        imported = imported.replace("import MODULE", "import (\n    MODULE,\n)")
        if imported.index("\n") > LINE_LENGTH:  # nothing is left to wrap
            imported = imported.replace("import (", "import (  # noqa: E501", 1)
    gap = "" if dotted.startswith("kdx_core.") else "\n"
    content = (
        f'"""Smoke tests for the {name} module."""\n\n'
        "from __future__ import annotations\n\n"
        "from kdx_core.kernel.contract import check_contract\n"
        f"{gap}{imported}\n\n"
        "def test_module_satisfies_the_contract() -> None:\n"
        f'    assert MODULE.name == "{name}"\n'
        "    assert check_contract(MODULE) == []\n\n\n"
        "def test_module_starts_clean() -> None:\n"
        '    assert MODULE.health()["reports"] == 0\n'
    )
    target.write_text(content, encoding="utf-8")
    return target


__all__ = [
    "MODULE_NAME_PATTERN",
    "ScaffoldError",
    "ScaffoldResult",
    "pascal_case",
    "scaffold_module",
    "validate_module_name",
]
