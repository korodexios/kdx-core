"""Row colour and order are the person's choice: remembered per panel, checked on the way in."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from kdx_core.cli.entry import main
from kdx_core.constants import ExitCode
from kdx_core.kernel.ui_prefs import PrefsError, PrefsStore, validate_prefs
from kdx_core.modules.web_console.module import STATIC_DIR

from .test_ipc import base_args


def test_the_default_is_no_view_at_all() -> None:
    assert validate_prefs({})["layout"] == {}
    # a panel set back to the default (no colour, original order) is not stored
    plain = {"tickets/queue": {"highlight": False, "sort": "original"}}
    clean = validate_prefs({"layout": {"views": plain}})
    assert clean["layout"] == {}


def test_a_view_is_kept_per_panel(tmp_path: Path) -> None:
    store = PrefsStore(tmp_path / "ui")
    store.patch("ann", {"layout": {"views": {"tickets/queue": {"highlight": True}}}})
    prefs = store.patch("ann", {"layout": {"views": {"loans/out": {"sort": "oldest_first"}}}})
    assert prefs["layout"]["views"] == {
        "tickets/queue": {"highlight": True, "sort": "original"},
        "loans/out": {"highlight": False, "sort": "oldest_first"},
    }
    gone = store.patch("ann", {"layout": {"views": {"tickets/queue": None}}})
    assert list(gone["layout"]["views"]) == ["loans/out"]
    assert store.load("bob")["layout"] == {}  # per person


@pytest.mark.parametrize(
    "views",
    [
        {"tickets/queue": {"highlight": "yes"}},
        {"tickets/queue": {"highlight": 1}},
        {"tickets/queue": {"sort": "newest_first"}},
        {"tickets/queue": {"sort": None, "colour": "red"}},
        {"tickets/queue": "on"},
        {"queue": {"highlight": True}},  # a panel is AREA/PANEL
        {"Tickets/Queue": {"highlight": True}},
        {f"a/p{n}": {"highlight": True} for n in range(101)},
        ["tickets/queue"],
        "on",
    ],
)
def test_a_view_refuses_anything_else(views: object) -> None:
    with pytest.raises(PrefsError):
        validate_prefs({"layout": {"views": views}})


def test_the_terminal_twin_sets_and_clears_a_panel_view(project_root, capsys) -> None:
    base = [*base_args(project_root), "ui", "layout"]
    panel = ["--panel", "tickets/queue", "--user", "t"]
    assert main([*base, "set", *panel, "--highlight", "on", "--sort", "waiting_first"]) == 0
    assert main([*base, "set", *panel, "--sort", "oldest_first"]) == 0  # colour stays on
    capsys.readouterr()
    assert main([*base, "show", "--user", "t", "--json"]) == 0
    layout = json.loads(capsys.readouterr().out)
    assert layout["views"] == {"tickets/queue": {"highlight": True, "sort": "oldest_first"}}
    assert main([*base, "set", *panel, "--highlight", "off", "--sort", "original"]) == 0
    capsys.readouterr()
    assert main([*base, "show", "--user", "t", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {}


def test_the_terminal_twin_refuses_what_it_cannot_apply(project_root) -> None:
    base = [*base_args(project_root), "ui", "layout", "set", "--user", "t"]
    usage = int(ExitCode.USAGE_ERROR)
    assert main([*base, "--highlight", "on"]) == usage  # which panel?
    assert main([*base, "--panel", "tickets/queue"]) == usage  # nothing to change
    assert main([*base, "--panel", "queue", "--highlight", "on"]) == usage
    assert main([*base, "--panel", "tickets/queue", "--sort", "newest"]) == usage


def test_the_shell_ships_the_row_functions_and_draws_nothing_unasked() -> None:
    page = (STATIC_DIR / "shell.html").read_text(encoding="utf-8")
    assert page.index('src="shell-rows.js"') < page.index('src="shell.js"')
    script = (STATIC_DIR / "shell-rows.js").read_text(encoding="utf-8")
    assert "innerHTML" not in script and "eval(" not in script
    for name in ("sortRows", "rowState", "viewOf", "viewMenu"):
        assert name in script
    css = (STATIC_DIR / "shell.css").read_text(encoding="utf-8")
    # the tint exists only under a class the person's choice adds
    assert "tbody.tinted tr.state-error" in css
    assert not re.search(r"^(?!tbody\.tinted)\S*tr\.state-", css, flags=re.MULTILINE)
