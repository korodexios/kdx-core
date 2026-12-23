"""The ``overview`` screen: its answer, its declaration, and the page Home shows first."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from kdx_core.cli.entry import main
from kdx_core.config.ui_fields import console_home_problem
from kdx_core.kernel.ui_manifest import build_manifest
from kdx_core.kernel.ui_overview import (
    MAX_BARS,
    MAX_EVENTS,
    OverviewError,
    bar,
    event,
    overview,
    part,
)
from kdx_core.modules.web_console.front import STATIC_DIR
from kdx_core.modules.web_console.technical_fields import annotate
from kdx_core.security.console_doctor import console_checks

from .test_console_role import fetch, port_of
from .test_console_token import TOKEN, build
from .test_ui_frame import MANIFEST, Config

KEY = "core.ui.console_home"
PANEL = {"id": "now", "type": "overview", "title": "Now", "source": "/api/v1/desk/overview"}


def manifest_of(panel: dict[str, object]) -> dict[str, object]:
    return build_manifest([("desk", {"title": "Desk", "panels": [panel]})])


def test_an_answer_is_a_sentence_bars_and_events() -> None:
    answer = overview(
        "Card A is nearly full",
        state="warning",
        bars=[bar("Card A", 24, [part("Model", 18, state="running"), part("Scans", 4)])],
        events=[event("Scans waited", at=5.0, state="waiting"), event("Started")],
        at=10.0,
    )
    assert answer == {
        "sentence": "Card A is nearly full",
        "state": "warning",
        "at": 10.0,
        "bars": [
            {
                "label": "Card A",
                "total": 24,
                "kind": "number",
                "parts": [
                    {"label": "Model", "value": 18, "state": "running"},
                    {"label": "Scans", "value": 4},
                ],
            }
        ],
        "events": [{"text": "Scans waited", "at": 5.0, "state": "waiting"}, {"text": "Started"}],
    }
    assert json.loads(json.dumps(answer)) == answer


def test_an_answer_says_when_its_numbers_were_read_and_is_fine_unless_told() -> None:
    answer = overview("All is well")
    assert answer["at"] > 1_700_000_000
    assert (answer["state"], answer["bars"], answer["events"]) == ("ok", [], [])


def test_only_the_latest_events_are_sent() -> None:
    assert len(overview("x", events=[event("e")] * 99)["events"]) == MAX_EVENTS


@pytest.mark.parametrize(
    ("make", "says"),
    [
        (lambda: overview(""), "the sentence must be one line"),
        (lambda: overview("two\nlines"), "the sentence must be one line"),
        (lambda: overview("x", state="green"), "state 'green' is not one of"),
        (lambda: overview("x", bars=[bar("b", 1)] * (MAX_BARS + 1)), "the limit is"),
        (lambda: bar("Card", -1), "bar 'Card' must be zero or more"),
        (lambda: bar("Card", math.nan), "bar 'Card' must be zero or more"),
        (lambda: bar("Card", True), "bar 'Card' must be a number"),
        (lambda: bar("Card", 1, kind="litres"), "kind 'litres' is not one of"),
        (lambda: part("Model", math.inf), "part 'Model' must be zero or more"),
        (lambda: part("Model", 1, state="red"), "state 'red' is not one of"),
        (lambda: event("x", at=-1), "the time of event 'x'"),
    ],
)
def test_a_wrong_part_is_refused_in_words(make: object, says: str) -> None:
    with pytest.raises(OverviewError, match=says):
        make()  # type: ignore[operator]


def test_a_module_declares_an_overview_with_a_source_alone() -> None:
    manifest = manifest_of(PANEL)
    assert manifest["issues"] == []
    panel = manifest["modules"][0]["panels"][0]  # type: ignore[index]
    assert (panel["type"], panel["source"]) == ("overview", "/api/v1/desk/overview")
    said = manifest_of({**PANEL, "source": ""})["issues"]
    assert "source must be a control-plane route" in said[0]["message"]  # type: ignore[index]


def home_in(value: object, panel: dict[str, object] = PANEL) -> tuple[object, list[str]]:
    manifest = annotate(manifest_of(panel), Config({KEY: value}))  # type: ignore[arg-type]
    issues = [issue["message"] for issue in manifest["issues"]]  # type: ignore[index]
    return manifest["console_home"], issues


def test_a_project_names_the_panel_home_opens_with() -> None:
    assert home_in("desk/now") == ("desk/now", [])
    assert home_in("") == ("", [])


@pytest.mark.parametrize("value", ["desk/gone", "gone/now", "desk", "/ui/", 7])
def test_a_home_nobody_has_is_left_out_and_said(value: object) -> None:
    home, issues = home_in(value)
    assert home == ""
    assert len(issues) == 1
    assert KEY in issues[0]


def test_a_panel_of_the_bottom_dock_is_no_home() -> None:
    home, issues = home_in("desk/now", {**PANEL, "dock": "bottom"})
    assert home == ""
    assert issues


def test_the_doctor_and_the_settings_command_know_its_shape(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert console_home_problem("desk/now") == ""
    assert "area/panel" in console_home_problem("desk.now.x")
    said = [check.message for check in console_checks(Config({KEY: "desk"}), None)]
    assert any(KEY in line for line in said)
    base = ["--home", str(project_root), "--no-log-file", "config", "set", KEY]
    assert main([*base, "desk"]) != 0
    assert "area/panel" in "".join(capsys.readouterr())
    assert main([*base, "desk/now"]) == 0


def test_a_changed_home_needs_no_restart(project_root: Path) -> None:
    built = build(project_root)
    try:
        (project_root / "kdx.local.yml").write_text("core: {ui: {console_home: gone/now}}\n")
        assert fetch(port_of(built), "POST", "/api/v1/reload", TOKEN)[0] == 200
        _, body, _ = fetch(port_of(built), "GET", MANIFEST, TOKEN)
        assert any(KEY in issue["message"] for issue in body["issues"])
    finally:
        built.shutdown()


def test_the_page_loads_the_overview_before_the_shell() -> None:
    page = (STATIC_DIR / "shell.html").read_text("utf-8")
    assert page.index("shell-overview.js") < page.index('src="shell.js"')
