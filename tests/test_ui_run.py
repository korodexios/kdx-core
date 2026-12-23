"""The ``run`` screen: the answer of its route and its declaration."""

from __future__ import annotations

import pytest

from kdx_core.kernel.ui_manifest import build_manifest
from kdx_core.kernel.ui_run import MAX_LOG, MAX_STEPS, progress, run, step
from kdx_core.modules.web_console.front import STATIC_DIR

COMMANDS = {"scans cancel", "scans retry"}
PANEL = {
    "id": "work",
    "type": "run",
    "source": "/api/v1/scans/run",
    "cancel": {"command": "scans cancel", "args": {"job": "{id}"}},
    "retry": {"command": "scans retry", "args": {"job": "{id}", "step": "{step}", "fast": True}},
}


def declared(**changes: object) -> tuple[dict[str, object], list[str]]:
    panels = [{**PANEL, **changes}]
    manifest = build_manifest([("scans", {"panels": panels})], known_commands=COMMANDS)
    return manifest["modules"][0]["panels"][0], [i["message"] for i in manifest["issues"]]


def test_an_answer_says_how_far_the_work_is() -> None:
    answer = run(
        "Page 7 of 12 is being translated",
        [
            step("load", "Load 12 pages", state="done"),
            step("translate", "Translate", state="running", note="page 7 of 12"),
            step("build", "Build the document"),
        ],
        job="job-12",
        bar=progress(6, 12, left=300, keeps="Six finished pages stay.", log="a\nb"),
    )
    assert answer["state"] == "running"
    assert answer["steps"][2] == {"id": "build", "label": "Build the document"}
    assert (answer["id"], answer["done"], answer["total"], answer["left"]) == ("job-12", 6, 12, 300)
    assert (answer["keeps"], answer["log"]) == ("Six finished pages stay.", "a\nb")


def test_what_is_not_known_is_not_said() -> None:
    assert run("Nothing is running", state="ok") == {
        "sentence": "Nothing is running",
        "state": "ok",
        "steps": [],
    }


def test_more_than_all_is_all_and_a_long_log_keeps_its_end() -> None:
    assert progress(13, 12)["done"] == 12
    log = progress(0, 0, log="a" * MAX_LOG + "end")["log"]
    assert len(log) == MAX_LOG
    assert log.endswith("end")


def test_a_failed_step_keeps_its_reason() -> None:
    failed = step("ocr", "Read the text", state="error", reason="No memory.\nFree: 2 GB.")
    assert failed["reason"] == "No memory.\nFree: 2 GB."


@pytest.mark.parametrize(
    ("make", "says"),
    [
        (lambda: run(""), "the sentence must be one line"),
        (lambda: run("x", state="busy"), "state 'busy' is not one of"),
        (lambda: progress(-1, 2), "done must be zero or more"),
        (lambda: run("x", [step("a", "A")] * 2), "two steps have one id"),
        (lambda: run("x", [step(f"s{n}", "A") for n in range(MAX_STEPS + 1)]), "the limit"),
        (lambda: step("a b", "A"), "step id 'a b'"),
        (lambda: step("a", "A", state="red"), "state 'red' is not one of"),
        (lambda: step("a", "A", state="done", reason="x"), "a reason belongs to"),
    ],
)
def test_a_wrong_part_is_refused_in_words(make: object, says: str) -> None:
    with pytest.raises(ValueError, match=says):
        make()  # type: ignore[operator]


def test_a_panel_names_the_commands_of_its_buttons() -> None:
    panel, issues = declared()
    assert issues == []
    assert panel["cancel"] == {"command": "scans cancel", "args": {"job": "{id}"}}
    assert panel["retry"]["args"]["fast"] is True  # type: ignore[index]
    assert panel["refresh"] == 3  # work moves: the screen looks again by itself
    assert declared(refresh=10)[0]["refresh"] == 10


@pytest.mark.parametrize(
    ("changes", "says"),
    [
        ({"cancel": "scans cancel"}, "cancel must be a table"),
        ({"cancel": {"command": "scans stop"}}, "'scans stop' is not a runnable command"),
        ({"cancel": {"command": "scans cancel", "args": {"s": "{step}"}}}, "{step} is not known"),
        ({"retry": {"command": "scans retry", "args": {"s": "{name}"}}}, "use {id} and {step}"),
        ({"source": "http://x"}, "source must be a control-plane route"),
    ],
)
def test_a_wrong_declaration_is_said(changes: dict[str, object], says: str) -> None:
    manifest = build_manifest(
        [("scans", {"panels": [{**PANEL, **changes}]})], known_commands=COMMANDS
    )
    assert any(says in issue["message"] for issue in manifest["issues"])
    for panel in manifest["modules"][0]["panels"] if manifest["modules"] else ():
        assert next(iter(changes)) not in panel  # the button is left out, the screen stays


def test_the_page_loads_the_screen_before_the_shell() -> None:
    page = (STATIC_DIR / "shell.html").read_text("utf-8")
    assert page.index("shell-run.js") < page.index('src="shell.js"')
