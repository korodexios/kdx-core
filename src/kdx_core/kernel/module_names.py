"""The import name of a project module: its real one when it lives under ``<root>/src``.

Discovery used to import every project module under a synthetic name, so the class of the
live module was not the class ``from <pkg>.modules.<name>.module import ...`` gives. A module
inside the project's own package is now imported by its dotted name; a loose plugin directory
keeps the synthetic one.
"""

from __future__ import annotations

import contextlib
import importlib
import importlib.util
import inspect
import re
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

from ..constants import MODULE_PACKAGE
from ..exceptions import ModuleDiscoveryError

SYNTHETIC_PREFIX = "kdx_ext_"
_HANDED_OUT = "__kdx_instance_taken__"


@contextlib.contextmanager
def temporary_sys_path(directory: Path) -> Iterator[str]:
    """Expose *directory* on sys.path so a plugin can import sibling helpers.

    A missing directory is skipped, so a project without a ``src`` layout simply
    adds nothing to the import path.
    """
    entry = str(directory)
    added = entry not in sys.path and directory.is_dir()
    if added:
        sys.path.insert(0, entry)
    try:
        yield entry
    finally:
        if added:
            with contextlib.suppress(ValueError):
                sys.path.remove(entry)


def slug(text: str) -> str:
    """Return *text* as a lower-case identifier fragment."""
    cleaned = re.sub(r"[^a-z0-9_]+", "_", str(text).lower()).strip("_")
    return cleaned or "ext"


def import_name(entry_file: Path, package_dir: Path | None, src: Path) -> str:
    """Return the name an external module is imported under."""
    return _dotted_name(package_dir or entry_file.with_suffix(""), src) or _synthetic_name(
        entry_file, package_dir
    )


def _synthetic_name(entry_file: Path, package_dir: Path | None) -> str:
    target = package_dir or entry_file.with_suffix("")
    return f"{SYNTHETIC_PREFIX}{slug(target.parent.name)}_{slug(target.name)}"


def _dotted_name(target: Path, src: Path) -> str:
    """Return the dotted name of *target* under *src*, or '' when it cannot have one.

    The top-level name must be a package of this very project: a second project in the same
    process, or an installed package with the same name, must never answer in its place.
    """
    try:
        parts = target.resolve().relative_to(src.resolve()).parts
    except (OSError, ValueError):
        return ""
    if len(parts) < 2 or not all(part.isidentifier() for part in parts):
        return ""
    if not (src / parts[0] / "__init__.py").is_file():
        return ""
    for depth in range(1, len(parts) + 1):
        loaded = sys.modules.get(".".join(parts[:depth]))
        if loaded is not None and not _is_loaded_from(loaded, src.joinpath(*parts[:depth])):
            return ""
    return ".".join(parts)


def _is_loaded_from(module: Any, target: Path) -> bool:
    paths: Sequence[str] = list(getattr(module, "__path__", ()))
    if not paths:
        paths = [str(Path(str(getattr(module, "__file__", ""))).with_suffix(""))]
    return any(Path(path).resolve() == target.resolve() for path in paths)


def live_instance(module: Any, resolved: Any, instance: Any) -> Any:
    """Return the instance this boot drives for an entry point of an imported package.

    The first boot drives the very object the package exports. The code stays imported, so
    a later boot in the same process (a test suite) would meet a module that already ran:
    it gets a fresh instance of the same class when the class takes no arguments.
    """
    name = str(getattr(module, "__name__", ""))
    if instance is not resolved or name.startswith(MODULE_PACKAGE):
        return instance  # a class or factory made a fresh one; built-ins manage reuse themselves
    if not getattr(module, _HANDED_OUT, False):
        setattr(module, _HANDED_OUT, True)
        return instance
    try:
        if inspect.signature(type(instance)).parameters:
            return instance
    except (TypeError, ValueError):
        return instance
    return type(instance)()


def load_module(module_name: str, entry_file: Path, package_dir: Path | None) -> Any:
    """Import a module by its real name, or run a loose plugin under its synthetic one."""
    if not module_name.startswith(SYNTHETIC_PREFIX):
        return importlib.import_module(module_name)
    return _execute(module_name, entry_file, package_dir)


def _execute(module_name: str, entry_file: Path, package_dir: Path | None) -> Any:
    """Run a plugin's code under its synthetic name, fresh on every call."""
    spec = importlib.util.spec_from_file_location(
        module_name,
        entry_file if package_dir is None else package_dir / "__init__.py",
        submodule_search_locations=None if package_dir is None else [str(package_dir)],
    )
    if spec is None or spec.loader is None:
        raise ModuleDiscoveryError(
            f"cannot build an import spec for {entry_file}", module_name=module_name, stage="import"
        )
    module_obj = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module_obj
    try:
        spec.loader.exec_module(module_obj)
    except Exception:
        sys.modules.pop(module_name, None)
        raise
    return module_obj
