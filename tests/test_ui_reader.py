"""The ``reader`` screen: a list beside the whole text, its answers, and the parts it is made of."""

from __future__ import annotations

import http.client
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from kdx_core.kernel.ui_manifest import build_manifest
from kdx_core.kernel.ui_reader import (
    MAX_ITEMS,
    MAX_TEXT,
    ReaderError,
    document,
    item,
    items_payload,
)
from kdx_core.modules.web_console.front import STATIC_DIR

from .test_console_role import port_of
from .test_console_token import build

APP = Path(__file__).resolve().parents[1] / "src/kdx_core/resources/app"
DETAIL = {"source": "/api/v1/desk/note?id={id}"}
APPROVE = {"id": "approve", "command": "desk decide", "args": {"id": "{id}", "answer": "yes"}}
PANEL = {"id": "review", "type": "reader", "source": "/api/v1/desk/notes", "detail": DETAIL}


def panel_of(**changes: Any) -> tuple[dict[str, Any] | None, list[str]]:
    declared = {"title": "Desk", "panels": [{**PANEL, **changes}]}
    manifest = build_manifest([("desk", declared)], known_commands={"desk decide"})
    panels = [panel for entry in manifest["modules"] for panel in entry["panels"]]
    return (panels[0] if panels else None), [issue["message"] for issue in manifest["issues"]]


def test_a_reader_needs_a_list_and_a_text() -> None:
    panel, issues = panel_of()
    assert issues == []
    assert panel is not None
    assert panel["path"] == "items"
    assert panel["item"] == {
        "key": "id",
        "title": "title",
        "note": "note",
        "by": "by",
        "at": "at",
        "state": "state",
    }
    assert panel["detail"] == {"source": DETAIL["source"], "path": "", "kind": "markdown"}
    assert panel["empty"] == ""


def test_a_project_names_its_own_columns_words_and_sentence() -> None:
    panel, issues = panel_of(
        path="cases",
        item={"title": "subject", "by": "agent", "state": "phase", "states": {"open": "waiting"}},
        detail={"source": DETAIL["source"], "path": "text", "kind": "text"},
        empty="Nothing waits for you",
    )
    assert (issues, panel is not None) == ([], True)
    assert panel is not None
    assert panel["path"] == "cases"
    assert panel["item"]["title"] == "subject"
    assert panel["item"]["by"] == "agent"
    assert panel["item"]["states"] == {"open": "waiting"}
    assert panel["detail"] == {"source": DETAIL["source"], "path": "text", "kind": "text"}
    assert panel["empty"] == "Nothing waits for you"


def test_a_list_that_is_the_whole_answer_is_asked_for_with_an_empty_path() -> None:
    panel, issues = panel_of(path="")
    assert issues == []
    assert panel is not None
    assert panel["path"] == ""


def test_an_answer_may_say_what_it_asks_and_what_it_did() -> None:
    said = {"ask": "Write it to the wiki?", "done": "The note is in the wiki."}
    panel, issues = panel_of(actions=[{**APPROVE, **said}, {**APPROVE, "id": "refuse"}])
    assert issues == []
    assert panel is not None
    first, second = panel["actions"]
    assert (first["ask"], first["done"]) == (said["ask"], said["done"])
    assert first["args"] == {"id": "{id}", "answer": "yes"}
    assert "ask" not in second


@pytest.mark.parametrize(
    ("changes", "says"),
    [
        ({"source": "http://example.org/"}, "source must be a control-plane route"),
        ({"detail": None}, "a reader needs detail"),
        ({"detail": {"source": "/elsewhere"}}, "detail needs a source"),
        ({"detail": {**DETAIL, "kind": "html"}}, "detail kind 'html' is not one of"),
        ({"item": "title"}, "item must be a table"),
        ({"item": {"title": "a b"}}, "item.title 'a b' is not a column name"),
        ({"item": {"titel": "x"}}, "did you mean 'title'?"),
        ({"item": {"states": {"open": "blue"}}}, "blue"),
        ({"actions": [{**APPROVE, "secret": "password"}]}, "secret is not read on a reader"),
        ({"actions": [{**APPROVE, "command": "desk gone"}]}, "'desk gone' is not a runnable"),
        ({"empty": ["x"]}, "empty must be one sentence"),
    ],
)
def test_a_wrong_declaration_is_said_in_words(changes: dict[str, Any], says: str) -> None:
    _, issues = panel_of(**changes)
    assert any(says in line for line in issues), issues


