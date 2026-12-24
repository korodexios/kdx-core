"""The words of a reader's action: translated by the manifest, collected by 'locale extract'."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

import pytest

from kdx_core.kernel import i18n_extract
from kdx_core.kernel.ui_manifest import build_manifest
from kdx_core.kernel.ui_reader import MAX_LINKS, ReaderError, document

UI = """[ui]
title = "Desk"
i18n = "desk"

[[ui.panels]]
id = "waiting"
type = "reader"
title = "Waiting"
source = "/api/v1/desk"
detail = { source = "/api/v1/desk/item?id={id}" }

[[ui.panels.actions]]
id = "approve"
label = "Approve"
command = "review approve"
args = { ID = "{id}" }
ask = "Approve this?"
done = { SUCCESS = "Approved.", WAITS = "It waits for a second person." }

[[ui.panels.actions]]
id = "drop"
label = "Drop"
command = "review drop"
args = { ID = "{id}" }
done = "Dropped."
"""


def panel_with(done: Any) -> tuple[dict[str, Any], list[str]]:
    action = {"id": "ok", "command": "desk decide", "args": {"id": "{id}"}, "done": done}
    panel = {
        "id": "waiting",
        "type": "reader",
        "source": "/api/v1/desk",
        "detail": {"source": "/api/v1/desk/item?id={id}"},
        "actions": [action],
    }
    manifest = build_manifest(
        [("desk", {"title": "Desk", "panels": [panel]})], known_commands={"desk decide"}
    )
    shown = manifest["modules"][0]["panels"][0]["actions"][0]
    return shown, [issue["message"] for issue in manifest["issues"]]


def test_done_may_be_a_table_by_the_name_of_the_result() -> None:
    words = {"SUCCESS": "Approved.", "WAITS": "It waits for a second person."}
    assert panel_with(words) == ({**panel_with("x")[0], "done": words}, [])


def test_a_done_table_holds_sentences_only() -> None:
    action, issues = panel_with({"SUCCESS": "Approved.", "WAITS": 3})
    assert action["done"] == {"SUCCESS": "Approved."}
    assert issues == ["action 'ok': done.WAITS must be a sentence"]


def collected(folder: Path) -> list[str]:
    path = folder / "kdx_module.toml"
    path.write_text(UI, encoding="utf-8")
    return i18n_extract.scan_ui_table(path, "desk")


def test_extract_collects_every_word_of_an_action(tmp_path: Path) -> None:
    found = collected(tmp_path)
    for text in ("Approve this?", "Approved.", "It waits for a second person.", "Dropped."):
        assert text in found


def test_extract_reads_exactly_what_the_manifest_translates(tmp_path: Path) -> None:
    """The next key somebody passes to ``say`` and forgets here fails this test."""
    asked: list[str] = []

    def translate(message: str, _domain: str) -> str:
        asked.append(message)
        return message

    declared = tomllib.loads(UI)["ui"]
    build_manifest(
        [("desk", declared)],
        translate=translate,
        known_commands={"review approve", "review drop"},
    )
    assert set(asked) == set(collected(tmp_path))


def test_a_text_says_which_of_its_addresses_are_screens_here() -> None:
    links = {"seal.md": "desk/library/a b/1", "Seal": "desk/library"}
    assert document("[seal](seal.md)", links=links)["links"] == links
    assert "links" not in document("[seal](seal.md)")


@pytest.mark.parametrize(
    "target",
    ["https://example.org/x", "//example.org/x", "desk", "/desk/library", "Desk/library", "desk/"],
)
def test_a_link_leads_to_a_screen_of_this_console_only(target: str) -> None:
    with pytest.raises(ReaderError, match="area/panel"):
        document("text", links={"seal.md": target})


def test_the_number_of_links_is_limited() -> None:
    with pytest.raises(ReaderError, match="links"):
        document("text", links={str(at): "desk/library" for at in range(MAX_LINKS + 1)})
