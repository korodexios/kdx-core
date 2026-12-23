"""'kdx doctor' names words nobody reads: a manifest key, a sign-in method, a language."""

from __future__ import annotations

from pathlib import Path

import pytest

from kdx_core.kernel.chassis import Chassis, ChassisOptions
from kdx_core.kernel.diagnostics import DiagnosticCheck, DiagnosticSeverity
from kdx_core.kernel.unread_words import unread_checks

MANIFEST = """[module]
name = "shop"
version = "0.1.0"
description = "A shop."
entrypoint = "MODULE"
owner = "someone"
tags = ["demo"]
{line}
"""
CODE = """from kdx_core.kernel.contract import Module


class Shop(Module):
    name = "shop"
    version = "0.1.0"
    description = "A shop."

    def init(self, context: object) -> None:
        self.ready = True


MODULE = Shop()
"""


def checks(root: Path, config: str = "", line: str = "") -> list[DiagnosticCheck]:
    folder = root / "modules" / "shop"
    folder.mkdir(parents=True)
    (folder / "__init__.py").write_text(CODE, encoding="utf-8")
    (folder / "kdx_module.toml").write_text(MANIFEST.format(line=line), encoding="utf-8")
    (root / "kdx.yml").write_text(f"core:\n  log:\n    level: INFO\n{config}", encoding="utf-8")
    chassis = Chassis.create(ChassisOptions(home=root, extra_module_dirs=[root / "modules"]))
    try:
        assert "shop" in chassis.registry.names()
        return unread_checks(chassis)
    finally:
        chassis.shutdown()


def test_nothing_is_said_about_a_project_in_order(tmp_path: Path) -> None:
    assert checks(tmp_path, "  locale: sk\n  ui:\n    sign_in: [link]\n", "depends_on = []") == []


def test_a_misspelled_manifest_key_is_a_warning(tmp_path: Path) -> None:
    [found] = checks(tmp_path, line="depend_on = ['heartbeat']")
    assert found.severity is DiagnosticSeverity.WARNING and found.module == "shop"
    assert "depend_on" in found.message and "depends_on" in found.hint


def test_a_word_of_the_projects_own_is_only_a_note(tmp_path: Path) -> None:
    [found] = checks(tmp_path, line="shelf = 3")
    assert found.severity is DiagnosticSeverity.INFO
    assert "shelf" in found.message and "[metadata]" in found.hint


def test_an_unknown_way_to_sign_in_is_named(tmp_path: Path) -> None:
    [found] = checks(tmp_path, "  ui:\n    sign_in: [passwort, link]\n")
    assert found.severity is DiagnosticSeverity.WARNING
    assert "passwort" in found.message and "password" in found.hint and "link" not in found.message


@pytest.mark.parametrize(
    ("value", "severity"),
    [("xx", DiagnosticSeverity.INFO), ("'slovak language'", DiagnosticSeverity.WARNING)],
)
def test_a_language_nobody_translated_is_named(
    tmp_path: Path, value: str, severity: DiagnosticSeverity
) -> None:
    [found] = checks(tmp_path, f"  locale: {value}\n")
    assert found.severity is severity
    assert value.strip("'") in found.message and "English" in found.message


@pytest.mark.parametrize("value", ["auto", "en", "sk_SK"])
def test_a_known_language_needs_no_line(tmp_path: Path, value: str) -> None:
    assert checks(tmp_path, f"  locale: {value}\n") == []