def test_a_table_does_not_read_the_keys_of_a_reader() -> None:
    table = {"id": "t", "type": "table", "source": "/api/v1/desk/notes", "empty": "x", "item": {}}
    manifest = build_manifest([("desk", {"title": "Desk", "panels": [table]})])
    said = " ".join(issue["message"] for issue in manifest["issues"])
    assert "empty" in said
    assert "item" in said


def test_a_table_detail_may_be_markdown() -> None:
    detail = {**DETAIL, "kinds": {"body": "markdown"}}
    table = {"id": "t", "type": "table", "source": "/api/v1/desk/notes", "detail": detail}
    manifest = build_manifest([("desk", {"title": "Desk", "panels": [table]})])
    assert manifest["issues"] == []
    assert manifest["modules"][0]["panels"][0]["detail"]["kinds"] == {"body": "markdown"}


def test_the_answer_of_the_list() -> None:
    rows = [
        item("n1", "Watering", note="Zone 2", by="mira", at=5.0, state="waiting", answer="no"),
        item(2, "Fuse"),
    ]
    answer = items_payload(rows)
    assert answer == {
        "items": [
            {
                "id": "n1",
                "title": "Watering",
                "note": "Zone 2",
                "by": "mira",
                "at": 5.0,
                "state": "waiting",
                "answer": "no",
            },
            {"id": "2", "title": "Fuse"},
        ]
    }
    assert json.loads(json.dumps(answer)) == answer


def test_the_answer_of_one_text() -> None:
    assert document("# Hello") == {"text": "# Hello", "kind": "markdown"}
    said = document("Hello", kind="text", warning="A newer one replaced it.")
    assert said == {"text": "Hello", "kind": "text", "warning": "A newer one replaced it."}


@pytest.mark.parametrize(
    ("make", "says"),
    [
        (lambda: item("", "x"), "an item needs an id"),
        (lambda: item("a" * 201, "x"), "an item needs an id"),
        (lambda: item("a", " "), "item 'a': the title must be"),
        (lambda: item("a", "x", state="green"), "item 'a': state 'green' is not one of"),
        (lambda: items_payload([item("a", "x"), item("a", "y")]), "two items have the id 'a'"),
        (lambda: items_payload([{"title": "x"}]), "an item needs an id"),
        (lambda: items_payload([item(n, "x") for n in range(MAX_ITEMS + 1)]), "at most"),
        (lambda: document("x" * (MAX_TEXT + 1)), "the limit is"),
        (lambda: document("x", kind="html"), "kind 'html' is not one of"),
        (lambda: document("x", warning="a\nb"), "the warning must be one line"),
    ],
)
def test_a_wrong_answer_is_refused_in_words(make: Callable[[], object], says: str) -> None:
    with pytest.raises(ReaderError, match=says):
        make()


def test_the_page_loads_the_reader_before_the_shell() -> None:
    page = (STATIC_DIR / "shell.html").read_text("utf-8")
    for script in ("markdown.js", "shell-reader.js"):
        assert page.index(script) < page.index('src="shell.js"')


@pytest.mark.parametrize("name", ["markdown.js", "reader.css"])
def test_the_templates_draw_with_the_same_file(name: str) -> None:
    assert (APP / "common/src/kdx" / name).read_bytes() == (STATIC_DIR / name).read_bytes()


def test_the_code_that_draws_a_text_never_parses_html() -> None:
    for script in ("markdown.js", "shell-reader.js", "client.js"):
        text = (STATIC_DIR / script).read_text("utf-8")
        for word in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
            assert word not in text, f"{script}: {word}"


@pytest.mark.parametrize("name", ["client.js", "markdown.js"])
def test_a_page_of_the_project_gets_the_parts_without_a_token(
    project_root: Path, name: str
) -> None:
    built = build(project_root)
    try:
        link = http.client.HTTPConnection("127.0.0.1", port_of(built), timeout=5)
        link.request("GET", f"/api/v1/ui/{name}")
        answer = link.getresponse()
        body = answer.read()
        link.close()
    finally:
        built.shutdown()
    assert answer.status == 200
    assert answer.getheader("Content-Type", "").startswith("text/javascript")
    assert body == (STATIC_DIR / name).read_bytes()
