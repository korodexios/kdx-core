"""The panel type "pages": pages under pages, answered and declared like a reader."""

from __future__ import annotations

from typing import Any

import pytest

from kdx_core.kernel.ui_manifest import build_manifest
from kdx_core.kernel.ui_pages import ReaderError, page, pages_payload
from kdx_core.modules.web_console.front import STATIC_DIR

PANEL = {
    "id": "handbook",
    "type": "pages",
    "title": "Handbook",
    "source": "/api/v1/shop/pages",
    "detail": {"source": "/api/v1/shop/page?id={id}"},
}


def declared(**changes: Any) -> tuple[dict[str, Any], list[str]]:
    manifest = build_manifest([("shop", {"panels": [{**PANEL, **changes}]})])
    panels = manifest["modules"][0]["panels"] if manifest["modules"] else [{}]
    return panels[0], [issue["message"] for issue in manifest["issues"]]


def test_pages_name_the_page_above() -> None:
    answer = pages_payload([page("start", "Start"), page(2, "Pumps", parent="start", note="Two.")])
    assert answer["items"] == [
        {"id": "start", "title": "Start"},
        {"id": "2", "title": "Pumps", "parent": "start", "note": "Two."},
    ]


@pytest.mark.parametrize(
    ("pages", "words"),
    [
        ([page("a", "A", parent="gone")], "there is no page 'gone'"),
        ([page("a", "A", parent="a")], "under itself"),
        ([page("a", "A", parent="b"), page("b", "B", parent="a")], "under itself"),
        ([page("a", "A"), page("a", "B")], "two items have the id"),
    ],
)
def test_a_structure_that_cannot_be_drawn_is_refused(pages: list[Any], words: str) -> None:
    with pytest.raises(ReaderError, match=words):
        pages_payload(pages)


def test_a_long_chain_of_pages_is_checked_in_time() -> None:
    chain = [page(n, f"Page {n}", parent=n + 1 if n < 1999 else "") for n in range(2000)]
    assert len(pages_payload(chain)["items"]) == 2000


def test_pages_are_declared_like_a_reader() -> None:
    panel, issues = declared()
    assert issues == []
    assert panel["type"] == "pages"
    assert (panel["path"], panel["item"]["parent"], panel["item"]["key"]) == (
        "items",
        "parent",
        "id",
    )
    panel, issues = declared(item={"parent": "above", "title": "name"})
    assert issues == []
    assert (panel["item"]["parent"], panel["item"]["title"]) == ("above", "name")


def test_what_is_wrong_in_a_declaration_is_named() -> None:
    assert "not a column name" in declared(item={"parent": "a b"})[1][0]
    assert "needs detail" in declared(detail=None)[1][0]


def test_the_page_loads_the_structure_before_the_reader() -> None:
    page_text = (STATIC_DIR / "shell.html").read_text("utf-8")
    assert page_text.index("shell-pages.js") < page_text.index("shell-reader.js")
