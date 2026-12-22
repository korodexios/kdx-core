"""Downstream proposals 001-005 (v0.8.2)."""

from __future__ import annotations

import copy
import importlib
import json
import logging
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml

from kdx_core import Chassis, ChassisOptions
from kdx_core.cli.entry import main
from kdx_core.cli.init_project import build_files, project_from_inputs
from kdx_core.cli.rpc_exit import render_remote_reply
from kdx_core.cli.scaffold import Surroundings, scaffold_module
from kdx_core.config import ConfigField, ConfigKind, ConfigSchema, LayeredConfig
from kdx_core.config.layered import redact_for_display
from kdx_core.config.mapping import PathKey
from kdx_core.config.secret_names import declare_secret_keys
from kdx_core.exceptions import ConfigValueError
from kdx_core.kernel.module_reload import reload_module
from kdx_core.kernel.process import ProcessError, ProcessSupervisor
from tests.conftest import PROJECT_CONFIG
from tests.test_ipc import base_args, ipc_chassis

PY = sys.executable
KEY = "modules.leases.clients"
FILE = """
modules:
  leases:
    clients:
      lxc-1: {vmid: 1, weight: 5}
      '0000:04:00.0': {vmid: 2}
"""


def load(tmp_path: Path, local: str = "", **options: Any) -> LayeredConfig:
    (tmp_path / "kdx.yml").write_text(FILE, encoding="utf-8")
    (tmp_path / "kdx.local.yml").write_text(local, encoding="utf-8")
    options.setdefault("environ", {})
    return LayeredConfig.load(
        config_file=tmp_path / "kdx.yml", local_config_file=tmp_path / "kdx.local.yml", **options
    )


# -- 005 ------------------------------------------------------------------------------
def test_a_file_subtree_reads_back_with_dotted_names(tmp_path: Path) -> None:
    config = load(tmp_path)
    expected = {"lxc-1": {"vmid": 1, "weight": 5}, "0000:04:00.0": {"vmid": 2}}
    assert config.get_mapping(KEY) == expected
    assert config.child("modules.leases").get_mapping("clients") == expected
    assert config.get_mapping(f"{KEY}.0000:04:00.0") == {"vmid": 2}
    assert config.get(f"{KEY}.0000:04:00.0.vmid") == 2
    assert config.with_cli_overrides({"core.name": "x"}).get_mapping(KEY) == expected
    assert config.get_mapping("modules.leases.none") == {}
    assert config.get_mapping("modules.leases.none", {"a": 1}) == {"a": 1}


def test_leaves_merge_with_precedence(tmp_path: Path) -> None:
    config = load(
        tmp_path,
        "modules: {leases: {clients: {lxc-1: {weight: 9}}}}",
        cli_overrides={f"{KEY}.0000:04:00.0.vmid": 7},
        environ={"KDX_MODULES__LEASES__CLIENTS__EXTRA__VMID": "3"},
    )
    assert config.get_mapping(KEY) == {
        "lxc-1": {"vmid": 1, "weight": 9},
        "0000:04:00.0": {"vmid": 7},
        "extra": {"vmid": "3"},
    }


def test_a_whole_mapping_shadows_the_layers_below(tmp_path: Path) -> None:
    local = "modules: {leases: {clients: {leak: {vmid: 4}}}}"
    config = load(tmp_path, local, cli_overrides={KEY: {"b": {"vmid": 9}}})
    assert config.get_mapping(KEY) == config.get(KEY) == {"b": {"vmid": 9}}
    assert config.child("modules.leases").keys() == ["clients"]
    assert config.get(f"{KEY}.leak.vmid") is None
    raw = load(tmp_path, environ={"KDX_MODULES__LEASES__CLIENTS": '{"c": {"vmid": 1}}'})
    assert raw.get_mapping(KEY) == {"c": {"vmid": 1}}


def test_core_mappings_still_merge() -> None:
    config = LayeredConfig(
        file_values={"core.env.aliases.OLD": "core.name"},
        cli_values={"core.env.aliases": {"NEW": "core.name"}},
    )
    assert set(config.env_aliases()) == {"OLD", "NEW"}


def test_keys_written_dotted_in_the_file(tmp_path: Path) -> None:
    (tmp_path / "kdx.yml").write_text(f"{KEY}.a: {{vmid: 1}}\n", encoding="utf-8")
    config = LayeredConfig.load(config_file=tmp_path / "kdx.yml", environ={})
    assert config.get_mapping(KEY) == {"a": {"vmid": 1}}


def test_a_path_key_survives_copy() -> None:
    key = PathKey(("a", "b.c"))
    assert key == "a.b.c"
    assert copy.deepcopy(key).parts == ("a", "b.c")


def test_a_returned_mapping_is_a_copy(tmp_path: Path) -> None:
    config = load(tmp_path, cli_overrides={KEY: {"b": {"list": [1]}}})
    config.get_mapping(KEY)["b"]["list"].append(2)
    assert config.get_mapping(KEY) == {"b": {"list": [1]}}


