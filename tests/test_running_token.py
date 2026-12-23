"""'running' is blue by the owner's decision: a theme token of its own, not the accent.

The accent marks the UI itself (selection, primary buttons); a running state drawn in it would
not stand out as a state, and a person who changes their accent would recolour it too.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from kdx_core.kernel.ui_state_look import contrast_problems
from kdx_core.kernel.ui_theme import (
    BUILTIN,
    PAIRS,
    TOKENS,
    complete,
    css_variables,
    parse_theme,
)

CORE = Path(__file__).resolve().parents[1] / "src" / "kdx_core"


def _blue(colour: str) -> bool:
    red, green, blue = (int(colour[i : i + 2], 16) for i in (1, 3, 5))
    return blue > red and blue > green and blue - red >= 0x40


@pytest.mark.parametrize("name", sorted(BUILTIN))
def test_every_built_in_theme_has_a_blue_running_that_stands_out(name: str) -> None:
    tokens = BUILTIN[name]
    assert "running" in TOKENS and _blue(tokens["running"]), tokens.get("running")
    assert tokens["running"] != tokens["accent"]
    assert contrast_problems(tokens["running"], {name: tokens["panel"]}) == []
    assert ("running", "panel", "running state on a panel") in PAIRS


def test_a_theme_file_sets_running_like_any_other_token() -> None:
    tokens = parse_theme(":root { --kdx-running: #2266cc; }", ".css", "mine.css")
    assert tokens == {"running": "#2266cc"}
    assert parse_theme('{"running": "#2266cc"}', ".json", "mine.json") == tokens
    variables = css_variables(complete(tokens))
    assert variables["--kdx-running"] == variables["--running"] == "#2266cc"
    assert complete({})["running"] == BUILTIN["graphite"]["running"]


def test_the_shell_and_the_templates_draw_running_from_its_token() -> None:
    shell = (CORE / "modules/web_console/static/shell.css").read_text(encoding="utf-8")
    common = (CORE / "resources/app/common/src/styles.css").read_text(encoding="utf-8")
    assert "--state-running: var(--kdx-running);" in shell
    assert ".tile.state-running { border-left-color: var(--state-running); }" in common
    assert "--state-running: var(--kdx-running);" in common
    for css in (shell, common):
        assert "state-running { border-left-color: var(--kdx-accent)" not in css
        fallbacks = re.findall(r"--kdx-running:\s*(#[0-9a-f]{6})", css)
        assert sorted(fallbacks) == sorted(
            [BUILTIN["graphite"]["running"], BUILTIN["light"]["running"]]
        ), fallbacks
