"""The optional parts of a [ui] table: Home cards, icon, help, terminal line, heading, typos."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from kdx_core.kernel.i18n_extract import scan_tree
from kdx_core.kernel.ui_manifest import build_manifest

PANELS = [
    {
        "id": "loans",
        "type": "table",
        "source": "/api/v1/library/loans",
        "path": "rows",
        "terminal": "kdx library loans --json",
        "heading": "Reports",
    }
]


def one(**extra: Any) -> dict[str, Any]:
    declaration = {"title": "Library", "panels": PANELS, **extra}
    return build_manifest([("library", declaration)], known_commands=set())


def messages(manifest: dict[str, Any]) -> list[str]:
    return [issue["message"] for issue in manifest["issues"]]


def test_cards_help_icon_terminal_and_heading_reach_the_entry() -> None:
    manifest = one(
        icon="folder",
        help="Your books: search, borrow, return.",
        cards=[
            {
                "id": "overdue",
                "label": "Books overdue",
                "source": "/api/v1/library/stats",
                "path": "overdue",
                "kind": "number",
                "states": {"0": "ok"},
                "opens": "loans",
            }
        ],
    )
    assert manifest["issues"] == []
    (entry,) = manifest["modules"]
    assert (entry["icon"], entry["help"]) == ("folder", "Your books: search, borrow, return.")
    (card,) = entry["cards"]
    assert card["id"] == "overdue" and card["kind"] == "number" and card["opens"] == "loans"
    assert card["states"] == {"0": "ok"}
    panel = entry["panels"][0]
    assert (panel["terminal"], panel["heading"]) == ("kdx library loans --json", "Reports")


def test_a_typo_in_a_key_is_reported_with_the_nearest_known_one() -> None:
    found = messages(one(titel="x", icn="folder"))
    assert any("'titel'" in text and "did you mean 'title'?" in text for text in found)
    assert any("'icn'" in text and "did you mean 'icon'?" in text for text in found)


def test_an_unknown_icon_falls_back_and_lists_the_drawn_ones() -> None:
    manifest = one(icon="rocket")
    (entry,) = manifest["modules"]
    assert entry["icon"] == "module"
    assert any("'rocket'" in text and "folder" in text for text in messages(manifest))


def test_broken_cards_are_reported_and_dropped() -> None:
    cards = [
        {"id": "Bad Id", "source": "/api/v1/x", "path": "a"},
        {"id": "nosource", "path": "a"},
        {"id": "odd", "source": "/api/v1/x", "path": "a", "kind": "pie", "opens": "nowhere"},
        "not a table",
    ]
    manifest = one(cards=cards)
    (entry,) = manifest["modules"]
    assert [card["id"] for card in entry["cards"]] == ["odd"]
    assert "kind" not in entry["cards"][0] and "opens" not in entry["cards"][0]
    found = " | ".join(messages(manifest))
    for part in ("must be unique", "source route", "'pie'", "'nowhere'", "must be a table"):
        assert part in found


def test_too_many_cards_and_long_lines_are_named() -> None:
    cards = [{"id": f"c{n}", "source": "/api/v1/x", "path": "a"} for n in range(10)]
    manifest = one(cards=cards, help="x" * 200, position="middle")
    (entry,) = manifest["modules"]
    assert len(entry["cards"]) == 8 and "help" not in entry
    found = " | ".join(messages(manifest))
    assert "more than 8 cards" in found and "one line" in found and "'middle'" in found
    assert one(cards="nope")["issues"][0]["message"] == "ui.cards must be an array of tables"


def test_extract_finds_the_texts_of_a_ui_table_that_names_the_domain(tmp_path: Path) -> None:
    module = tmp_path / "library"
    module.mkdir()
    (module / "kdx_module.toml").write_text(
        '[ui]\ntitle = "Library"\ni18n = "shelf"\n'
        '[[ui.cards]]\nid = "c"\nlabel = "Books overdue"\nsource = "/api/v1/x"\npath = "a"\n'
        '[[ui.panels]]\nid = "p"\ntype = "table"\nsource = "/api/v1/x"\nheading = "Reports"\n'
        'columns = ["id", { key = "who", label = "Borrower" }]\n',
        encoding="utf-8",
    )
    found = scan_tree(tmp_path, (), domain="shelf")
    assert {"Library", "Books overdue", "Reports", "id", "Borrower"} <= set(found)
    assert found["Library"] == "library/kdx_module.toml"
    assert "Library" not in scan_tree(tmp_path, (), domain="other")


def _table(*columns: Any) -> dict[str, Any]:
    return {
        "id": "loans",
        "type": "table",
        "source": "/api/v1/library/loans",
        "path": "rows",
        "columns": list(columns),
    }


def _other_panel() -> dict[str, Any]:
    return {"id": "review", "type": "text", "text": "x"}


def test_open_column_validates_target() -> None:
    good = [
        {"key": "case", "kind": "open", "opens": "review"},
        {"key": "case2", "kind": "open", "opens": "loans"},
        {
            "key": "case3",
            "kind": "open",
            "opens": "other:review",
        },  # another module: the shell checks
        {"key": "case4", "kind": "open", "opens": "library:review"},  # this module, spelled out
    ]
    manifest = one(panels=[_table(*good), _other_panel()])
    assert not messages(manifest)
    columns = manifest["modules"][0]["panels"][0]["columns"]
    assert [c["opens"] for c in columns] == ["review", "loans", "other:review", "library:review"]
    assert all(c["kind"] == "open" for c in columns)
    bad = [
        {"key": "a", "kind": "open"},  # no target
        {"key": "b", "kind": "open", "opens": "Review"},  # not the format
        {"key": "c", "kind": "open", "opens": "a:b:c"},
        {"key": "d", "kind": "open", "opens": "missing"},  # own module, no such panel
        {"key": "e", "kind": "open", "opens": "library:missing"},
        {"key": "f", "kind": "text", "opens": "review"},  # opens means nothing off an open column
    ]
    manifest = one(panels=[_table(*bad), _other_panel()])
    found = " | ".join(messages(manifest))
    for key in "abcde":
        assert f"column {key!r}" in found
    assert "'missing'" in found and "'a:b:c'" in found and "'opens'" in found
    columns = manifest["modules"][0]["panels"][0]["columns"]
    assert [c["key"] for c in columns] == list("abcdef")
    assert all(c.get("kind") != "open" and "opens" not in c for c in columns)  # broken: plain text


def test_prose_is_a_cell_kind() -> None:
    from kdx_core.kernel.ui_cells import CELL_KINDS
    from kdx_core.modules.web_console.module import STATIC_DIR

    assert "prose" in CELL_KINDS and "open" in CELL_KINDS
    manifest = one(panels=[_table({"key": "text", "label": "Proposed text", "kind": "prose"})])
    assert not messages(manifest)
    assert manifest["modules"][0]["panels"][0]["columns"][0] == {
        "key": "text",
        "label": "Proposed text",
        "kind": "prose",
    }
    shell = (STATIC_DIR / "shell.js").read_text(encoding="utf-8")
    assert 'case "prose":' in shell and 'case "open":' in shell
    assert "K.labelOf" in (STATIC_DIR / "shell-detail.js").read_text(encoding="utf-8")