def test_the_mapping_kind_validates(tmp_path: Path) -> None:
    schema = ConfigSchema("leases", (ConfigField("clients", ConfigKind.MAPPING, required=True),))
    assert schema.validate(load(tmp_path)) == []
    assert schema.validate(LayeredConfig(file_values={KEY: {}})) == []
    assert "required" in schema.validate(LayeredConfig())[0].message
    for wrong in (5, "text", [1]):
        config = LayeredConfig(file_values={KEY: wrong})
        assert "must be a mapping" in schema.validate(config)[0].message
        with pytest.raises(ConfigValueError):
            config.get_mapping(KEY)


def test_secrets_inside_a_mapping_are_masked() -> None:
    shown = redact_for_display("project.items", {"a": {"token": "s3cret", "id": 1}})
    assert "s3cret" not in str(shown) and shown["a"]["id"] == 1
    declare_secret_keys(["project.vram_hidden"])
    assert "x1" not in str(redact_for_display("project.vram_hidden", {"a": "x1"}))
    assert "x1" not in str(redact_for_display("project.vram_hidden.a", "x1"))


# -- 004 ------------------------------------------------------------------------------
@pytest.fixture
def daemon(tmp_path: Path) -> Iterator[list[str]]:
    (tmp_path / "kdx.yml").write_text(PROJECT_CONFIG, encoding="utf-8")
    chassis = ipc_chassis(tmp_path)
    chassis.initialize()
    chassis.start()
    try:
        yield base_args(tmp_path)
    finally:
        chassis.shutdown()


