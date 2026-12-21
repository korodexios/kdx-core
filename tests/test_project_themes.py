"""The amber themes, the project's own default theme, theme.css and hand-written colours."""

from __future__ import annotations

import http.client
import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from korodexios_core.cli.entry import main
from korodexios_core.kernel.chassis import Chassis
from korodexios_core.kernel.ipc import TOKEN_HEADER
from korodexios_core.kernel.ui_page_colors import colors_in, page_colors
from korodexios_core.kernel.ui_theme import (
    BUILTIN,
    OPTIONAL,
    TOKENS,
    ThemeError,
    ThemeStore,
    check_theme,
    complete,
    contrast_ratio,
    parse_theme,
)

from .test_console_token import build

CSS = "/api/v1/ui/theme.css"
APP = Path(__file__).resolve().parents[1] / "src/korodexios_core/resources/app"


@pytest.fixture
def chassis(project_root: Path) -> Iterator[Chassis]:
    folder = project_root / "themes"
    folder.mkdir()
    (folder / "moss.css").write_text(":root { --kdx-bg: #101510; --kdx-radius: 2px; }")
    (folder / "broken.css").write_text(":root { --kdx-bg: url(x); }")
    built = build(
        project_root,
        **{"modules.web_console.theme": "amber", "modules.web_console.theme_light": "amber-light"},
    )
    yield built
    built.shutdown()


def get_css(chassis: Chassis, token: str = "") -> tuple[int, str, dict[str, str]]:
    assert chassis.ipc is not None and chassis.ipc.discovery is not None
    link = http.client.HTTPConnection("127.0.0.1", chassis.ipc.discovery.port, timeout=5)
    link.request("GET", CSS, headers={TOKEN_HEADER: token} if token else {})
    answer = link.getresponse()
    body = answer.read().decode()
    link.close()
    return answer.status, body, dict(answer.headers)


@pytest.mark.parametrize("name", sorted(BUILTIN))
def test_every_builtin_theme_is_complete_and_readable_on_a_raised_surface(name: str) -> None:
    full = complete(BUILTIN[name])
    assert set(BUILTIN[name]) == set(TOKENS) and set(full) == {*TOKENS, *OPTIONAL}
    assert all(row["ok"] for row in check_theme(full))
    for token in ("text", "muted"):
        assert contrast_ratio(full[token], full["raise"]) >= 4.5, token


def test_optional_tokens_have_their_own_rules() -> None:
    text = '{"raise": "#222", "love": "#f00", "veil": "#00000099", "radius": "0.5rem"}'
    assert parse_theme(text, ".json", "t")["veil"] == "#00000099"
    for bad in (
        '{"bg": "#00000099"}',
        '{"raise": "#00000099"}',
        '{"radius": "9em"}',
        '{"radius": "999px"}',
        '{"radius": "8px;} body{x"}',
        '{"radius": "calc(1px)"}',
        '{"veil": "black"}',
        '{"shadow": "#000"}',
    ):
        with pytest.raises(ThemeError):
            parse_theme(bad, ".json", "t")


def test_an_optional_token_is_checked_only_when_a_theme_sets_it() -> None:
    pairs = {row["pair"] for row in check_theme(complete({}))}
    assert not any("raise" in pair or "love" in pair for pair in pairs)
    rows = {r["pair"]: r for r in check_theme(complete({"raise": "#e6e4ee", "love": "#1e1d26"}))}
    assert rows["text on raise"]["ok"] is False
    assert rows["love on panel"]["ok"] is False and rows["love on panel"]["need"] == 3.0


def test_an_old_theme_file_stays_valid(tmp_path: Path) -> None:
    (tmp_path / "old.css").write_text(":root { --kdx-panel: #202020; --kdx-sel: #404040; }")
    found, problems = ThemeStore(tmp_path).themes()
    assert not problems and found["old"].tokens["raise"] == "#303030"


