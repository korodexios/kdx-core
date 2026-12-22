"""Scaffolding tests: generated packages compile, load, and satisfy the contract."""

from __future__ import annotations

import importlib.util
import py_compile
from pathlib import Path

import pytest

from kdx_core.cli.scaffold import (
    ScaffoldError,
    Surroundings,
    pascal_case,
    scaffold_module,
    validate_module_name,
)
from kdx_core.kernel.contract import check_contract


def project(tmp_path: Path) -> Path:
    """Return a chassis-like project root with a modules dir and a tests dir."""
    root = tmp_path / "project"
    (root / "kdx_core" / "modules").mkdir(parents=True)
    (root / "tests").mkdir()
    return root


def test_pascal_case_matches_module_names() -> None:
    assert pascal_case("backup_engine") == "BackupEngine"
    assert pascal_case("a") == "A"
    assert pascal_case("core_api_v2") == "CoreApiV2"


def test_validate_module_name_accepts_and_rejects() -> None:
    assert validate_module_name(" backup_engine ") == "backup_engine"
    for bad in ("", "BadName", "9lives", "with-dash", "two words"):
        with pytest.raises(ScaffoldError):
            validate_module_name(bad)


def test_scaffold_writes_a_working_package(tmp_path: Path) -> None:
    root = project(tmp_path)
    modules = root / "kdx_core" / "modules"
    result = scaffold_module(
        modules, "demo_plugin", title="Demo plugin.", within=Surroundings(root)
    )
    assert [item.name for item in result.created] == [
        "kdx_module.toml",
        "module.py",
        "__init__.py",
    ]
    assert result.test_file is not None and result.test_file.name == "test_demo_plugin.py"
    for item in result.created:
        py_compile.compile(str(item), doraise=True)
    spec = importlib.util.spec_from_file_location("scaffolded_demo", result.directory / "module.py")
    assert spec is not None and spec.loader is not None
    module_obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module_obj)
    assert check_contract(module_obj.MODULE) == []
    assert module_obj.MODULE.name == "demo_plugin"
    assert module_obj.MODULE.health()["reports"] == 0


def test_scaffold_refuses_existing_module_without_force(tmp_path: Path) -> None:
    root = project(tmp_path)
    modules = root / "kdx_core" / "modules"
    scaffold_module(modules, "demo_plugin", within=Surroundings(root))
    with pytest.raises(ScaffoldError, match="already holds a module") as excinfo:
        scaffold_module(modules, "demo_plugin", within=Surroundings(root))
    assert excinfo.value.hint
    replaced = scaffold_module(modules, "demo_plugin", force=True, within=Surroundings(root))
    assert replaced.replaced is True


def test_scaffold_outside_the_package_skips_the_test_file(tmp_path: Path) -> None:
    root = project(tmp_path)
    plugins = tmp_path / "my_plugins"
    result = scaffold_module(plugins, "loose_plugin", within=Surroundings(root))
    assert result.test_file is None
    assert result.directory == plugins / "loose_plugin"


def test_a_project_module_cannot_take_a_name_the_core_owns(tmp_path: Path) -> None:
    """Review 2026-11-08, Q3: 'metrics' is a built-in module and 'status' a command."""
    root = project(tmp_path)
    modules = root / "kdx_core" / "modules"
    for taken in ("metrics", "status", "wiki", "db"):
        with pytest.raises(ScaffoldError) as caught:
            scaffold_module(modules, taken)
        assert "already taken" in str(caught.value)
    assert not (modules / "metrics").exists()
    assert scaffold_module(modules, "sampler").directory == modules / "sampler"


def test_a_prerelease_sorts_below_its_release() -> None:
    """Review 2026-11-08, V1: a module needing >=0.7.0 must not load on 0.7.0rc1."""
    from kdx_core.version import parse_version

    assert parse_version("0.7.0rc1").as_tuple() < parse_version("0.7.0").as_tuple()
    assert parse_version("0.7.0").as_tuple() < parse_version("0.7.1").as_tuple()
    assert parse_version("0.7.0rc1").as_tuple() < parse_version("0.7.0rc2").as_tuple()
    assert parse_version("0.6.9").as_tuple() < parse_version("0.7.0rc1").as_tuple()


def test_version_info_orders_like_its_own_tuple() -> None:
    """The operators follow as_tuple(): 0.7.2rc1 is below 0.7.2, not above it."""
    from kdx_core.version import parse_version

    rc = parse_version("0.7.2rc1")
    release = parse_version("0.7.2")
    assert rc < release
    assert rc <= release
    assert release > rc
    assert release >= rc
    assert not (release < rc)
    assert not (release <= rc)
    assert parse_version("0.7.2rc1") < parse_version("0.7.2rc2")
    assert parse_version("0.7.1") < rc
    assert parse_version("0.7.3") > release
    assert release == parse_version("0.7.2")
    assert sorted([release, rc, parse_version("0.7.1")]) == [
        parse_version("0.7.1"),
        rc,
        release,
    ]
