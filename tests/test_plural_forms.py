"""Counts have the forms of their language, from the source call to the catalogue and back."""

from __future__ import annotations

from pathlib import Path

import pytest

from kdx_core.cli import render
from kdx_core.kernel.i18n import I18n
from kdx_core.kernel.i18n_extract import compose_po, new_po, render_pot, scan_tree, todo_items
from kdx_core.kernel.plurals import form, forms, header
from kdx_core.kernel.po import parse_po

ONE, MANY = "{count} file copied to {path}", "{count} files copied to {path}"
SLOVAK = [
    "{count} súbor skopírovaný do {path}",
    "{count} súbory skopírované do {path}",
    "{count} súborov skopírovaných do {path}",
]


def source(folder: Path) -> str:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "app.py").write_text(
        f"write_line(ntr({ONE!r}, {MANY!r}, n, path=p))\nwrite_line(tr('done'))\n",
        encoding="utf-8",
    )
    return render_pot("demo", scan_tree(folder, extra=()))


def service(folder: Path, updates: dict[str, object], locale: str = "sk") -> I18n:
    template = source(folder / "src")
    text, _, rejected = compose_po("demo", locale, template, "", updates)
    assert rejected == {}
    (folder / locale).mkdir()
    (folder / "demo.pot").write_text(template, encoding="utf-8")
    (folder / locale / "demo.po").write_text(text, encoding="utf-8")
    made = I18n(locale)
    made.register("demo", folder)
    return made


@pytest.mark.parametrize(
    ("locale", "counts"),
    [
        ("sk", {1: 0, 2: 1, 4: 1, 5: 2, 0: 2, 22: 2}),
        ("cs_CZ", {1: 0, 3: 1, 11: 2}),
        ("pl", {1: 0, 2: 1, 12: 2, 22: 1, 25: 2}),
        ("fr", {0: 0, 1: 0, 2: 1}),
        ("de", {0: 1, 1: 0, 2: 1}),
        ("ja", {1: 0, 5: 0}),
        ("xx", {1: 0, 2: 1}),
    ],
)
def test_each_language_picks_its_own_form(locale: str, counts: dict[int, int]) -> None:
    assert {count: form(locale, count) for count in counts} == counts
    assert f"nplurals={forms(locale)};" in header(locale)
    assert all(form(locale, count) < forms(locale) for count in range(130))


def test_a_count_is_shown_in_the_form_of_the_language(tmp_path: Path) -> None:
    made = service(tmp_path, {ONE: SLOVAK, "done": "hotovo"})
    said = [made.translate_plural(ONE, MANY, n, domain="demo", path="/b") for n in (1, 3, 5)]
    assert said == [
        text.format(count=n, path="/b") for text, n in zip(SLOVAK, (1, 3, 5), strict=True)
    ]
    assert made.translate("done", domain="demo") == "hotovo"
    assert made.messages("demo") == {"done": "hotovo"}, "a page gets plain texts only"
    [report] = made.check("demo")
    assert report.complete and report.total == report.translated == 2


def test_without_a_translation_it_is_good_english(tmp_path: Path) -> None:
    made = I18n("sk")
    assert made.translate_plural(ONE, MANY, 1, path="/b") == "1 file copied to /b"
    assert made.translate_plural(ONE, MANY, 0, path="/b") == "0 files copied to /b"
    assert render.ntr(ONE, MANY, 1, path="/b") == "1 file copied to /b"
    assert render.ntr(ONE, MANY, 2, path="/b") == "2 files copied to /b"


def test_the_terminal_uses_the_installed_language(tmp_path: Path) -> None:
    made = service(tmp_path, {ONE: SLOVAK})
    made.register("kdx", tmp_path / "none")
    render.set_translator(
        made.translate, lambda *a, **k: made.translate_plural(*a, domain="demo", **k)
    )
    try:
        assert render.ntr(ONE, MANY, 5, path="/b") == "5 súborov skopírovaných do /b"
    finally:
        render.set_translator(None)
    assert render.ntr(ONE, MANY, 5, path="/b") == "5 files copied to /b"


def test_a_translator_is_told_how_many_forms_there_are(tmp_path: Path) -> None:
    template = source(tmp_path / "src")
    fresh = new_po("demo", "sk", template)
    assert '"Language: sk\\n"' in fresh.splitlines()
    assert f'"Plural-Forms: {header("sk")}\\n"' in fresh.splitlines()
    assert fresh.count("msgstr[") == 3 and "msgstr[2]" in fresh
    asked = {item.msgid: item.as_dict() for item in todo_items(template, fresh, "sk")}
    assert asked[ONE]["plural"] == MANY and asked[ONE]["forms"] == 3
    assert "plural" not in asked["done"]


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        ("{count} súborov do {path}", "3 plural forms"),
        (SLOVAK[:2], "3 plural forms"),
        ([*SLOVAK[:2], " "], "empty"),
        ([*SLOVAK[:2], "veľa súborov"], "placeholders"),
    ],
)
def test_a_wrong_answer_is_refused(tmp_path: Path, answer: object, reason: str) -> None:
    template = source(tmp_path / "src")
    _, applied, rejected = compose_po("demo", "sk", template, "", {ONE: answer})
    assert applied == {} and reason in rejected[ONE]
    _, applied, rejected = compose_po("demo", "sk", template, "", {"done": ["a", "b", "c"]})
    assert applied == {} and "no plural" in rejected["done"]


def test_forms_survive_a_merge_and_a_text_that_left(tmp_path: Path) -> None:
    template = source(tmp_path / "src")
    text, _, _ = compose_po("demo", "sk", template, "", {ONE: SLOVAK})
    again, _, _ = compose_po("demo", "sk", template, text, {})
    assert again == text
    (tmp_path / "src" / "app.py").write_text("tr('done')\n", encoding="utf-8")
    without, _, _ = compose_po(
        "demo", "sk", render_pot("demo", scan_tree(tmp_path / "src", extra=())), text, {}
    )
    assert f'#~ msgstr[1] "{SLOVAK[1]}"' in without and ONE not in [
        e.msgid for e in parse_po(without)
    ]
    back, _, _ = compose_po("demo", "sk", template, without, {})
    [entry] = [entry for entry in parse_po(back) if entry.msgid == ONE]
    assert entry.fuzzy and list(entry.forms) == SLOVAK, "revived, to be confirmed"


def test_a_catalogue_with_too_few_forms_is_not_complete(tmp_path: Path) -> None:
    made = service(tmp_path, {ONE: SLOVAK, "done": "hotovo"})
    path = tmp_path / "sk" / "demo.po"
    lines = [
        line for line in path.read_text(encoding="utf-8").splitlines() if "msgstr[2]" not in line
    ]
    path.write_text("\n".join(lines), encoding="utf-8")
    made.register("demo", tmp_path)  # read again
    [report] = made.check("demo")
    assert not report.complete and report.untranslated == (ONE,)
    assert made.translate_plural(ONE, MANY, 5, domain="demo", path="/b") == "5 files copied to /b"