def test_the_stylesheet_needs_no_token_and_tells_colours_only(chassis: Chassis) -> None:
    status, text, headers = get_css(chassis)
    assert status == 200 and headers["Content-Type"].startswith("text/css")
    assert headers["Cache-Control"] == "private, no-cache" and "Cookie" in headers["Vary"]
    dark, light = text.split("@media (prefers-color-scheme: light)")
    assert "--kdx-accent: #f2a950;" in dark and "color-scheme: dark;" in dark
    assert "--kdx-accent: #9a5200;" in light and "color-scheme: light;" in light
    for told in ("amber", "moss", "broken", "graphite", "themes", "/*"):
        assert told not in text


def test_a_person_s_choice_wins_over_the_project_s(chassis: Chassis) -> None:
    from korodexios_core.modules.web_console.module import WebConsoleModule

    assert chassis.users is not None
    token = chassis.users.add("eve", "viewer")
    module = chassis.registry.require("web_console").module
    assert isinstance(module, WebConsoleModule)
    assert get_css(chassis, token)[1] == get_css(chassis)[1]
    module.prefs.patch("eve", {"settings": {"theme": "moss", "accent": "#ffffff"}})
    _, text, _ = get_css(chassis, token)
    assert "--kdx-bg: #101510;" in text and "--kdx-radius: 2px;" in text and "@media" not in text
    assert "--kdx-accent: #ffffff;" in text and "--kdx-on-accent: #17161c;" in text
    assert "#101510" not in get_css(chassis)[1]
    payload = module.theme_desk.payload("bob")
    assert payload["system"] == {"dark": "amber", "light": "amber-light"}
    assert payload["tokens"]["bg"] == "#141416"
    module.prefs.patch("eve", {"settings": {"theme": "gone"}})
    assert module.theme_desk.payload("eve")["active"] == "amber"
    assert get_css(chassis, token)[0] == 200


def test_an_unknown_project_theme_falls_back_and_says_so(project_root: Path) -> None:
    built = build(project_root, **{"modules.web_console.theme": "nonsuch"})
    try:
        assert "#17161c" in get_css(built)[1]
        desk = built.registry.require("web_console").module.theme_desk  # type: ignore[attr-defined]
        assert any("nonsuch" in problem for problem in desk.payload("eve")["problems"])
    finally:
        built.shutdown()


PAGE = """/* #111111 */
:root { --brand: #222222; }
:where(:root) { --x: rgb(1, 2, 3); }
.a { color: var(--kdx-text, #333333); background: #444; }
#fade { border: 1px solid rgba(0, 0, 0, .3); }
.b { color: white; mask: url(#abc); }
"""


def test_the_page_check_lists_hand_written_colours() -> None:
    found = [(item.line, item.color) for item in colors_in(PAGE)]
    assert found == [(4, "#444"), (5, "rgba(0, 0, 0, .3)"), (6, "white")]
    script = "const c = '#ff0000'; // #00ff00\nlink.href = '#add';\nid('#fade');\n"
    assert [item.color for item in colors_in(script)] == ["#ff0000"]


def test_the_page_check_is_advice_and_skips_what_is_built(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    web = project_root / "web"
    (web / "node_modules").mkdir(parents=True)
    (web / "node_modules" / "x.css").write_text("a { color: #123456; }")
    (web / "page.css").write_text("a { color: #123456; }")
    base = ["--home", str(project_root), "--no-log-file", "ui", "theme", "check"]
    assert main([*base, "--page", str(web), "--json"]) == 0
    colors = json.loads(capsys.readouterr().out)["colors"]
    assert colors == [{"file": "page.css", "line": 1, "color": "#123456"}]
    assert main([*base, "--page", str(web)]) == 0
    assert "page.css" in capsys.readouterr().out
    assert main([*base, "--page", str(web / "nothing")]) != 0
    assert main(base) != 0


@pytest.mark.parametrize("tier", ["common", "vue", "react"])
def test_our_own_templates_follow_the_theme(tier: str) -> None:
    found = [item for item in page_colors(APP / tier) if ".test." not in item.file]
    code = {item.color for item in found if item.file.endswith((".ts", ".tsx", ".vue"))}
    assert code <= {"#ffffff", "#17161c", "#5b3fd1"}  # ink on a person's accent, its first value
    assert not [item for item in found if item.file.endswith((".css", ".html"))], found
    if tier != "common":
        assert CSS in (APP / tier / "index.html").read_text()