def test_remote_json_is_json_and_an_error_is_json_too(
    daemon: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([*daemon, "--remote", "heartbeat", "status", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["name"] == "heartbeat"
    assert main([*daemon, "--remote", "heartbeat", "nosuch", "--json"]) == 1
    shown = capsys.readouterr()
    assert "nosuch" in json.loads(shown.out)["error"] and "nosuch" in shown.err
    assert main([*daemon, "--remote", "heartbeat", "status"]) == 0
    assert "exit code" in capsys.readouterr().out


def test_json_after_a_double_dash_is_data(capsys: pytest.CaptureFixture[str]) -> None:
    reply = {"ok": True, "result": {"output": "{}", "path": "x", "exit_code": 4}}
    assert render_remote_reply(200, reply, "x", ["--", "--json"]) == 4
    assert "exit code" in capsys.readouterr().out
    assert render_remote_reply(200, reply, "x", ["--json"]) == 4
    assert capsys.readouterr().out == "{}\n"
    render_remote_reply(200, {"ok": True, "result": [1]}, "x", ["--json"])
    assert json.loads(capsys.readouterr().out) == [1]


# -- 002 ------------------------------------------------------------------------------
@pytest.mark.parametrize("ui", ["none", "static", "react", "vue"])
@pytest.mark.parametrize("name", ["ab", "kdx-device-pool", "a-project-with-quite-a-long-name"])
def test_a_seeded_project_is_format_clean(tmp_path: Path, name: str, ui: str) -> None:
    files = build_files(project_from_inputs(name, ui=ui))
    for relative, text in files.items():
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    for module in ("gpu", "inventory_of_many_devices", "rack_" * 7 + "units"):
        parent = next((tmp_path / "src").iterdir()) / "modules"
        scaffold_module(parent, module, title="What it does.", within=Surroundings(tmp_path))
    for command in (["check"], ["format", "--check"]):
        result = subprocess.run(
            [PY, "-m", "ruff", *command, "src", "tests"],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stdout + result.stderr


def test_the_seeded_checks_include_the_format_check() -> None:
    files = build_files(project_from_inputs("fmt-demo"))
    workflow = yaml.safe_load(files[".github/workflows/ci.yml"])
    steps = [step.get("run") for step in workflow["jobs"]["check"]["steps"]]
    assert "uv run ruff format --check src tests" in steps
    assert "ruff format --check src tests" in files["Makefile"].split("\nlint:")[1].split("\n\n")[0]
    assert "ruff format --check" in files[".pre-commit-config.yaml"]


# -- 001 ------------------------------------------------------------------------------
class Recorder:
    def __init__(self) -> None:
        self.lines: list[tuple[int, str]] = []

    def debug(self, message: str, **_: Any) -> None:
        self.lines.append((logging.DEBUG, message))

    def info(self, message: str, **_: Any) -> None:
        self.lines.append((logging.INFO, message))

    def warning(self, message: str, **_: Any) -> None:
        self.lines.append((logging.WARNING, message))


def test_log_level_covers_start_output_and_finish() -> None:
    log = Recorder()
    runner = ProcessSupervisor(logger=log)
    runner.run([PY, "-c", "print('hi')"], log_level="debug")
    assert len(log.lines) == 3 and {level for level, _ in log.lines} == {logging.DEBUG}
    log.lines.clear()
    assert runner.run_json([PY, "-c", "print('{}')"], log_level="debug") == {}
    assert {level for level, _ in log.lines} == {logging.DEBUG}
    log.lines.clear()
    runner.run([PY, "-c", "print('hi')"])
    assert {level for level, _ in log.lines} == {logging.INFO}


def test_failures_stay_warnings_and_bad_options_are_refused() -> None:
    log = Recorder()
    runner = ProcessSupervisor(logger=log)
    runner.run([PY, "-c", "raise SystemExit(3)"], log_level="debug")
    runner.run([PY, "-c", "import time; time.sleep(30)"], log_level="debug", timeout=0.2)
    finished = [level for level, text in log.lines if "finished" in text]
    assert finished == [logging.WARNING, logging.WARNING]
    with pytest.raises(ValueError, match="log_level"):
        runner.run([PY, "-c", ""], log_level="loud")
    with pytest.raises(TypeError):
        runner.run([PY, "-c", ""], nonsense=1)  # type: ignore[call-arg]
    with pytest.raises(ProcessError, match="exited 3"):
        runner.run([PY, "-c", "raise SystemExit(3)"], check=True, log_level="debug")
    assert runner.active() == []


# -- 003 ------------------------------------------------------------------------------
MODULE = """
from kdx_core import Module

class Thing(Module):
    name = "thing"
    description = "fixture"
    version = "{version}"
    {extra}

MODULE = Thing()
"""


def project(root: Path, package: str, version: str = "0.1.0", extra: str = "seen = 0") -> Path:
    home = root / "src" / package / "modules" / "thing"
    home.mkdir(parents=True, exist_ok=True)
    (root / "src" / package / "__init__.py").write_text("", encoding="utf-8")
    (home / "__init__.py").write_text("from .module import MODULE\n", encoding="utf-8")
    (home / "module.py").write_text(MODULE.format(version=version, extra=extra), encoding="utf-8")
    (root / "kdx.yml").write_text(
        f"core: {{modules: {{extra_paths: [src/{package}/modules]}}}}\n", encoding="utf-8"
    )
    return root


def boot(root: Path) -> Chassis:
    return Chassis.create(
        ChassisOptions(
            home=root,
            environ={},
            install_signals=False,
            instance_lock=False,
            cli_overrides={"core.log.file_enabled": False, "core.ipc.enabled": False},
        )
    )


@pytest.fixture
def package(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[str]:
    name = "kdx_prop_three"
    monkeypatch.syspath_prepend(str(tmp_path / "src"))
    yield name
    for key in [k for k in sys.modules if k == name or k.startswith(f"{name}.")]:
        del sys.modules[key]


def live(chassis: Chassis) -> Any:
    return chassis.registry.require("thing").module


def test_the_live_module_is_the_packages_own(tmp_path: Path, package: str) -> None:
    root = project(tmp_path, package)
    chassis = boot(root)
    exported = importlib.import_module(f"{package}.modules.thing.module")
    assert live(chassis) is exported.MODULE
    chassis.shutdown()
    second = boot(root)
    assert isinstance(live(second), exported.Thing) and live(second) is not exported.MODULE
    second.shutdown()


def test_a_module_whose_class_takes_arguments_is_reused(tmp_path: Path, package: str) -> None:
    root = project(tmp_path, package, extra="def __init__(self, x=1): super().__init__()")
    first, second = boot(root), boot(root)
    assert live(first) is live(second)


def test_a_second_project_with_the_same_package_name_is_not_mixed_up(
    tmp_path: Path, package: str
) -> None:
    boot(project(tmp_path, package))
    other = boot(project(tmp_path / "other", package, version="0.2.0"))
    assert live(other).version == "0.2.0"
    assert type(live(other)).__module__.startswith("kdx_ext_")


def test_a_broken_project_module_is_a_reported_failure(tmp_path: Path, package: str) -> None:
    root = project(tmp_path, package)
    broken = root / "src" / package / "modules" / "thing" / "module.py"
    broken.write_text("raise RuntimeError('boom')\n", encoding="utf-8")
    failures = boot(root).discovery.failures
    assert any("boom" in item.message for item in failures)


def test_reload_replaces_and_restores_the_real_name(tmp_path: Path, package: str) -> None:
    root = project(tmp_path, package)
    chassis = boot(root)
    chassis.start(ipc=False)
    dotted = f"{package}.modules.thing"
    try:
        project(root, package, version="0.2.0")
        assert reload_module(chassis, "thing").reloaded
        assert live(chassis).version == "0.2.0"
        assert live(chassis) is importlib.import_module(f"{dotted}.module").MODULE
        good = live(chassis)
        project(root, package, version="0.3.0", extra="def start(self): raise OSError('no')")
        report = reload_module(chassis, "thing")
        assert report.rolled_back and live(chassis) is good
        assert importlib.import_module(f"{dotted}.module").MODULE is good
        assert sys.modules[f"{package}.modules"].thing.MODULE is good  # type: ignore[attr-defined]
        project(root, package, version="0.4.0", extra="syntax error here")
        assert not reload_module(chassis, "thing").reloaded
        assert importlib.import_module(f"{dotted}.module").MODULE is good
    finally:
        chassis.shutdown()
