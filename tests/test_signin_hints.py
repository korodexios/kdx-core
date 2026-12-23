"""The sign-in page names only real commands, and speaks English where no catalogue exists.

A person locked out of the console can only act on what the sign-in page tells them, so
every ``kdx ...`` it writes (in ``shell.html``, ``shell-signin.js`` and the sign-in strings of
every catalogue, translations included) must parse in the real CLI. The sign-in strings are
the catalogue entries whose reference names ``static/shell-signin.js``.
"""

from __future__ import annotations

import re
from pathlib import Path

from kdx_core.cli.entry import main
from kdx_core.kernel.chassis import Chassis
from kdx_core.kernel.ipc import IpcRequest
from kdx_core.kernel.po import PoEntry, parse_po
from kdx_core.modules.web_console.front import STATIC_DIR
from kdx_core.modules.web_console.module import (
    I18N_PATH,
    WEB_LOCALES_DIR,
    WebConsoleModule,
)

from .test_ipc import ipc_chassis

SIGN_IN_FILES = ("shell.html", "shell-signin.js")
SIGN_IN_REF = "static/shell-signin.js"
LOCALES = ("cs", "de", "es", "fr", "pl", "sk")
# kdx, then words a command line is made of: sub-commands, flags and NAME-like placeholders
COMMAND = re.compile(r"\bkdx((?:[ \t]+(?:--?[a-z][a-z0-9-]*|[a-z][a-z0-9-]*|[A-Z][A-Z_]*))+)")
NEEDED = ("kdx tls init", "kdx run --tls", "kdx users passwd", "kdx ui link", "kdx ui setup-code")


def commands_in(text: str) -> set[str]:
    """Return every ``kdx ...`` command line written in *text*."""
    return {"kdx" + match.group(1) for match in COMMAND.finditer(text)}


def sign_in_entries(path: Path) -> list[PoEntry]:
    return [e for e in parse_po(path.read_text(encoding="utf-8")) if SIGN_IN_REF in e.where]


def catalogues() -> list[Path]:
    return [WEB_LOCALES_DIR / "kdx-web.pot"] + [
        WEB_LOCALES_DIR / locale / "kdx-web.po" for locale in LOCALES
    ]


def page_commands() -> set[str]:
    found: set[str] = set()
    for name in SIGN_IN_FILES:
        found |= commands_in((STATIC_DIR / name).read_text(encoding="utf-8"))
    for path in catalogues():
        for entry in sign_in_entries(path):
            found |= commands_in(entry.msgid) | commands_in(entry.msgstr)
    return found


def test_the_sign_in_page_tells_how_to_get_in() -> None:
    found = page_commands()
    for needed in NEEDED:
        assert any(line.startswith(needed) for line in found), (needed, sorted(found))


def test_every_command_the_sign_in_page_names_parses(project_root: Path) -> None:
    base = ["--home", str(project_root), "--no-log-file", "--no-color"]
    broken = [
        line for line in sorted(page_commands()) if main([*base, *line.split()[1:], "--help"]) != 0
    ]
    assert not broken, broken


def test_the_command_finder_stops_at_prose_and_catches_a_wrong_command(project_root: Path) -> None:
    assert commands_in("The admin runs: kdx users passwd YOUR_NAME.") == {
        "kdx users passwd YOUR_NAME"
    }
    assert commands_in("run 'kdx tls init', then 'kdx run --tls'") == {
        "kdx tls init",
        "kdx run --tls",
    }
    base = ["--home", str(project_root), "--no-log-file", "--no-color"]
    assert main([*base, "tls", "start", "--help"]) != 0  # a made-up command is caught


def test_every_sign_in_string_is_in_every_catalogue_and_complete_in_slovak() -> None:
    template = {e.msgid for e in sign_in_entries(WEB_LOCALES_DIR / "kdx-web.pot")}
    assert len(template) >= 20, "the sign-in strings are tagged #: static/shell-signin.js"
    for locale in LOCALES:
        path = WEB_LOCALES_DIR / locale / "kdx-web.po"
        done = {e.msgid for e in parse_po(path.read_text(encoding="utf-8")) if e.translated}
        assert template <= done, (locale, sorted(template - done))


def _console(chassis: Chassis) -> WebConsoleModule:
    record = chassis.registry.get("web_console")
    assert record is not None and isinstance(record.module, WebConsoleModule)
    return record.module


def test_a_browser_language_without_a_catalogue_gets_english(project_root: Path) -> None:
    template = {e.msgid for e in sign_in_entries(WEB_LOCALES_DIR / "kdx-web.pot")}
    assert template

    def page(accept: str) -> dict[str, str]:
        request = IpcRequest(
            method="GET", path=I18N_PATH, query={}, headers={"Accept-Language": accept}
        )
        answer = _console(chassis)._i18n_route(request)
        return {"locale": answer["locale"], **{m: answer["messages"][m] for m in template}}

    chassis = ipc_chassis(project_root)
    chassis.initialize()
    try:
        japanese = page("ja-JP,ja;q=0.9")
        assert japanese.pop("locale") == "en"
        assert all(text == source for source, text in japanese.items())
        slovak = page("sk-SK,sk;q=0.9,en;q=0.5")
        assert slovak.pop("locale") == "sk"
        assert slovak["Remember me"] == "Zapamätať si ma"
    finally:
        chassis.shutdown()
