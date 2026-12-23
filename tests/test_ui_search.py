"""The panel type "search": one field, and results with the passage that matches."""

from __future__ import annotations

from typing import Any

import pytest

from kdx_core.kernel.ui_manifest import build_manifest
from kdx_core.kernel.ui_reader import ReaderError, document
from kdx_core.kernel.ui_search import find_in, passage
from kdx_core.modules.web_console.front import STATIC_DIR

PAGES = [
    {"id": "beds", "title": "Beds", "text": "Water the tomatoes in the **Skleník** every day."},
    {"id": "skl", "title": "Skleník", "text": "Glass, wood and one door.", "by": "ana"},
    {"id": "pumps", "title": "Pumps", "text": "Three pumps."},
]


def found(question: str, **options: Any) -> list[str]:
    return [row["id"] for row in find_in(question, PAGES, **options)["items"]]


def test_case_and_accents_do_not_matter_and_titles_come_first() -> None:
    assert found("SKLENIK") == ["skl", "beds"]
    assert found("skleník") == ["skl", "beds"]


def test_every_word_has_to_be_there() -> None:
    assert found("tomatoes sklenik") == ["beds"]
    assert found("tomatoes door") == []


def test_no_question_has_no_results() -> None:
    assert found("  ") == []


def test_a_result_carries_its_passage_and_columns_but_not_the_text() -> None:
    first, second = find_in("sklenik", PAGES)["items"]
    assert second["note"] == "Water the tomatoes in the Skleník every day."
    assert first["by"] == "ana"
    assert "text" not in first


def test_the_passage_stands_around_the_match() -> None:
    text = "one " * 200 + "the Kľúč is under the pot " + "two " * 200
    said = passage(text, "kluc")
    assert "the Kľúč is under the pot" in said
    assert len(said) < 200
    assert said.startswith("…") and said.endswith("…")


def test_letters_that_fold_to_more_letters_keep_the_place() -> None:
    assert "Straße 5" in passage("ß" * 300 + " Straße 5", "strasse")


def test_results_are_limited() -> None:
    many = [{"id": n, "title": f"Page {n}", "text": "same"} for n in range(80)]
    assert len(find_in("same", many)["items"]) == 50
    assert len(find_in("same", many, limit=3)["items"]) == 3


def test_a_document_may_say_its_title() -> None:
    assert document("x", title="Beds")["title"] == "Beds"
    with pytest.raises(ReaderError, match="title"):
        document("x", title="two\nlines")


def test_a_search_is_declared_like_a_reader() -> None:
    panel = {
        "id": "find",
        "type": "search",
        "title": "Find",
        "source": "/api/v1/shop/find",
        "detail": {"source": "/api/v1/shop/page?id={id}"},
        "empty": "Write what you look for",
    }
    manifest = build_manifest([("shop", {"panels": [panel]})])
    assert manifest["issues"] == []
    assert manifest["modules"][0]["panels"][0]["type"] == "search"


def test_the_page_loads_the_search_before_the_reader() -> None:
    page_text = (STATIC_DIR / "shell.html").read_text("utf-8")
    assert page_text.index("shell-search.js") < page_text.index("shell-reader.js")
