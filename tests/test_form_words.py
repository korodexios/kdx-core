"""The words of the core's own forms: every argument's heading is in the console's catalogues."""

from __future__ import annotations

import re
import tomllib
from importlib import import_module
from typing import Any

import pytest

from korodexios_core.kernel.cli_contract import CliArgument, CliCommand
from korodexios_core.modules.web_console.module import STATIC_DIR

MODULES = STATIC_DIR.parent.parent
LOCALES = STATIC_DIR.parent / "locales"
LANGUAGES = ("sk", "cs", "de", "es", "fr", "pl")


class _Surface:
    def __init__(self) -> None:
        self.commands: list[CliCommand] = []

    def add_command(self, command: CliCommand) -> None:
        self.commands.append(command)


def words_of(argument: CliArgument) -> str:
    """The heading the shell's fieldWords gives an argument (kept in step by test_ui_shell)."""
    dest = argument.destination()
    if dest == "as_json":
        return "JSON output"
    text = re.sub(r"[_-]+", " ", dest.lstrip("-")).strip()
    return text[:1].upper() + text[1:]


def _form_commands(manifest: dict[str, Any]) -> list[str]:
    """The commands a module's form panels and form-opening row actions run."""
    found: list[str] = []
    for panel in manifest.get("ui", {}).get("panels", []):
        if panel.get("type") == "form":
            found.append(panel["command"])
        found += [a["command"] for a in panel.get("actions", []) if a.get("form")]
    return found


def core_form_arguments() -> list[CliArgument]:
    """The arguments of every form the core's own module manifests declare."""
    surface = _Surface()
    wanted: list[str] = []
    for manifest_path in sorted(MODULES.glob("*/kdx_module.toml")):
        manifest = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
        commands = _form_commands(manifest)
        if not commands:
            continue
        wanted += commands
        module = import_module(f"korodexios_core.modules.{manifest_path.parent.name}.module").MODULE
        module.register_cli(surface)
    known = {path: c for top in surface.commands for path, c in top.walk()}
    missing = [path for path in wanted if path not in known]
    assert not missing, f"a core form runs a command no module registers: {missing}"
    return [arg for path in wanted for arg in known[path].args]


def _pairs(text: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for match in re.finditer(r'^msgid "(.*)"\nmsgstr "(.*)"$', text, flags=re.MULTILINE):
        found[match.group(1)] = match.group(2)
    return found


def test_the_core_forms_have_words() -> None:
    assert {words_of(a) for a in core_form_arguments()} >= {
        "Name",
        "Role",
        "Password",
        "Kind",
        "Payload",
        "Max attempts",
        "Delay",
        "JSON output",
    }


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_core_form_word_is_translated(language: str) -> None:
    template = _pairs((LOCALES / "korodexios-web.pot").read_text(encoding="utf-8"))
    translated: dict[str, Any] = _pairs(
        (LOCALES / language / "korodexios-web.po").read_text(encoding="utf-8")
    )
    for word in sorted({words_of(a) for a in core_form_arguments()}):
        assert word in template, f"{word!r} is not in korodexios-web.pot"
        assert translated.get(word), f"{word!r} has no {language} translation"
