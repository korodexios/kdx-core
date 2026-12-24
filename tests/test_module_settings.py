"""Settings a module declares from what it stores, in the reader's language, changed by itself."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from kdx_core import Chassis, ChassisOptions
from kdx_core.cli.config_edit import schema_view
from kdx_core.cli.entry import main
from kdx_core.config.editor import ConfigEditError
from kdx_core.kernel import i18n_extract
from kdx_core.kernel.ipc import IpcRequest

HUB = """
from kdx_core import ConfigField, ConfigSchema, Module


class Hub(Module):
    name = "hub"
    description = "one setting for each stored project"
    version = "0.1.0"

    def rows(self):
        if self.context is None:
            return []
        path = self.context.paths.root / "rows.txt"
        return path.read_text().split() if path.exists() else []

    def config_schema(self):
        return ConfigSchema(module="hub", fields=(
            ConfigField("pace", kind="int", default=5, label="Pace", description="Seconds."),
            *(ConfigField(f"address.{row}", default="") for row in self.rows()),
            *(ConfigField(f"token.{row}", secret=True) for row in self.rows()),
        ))

    def on_config_reload(self, config):
        self.seen = config.get_int("pace", 5)


MODULE = Hub
"""
MANIFEST = """[module]
name = "hub"
description = "one setting for each stored project"
version = "0.1.0"
entrypoint = "module.MODULE"

[ui]
title = "Hub"
i18n = "hub"
"""
PO = 'msgid ""\nmsgstr ""\n\nmsgid "Pace"\nmsgstr "Tempo"\n\nmsgid "Seconds."\nmsgstr "Sekundy."\n'


@pytest.fixture()
def root(tmp_path: Path) -> Path:
    package = tmp_path / "modules" / "hub"
    package.mkdir(parents=True)
    (tmp_path / "modules" / "__init__.py").write_text("", encoding="utf-8")
    (package / "__init__.py").write_text("from . import module\n", encoding="utf-8")
    (package / "module.py").write_text(HUB, encoding="utf-8")
    (package / "kdx_module.toml").write_text(MANIFEST, encoding="utf-8")
    (tmp_path / "kdx.yml").write_text(
        "core:\n  modules:\n    extra_paths: [modules]\n  ipc:\n    port: 0\n", encoding="utf-8"
    )
    (tmp_path / "rows.txt").write_text("gallery\n", encoding="utf-8")
    return tmp_path


def run(root: Path, *words: str) -> int:
    return main(["--home", str(root), "--no-log-file", "--no-color", *words])


@pytest.fixture()
def chassis(root: Path) -> Any:
    made = Chassis.create(
        ChassisOptions(
            home=root,
            environ={},
            install_signals=False,
            cli_overrides={"core.log.file_enabled": False},
        )
    )
    made.initialize()
    yield made
    made.shutdown()


def test_the_command_knows_a_key_that_comes_from_a_stored_row(root: Path, capsys: Any) -> None:
    assert run(root, "config", "set", "modules.hub.address.gallery", "http://a") == 0
    assert "gallery: http://a" in (root / "kdx.local.yml").read_text(encoding="utf-8")
    capsys.readouterr()
    assert run(root, "config", "schema", "--module", "hub", "--json") == 0
    keys = [row["key"] for row in json.loads(capsys.readouterr().out)["keys"]]
    assert "modules.hub.address.gallery" in keys and "modules.hub.token.gallery" in keys
    assert run(root, "config", "unset", "modules.hub.address.gallery") == 0


def test_a_key_nobody_declares_is_still_refused(root: Path, capsys: Any) -> None:
    assert run(root, "config", "set", "modules.hub.address.nobody", "x") == 2
    assert "not a key" in "".join(capsys.readouterr())
    assert run(root, "config", "set", "modules.nobody.x", "x") == 2


def test_a_row_added_while_the_daemon_runs_has_its_keys(root: Path, chassis: Any) -> None:
    (root / "rows.txt").write_text("gallery lab\n", encoding="utf-8")
    keys = [row["key"] for row in schema_view(chassis, module="hub")]
    assert "modules.hub.address.lab" in keys


def test_a_module_changes_its_own_settings(root: Path, chassis: Any) -> None:
    chassis.start(ipc=False)
    scope = chassis.context.scope("hub")
    (root / "rows.txt").write_text("gallery lab\n", encoding="utf-8")
    report = scope.save_settings({"pace": 9, "address.lab": "http://lab"})
    assert report["reloaded"] is True
    assert {row["key"] for row in report["keys"]} == {
        "modules.hub.pace",
        "modules.hub.address.lab",
    }
    assert chassis.registry.get("hub").module.seen == 9
    assert chassis.config.get("modules.hub.address.lab") == "http://lab"
    scope.save_settings(unset=["pace"])
    assert chassis.registry.get("hub").module.seen == 5


@pytest.mark.parametrize("key", ["core.log.level", "modules.wiki.root", "unknown"])
def test_a_module_changes_nothing_else(chassis: Any, key: str) -> None:
    with pytest.raises(ConfigEditError):
        chassis.context.scope("hub").save_settings({key: "DEBUG"})


def test_a_command_tells_the_daemon_only_when_there_is_one(chassis: Any) -> None:
    report = chassis.context.scope("hub").save_settings({"pace": 7})
    assert report["reloaded"] is False
    assert report["keys"][0]["applied"] == "saved"


def test_a_secret_is_sealed_and_masked_in_the_report(root: Path, chassis: Any) -> None:
    report = chassis.context.scope("hub").save_settings({"token.gallery": "abc-secret-1"})
    assert "abc-secret-1" not in json.dumps(report)
    for path in (path for path in root.rglob("*") if path.is_file()):
        assert b"abc-secret-1" not in path.read_bytes(), path


def test_the_settings_speak_the_language_of_the_page(root: Path, chassis: Any) -> None:
    locales = root / "words"
    (locales / "sk").mkdir(parents=True)
    (locales / "sk" / "hub.po").write_text(PO, encoding="utf-8")
    chassis.context.i18n.register("hub", locales)
    console = chassis.registry.get("web_console").module
    request = IpcRequest(
        method="GET",
        path="/api/v1/ui/config/schema",
        query={"module": ["hub"], "locale": ["sk"]},
        payload=None,
        headers={},
    )
    rows = {row["name"]: row for row in console._config_schema_route(request)["keys"]}
    assert (rows["pace"]["label"], rows["pace"]["description"]) == ("Tempo", "Sekundy.")
    assert rows["address.gallery"]["label"] == ""


def test_extract_collects_the_words_of_a_setting() -> None:
    found = [item.message for item in i18n_extract.scan_source(HUB, "module.py")]
    assert "Pace" in found and "Seconds." in found
