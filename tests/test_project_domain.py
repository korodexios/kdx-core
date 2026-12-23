"""The chassis knows the message domain of the project it runs (proposals 034 and 038)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kdx_core.cli.entry import main
from kdx_core.cli.init_project import init_project, project_from_inputs
from kdx_core.kernel.chassis import Chassis, ChassisOptions

POT = 'msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\n'


@pytest.fixture()
def shop(tmp_path: Path) -> Path:
    """A seeded project whose app module has a translated title."""
    root = tmp_path / "shop"
    init_project(root, project_from_inputs("pear_shop"))
    package = root / "src" / "pear_shop"
    manifest = package / "modules" / "app" / "kdx_module.toml"
    text = manifest.read_text(encoding="utf-8")
    shown = '[ui]\ntitle = "Pear Shop"\n'
    assert shown in text
    text = text.replace(shown, '[ui]\ntitle = "Pears"\ni18n = "pear_shop"\n')
    manifest.write_text(text, encoding="utf-8")
    entry = 'msgid "Pears"\nmsgstr "{}"\n'
    locales = package / "locales"
    (locales / "pear_shop.pot").write_text(POT + entry.format(""), encoding="utf-8")
    (locales / "sk").mkdir()
    (locales / "sk" / "pear_shop.po").write_text(POT + entry.format("Hrušky"), encoding="utf-8")
    return root


def args(root: Path, *more: str) -> list[str]:
    return ["--home", str(root), "--no-log-file", "--no-color", *more]


def test_the_console_speaks_the_projects_own_words(shop: Path) -> None:
    chassis = Chassis.create(ChassisOptions(home=shop, install_signals=False))
    chassis.initialize()
    try:
        console = chassis.registry.get("web_console").module  # type: ignore[union-attr]
        titles = {entry["module"]: entry["title"] for entry in console.manifest("sk")["modules"]}
        assert titles["app"] == "Hrušky"
    finally:
        chassis.shutdown()


def test_extract_writes_the_template_of_the_project_without_being_told(shop: Path, capsys) -> None:
    code = shop / "src" / "pear_shop" / "words.py"
    code.write_text(
        'from .i18n import translate\nLINE = translate("Ripe {count}", count=2)\n', encoding="utf-8"
    )
    assert main(args(shop, "locale", "extract")) == 0
    text = (shop / "src" / "pear_shop" / "locales" / "pear_shop.pot").read_text(encoding="utf-8")
    assert 'msgid "Ripe {count}"' in text and 'msgid "Pears"' in text
    capsys.readouterr()
    assert main(args(shop, "locale", "extract", "--check")) == 0
    assert main(args(shop, "locale", "todo", "sk", "--json")) == 0
    todo = json.loads(capsys.readouterr().out.split("\n", 1)[1])
    assert todo["domain"] == "pear_shop"
    assert "Ripe {count}" in [item["msgid"] for item in todo["items"]]


def test_a_named_domain_still_wins(shop: Path, capsys) -> None:
    assert main(args(shop, "locale", "todo", "sk", "--domain", "kdx", "--json")) == 0
    assert json.loads(capsys.readouterr().out)["domain"] == "kdx"


def test_a_folder_without_a_template_adds_no_domain(tmp_path: Path) -> None:
    from kdx_core.kernel.i18n import project_domains

    for package in ("with_words", "without", "kdx"):
        (tmp_path / package / "modules").mkdir(parents=True)
    for package in ("with_words", "kdx"):
        (tmp_path / package / "locales").mkdir()
        (tmp_path / package / "locales" / f"{package}.pot").write_text(POT, encoding="utf-8")
    roots = [tmp_path / name / "modules" for name in ("with_words", "without", "kdx")]
    assert project_domains([*roots, tmp_path / "plugins"]) == [
        ("with_words", tmp_path / "with_words" / "locales")
    ]


def test_doctor_names_a_domain_nobody_registered(shop: Path, capsys) -> None:
    manifest = shop / "src" / "pear_shop" / "modules" / "app" / "kdx_module.toml"
    text = manifest.read_text(encoding="utf-8")
    main(args(shop, "doctor", "--json"))
    assert "message-domain" not in capsys.readouterr().out
    manifest.write_text(text.replace('i18n = "pear_shop"', 'i18n = "typo"'), encoding="utf-8")
    main(args(shop, "doctor", "--json"))
    out = capsys.readouterr().out
    assert "message-domain" in out and "typo" in out
