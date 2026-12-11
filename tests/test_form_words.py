"""The words of the core's own forms: every argument's heading is in the console's catalogues."""

from __future__ import annotations

import re
from typing import Any

import pytest

from korodexios_core.kernel.cli_contract import CliArgument, CliCommand
from korodexios_core.modules.job_queue.module import JobQueueModule
from korodexios_core.modules.web_console import users_screen
from korodexios_core.modules.web_console.module import STATIC_DIR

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


def core_form_arguments() -> list[CliArgument]:
    """The arguments of every form panel the core's own modules declare."""
    surface = _Surface()
    JobQueueModule().register_cli(surface)  # type: ignore[arg-type]
    queue = surface.commands[0]
    submit = next(c for c in queue.subcommands if c.name == "submit")
    add = users_screen._writing_commands("web_console")[0]
    return [*submit.args, *add.args]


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
