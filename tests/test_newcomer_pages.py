"""Pages a newcomer meets first: the tutorial module, the static page and the templates."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from korodexios_core.cli.init_project import init_project, project_from_inputs

REPO = Path(__file__).resolve().parents[1]
APP = REPO / "src/korodexios_core/resources/app"
STATIC = REPO / "src/korodexios_core/modules/web_console/static"


def part_three() -> str:
    text = (REPO / "docs/TUTORIAL.md").read_text(encoding="utf-8")
    return text.split("## 3.", 1)[1].split("\n## 4.", 1)[0]


def test_tutorial_part_three_is_one_module_from_start_to_end() -> None:
    text = (REPO / "docs/TUTORIAL.md").read_text(encoding="utf-8")
    section = part_three()
    assert "kdx modules create tickets" in section
    for name in ("sampler", "greeter", "metrics", "Metrics"):
        assert name not in text, f"the tutorial still mixes in {name!r}"
    # the code and the commands of the part name the module that was made
    for needle in ("class TicketsModule", "ipc_routes", "[[ui.panels]]", "kdx tickets ping"):
        assert needle in section, needle
    assert section.count("kdx modules create") == 1
    # part 4 proves the same module
    proof = text.split("\n## 4.", 1)[1].split("\n## 5.", 1)[0]
    assert "tickets" in proof


def test_static_page_asks_for_the_sign_in_instead_of_showing_http_401(tmp_path: Path) -> None:
    project = project_from_inputs("web_thing", ecosystem="fullstack")
    result = init_project(tmp_path / "web_thing", project)  # type: ignore[arg-type]
    script = (result.root / "web/src/main.js").read_text(encoding="utf-8")
    assert "response.status === 401" in script
    assert "Sign in to the console first" in script
    assert 'href = "/ui/"' in script
    # the status number is no message for a person; it stays for other failures only
    after_load = script.split("load().catch", 1)[1]
    assert "Sign in to the console first" in after_load


@pytest.mark.parametrize("path", ["vue/src/SignIn.vue", "react/src/App.tsx"])
def test_tier_sign_in_says_welcome_while_making_the_first_account(path: str) -> None:
    source = (APP / path).read_text(encoding="utf-8")
    assert 't("Welcome")' in source
    assert re.search(r'setup[^\n]*t\("Welcome"\)[^\n]*t\("Sign in"\)', source), path


def test_template_types_know_the_new_manifest_keys() -> None:
    types = (APP / "common/src/kdx/types.ts").read_text(encoding="utf-8")
    panel = types.split("export interface PanelSpec", 1)[1].split("\n}\n", 1)[0]
    for field in ("counts?:", "status?:", "technical?:", "show?:"):
        assert field in panel, field
    frame = (APP / "common/src/kdx/frame.ts").read_text(encoding="utf-8")
    area = frame.split("export interface Area", 1)[1].split("\n}\n", 1)[0]
    assert "counts?: string" in area
    assert "counts: entry.counts" in frame


def test_template_done_state_uses_the_shell_grey() -> None:
    css = (APP / "common/src/styles.css").read_text(encoding="utf-8")
    shell = (STATIC / "shell.css").read_text(encoding="utf-8")
    assert ".tile.state-done { border-left-color: var(--state-done); }" in css
    assert "--kdx-line); }\n.tile.state-done" not in css
    for grey in re.findall(r"--state-done: (#[0-9a-f]{6})", shell):
        assert f"--state-done: {grey}" in css, grey


def test_tour_bubble_keeps_clear_of_the_modules_heading() -> None:
    help_js = (STATIC / "shell-help.js").read_text(encoding="utf-8")
    builtin = (STATIC / "shell-builtin.js").read_text(encoding="utf-8")
    assert '"data-tour-clear": ""' in builtin
    assert "[data-tour-clear]" in help_js
