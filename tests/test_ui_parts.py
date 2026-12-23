"""The shape tokens of a theme, and ui.css: the ready parts any page of the daemon may use."""

from __future__ import annotations

import http.client
import json
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

from kdx_core.cli.entry import main
from kdx_core.kernel.chassis import Chassis
from kdx_core.kernel.ui_page_colors import page_shapes, shapes_in
from kdx_core.kernel.ui_theme import (
    BUILTIN,
    OPTIONAL,
    SHAPES,
    TOKENS,
    ThemeError,
    complete,
    css_text,
    parse_theme,
)

from .test_console_token import build

STATIC = Path(__file__).resolve().parents[1] / "src/kdx_core/modules/web_console/static"
APP = Path(__file__).resolve().parents[1] / "src/kdx_core/resources"
UI_CSS = "/api/v1/ui/ui.css"


@pytest.fixture
def chassis(project_root: Path) -> Iterator[Chassis]:
    built = build(project_root)
    yield built
    built.shutdown()


def get(chassis: Chassis, path: str) -> tuple[int, str, dict[str, str]]:
    assert chassis.ipc is not None and chassis.ipc.discovery is not None
    link = http.client.HTTPConnection("127.0.0.1", chassis.ipc.discovery.port, timeout=5)
    link.request("GET", path)
    answer = link.getresponse()
    body = answer.read().decode()
    link.close()
    return answer.status, body, dict(answer.headers)


def one(name: str, value: str) -> str:
    return parse_theme(json.dumps({name: value}), ".json", "t")[name]


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("font", '"Atkinson Hyperlegible", system-ui, sans-serif'),
        ("font", "Georgia, serif"),
        ("font-size", "16px"),
        ("font-size", "12.5px"),
        ("btn-radius", "999px"),
        ("btn-radius", "0.25rem"),
        ("btn-weight", "400"),
        ("btn-border", "2px"),
        ("shadow", "#00000022"),
        ("shadow", "#0000"),
    ],
)
def test_a_theme_sets_the_font_the_buttons_and_the_shadow(name: str, value: str) -> None:
    assert one(name, value) == value


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("font", "x; } body { display: none"),
        ("font", "url(https://example.org/a.woff2)"),
        ("font", ""),
        ("font-size", "3px"),
        ("font-size", "40px"),
        ("font-size", "1rem"),
        ("btn-radius", "50%"),
        ("btn-weight", "900"),
        ("btn-weight", "bold"),
        ("btn-border", "9px"),
        ("shadow", "0 0 9px red"),
    ],
)
def test_a_shape_outside_its_safe_range_is_refused(name: str, value: str) -> None:
    with pytest.raises(ThemeError, match=f"{name} must be"):
        one(name, value)


def test_a_zero_is_a_length_so_a_calculation_with_it_stays_valid() -> None:
    assert [one(name, "0") for name in ("radius", "btn-radius", "btn-border")] == ["0px"] * 3


def test_a_theme_that_says_nothing_of_shapes_keeps_the_look_it_had() -> None:
    full = complete(BUILTIN["graphite"])
    assert {full["radius"], full["btn-radius"], full["btn-weight"]} == {"8px", "6px", "600"}
    assert (full["font-size"], full["btn-border"]) == ("14px", "1px")
    # the corners of a button follow the corners of a card until the theme says otherwise
    assert complete({**BUILTIN["graphite"], "radius": "0px"})["btn-radius"] == "0px"
    assert complete({**BUILTIN["graphite"], "radius": "1rem"})["btn-radius"] == "0.75rem"


def test_a_theme_survives_being_printed_and_read_again(tmp_path: Path) -> None:
    from kdx_core.kernel.ui_theme import Theme

    theme = complete({**BUILTIN["graphite"], "font": 'Inter, "Segoe UI"', "shadow": "#0000"})
    assert parse_theme(css_text(Theme("t", "user", theme)), ".css", "t") == theme


def test_the_console_writes_no_corner_text_size_font_or_shadow_by_hand() -> None:
    css = (STATIC / "shell.css").read_text("utf-8")
    found = [item for item in shapes_in(css, "shell.css") if ".bubble" not in _rule(css, item.line)]
    assert not found, found[:5]
    assert "rgba(" not in css
    for token in SHAPES:
        assert f"var(--kdx-{token})" in css, token
        assert f"--kdx-{token}:" in css, f"{token} has no fallback before the theme loads"


def _rule(css: str, line: int) -> str:
    """Return the selector of the rule that line *line* of *css* belongs to."""
    before = "\n".join(css.split("\n")[:line])
    return before[: before.rfind("{") + 1].rsplit("}", 1)[-1]


def test_the_ready_parts_need_no_token_and_hold_tokens_only(chassis: Chassis) -> None:
    status, css, headers = get(chassis, UI_CSS)
    assert status == 200 and headers["Content-Type"].startswith("text/css")
    for part in ("btn", "btn-main", "btn-danger", "chip", "card", "list", "row", "bar", "field"):
        assert re.search(rf"\.kdx-{part}\b", css), part
    assert not shapes_in(css) and "url(" not in css and "@import" not in css
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", css)
    known = {*TOKENS, *OPTIONAL}
    assert set(re.findall(r"var\(--kdx-([a-z-]+)", css)) <= known
    assert "min-height: 44px" in css and ":focus-visible" in css


def test_every_class_of_ui_css_carries_the_prefix() -> None:
    css = re.sub(r"/\*.*?\*/", "", (STATIC / "ui.css").read_text("utf-8"), flags=re.S)
    classes = set(re.findall(r"\.([a-zA-Z][\w-]*)", re.sub(r"\{[^{}]*\}", "", css)))
    assert classes and all(name.startswith("kdx-") for name in classes), classes


def test_the_page_check_lists_corners_and_fonts_written_by_hand() -> None:
    css = (
        ".a { border-radius: 6px; }\n"
        ".b { font-size: 13px; font-family: Arial, sans-serif; }\n"
        ".c { font: 15px/1.4 Georgia; }\n"
        ":root { font-size: 14px; }\n"
        ".ok { border-radius: var(--kdx-radius); font-size: .9em; border-radius: 50%; }\n"
        ".pill { border-radius: 999px; font: inherit; border-radius: 0; }\n"
        ".calc { border-radius: calc(var(--kdx-radius, 8px) * .5); font-size: 90%; }\n"
        ".code { font-family: ui-monospace, monospace; }\n"
        "/* border-radius: 4px */\n"
    )
    assert [(item.line, item.kind) for item in shapes_in(css)] == [
        (1, "corner"),
        (2, "text size"),
        (2, "font"),
        (3, "font"),
    ]


def test_the_command_lists_shapes_beside_colours(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "a.css").write_text(".a { color: #ff0000; border-radius: 6px; }")
    monkeypatch.chdir(tmp_path)
    base = ["--home", str(tmp_path), "--no-log-file", "ui", "theme", "check", "--page", "a.css"]
    assert main([*base, "--json"]) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer["colors"] == [{"file": "a.css", "line": 1, "color": "#ff0000"}]
    assert answer["shapes"] == [{"file": "a.css", "line": 1, "kind": "corner", "value": "6px"}]
    assert main(base) == 0
    assert "6px" in capsys.readouterr().out


@pytest.mark.parametrize("tier", ["app/common", "app/vue", "app/react", "app/module", "seed/web"])
def test_our_own_templates_write_no_shape_by_hand(tier: str, tmp_path: Path) -> None:
    for path in (APP / tier).rglob("*"):
        if path.is_file() and "locales" not in path.parts:
            name = path.name.removesuffix(".template")
            target = tmp_path / path.relative_to(APP / tier).with_name(name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(path.read_bytes())
    assert not page_shapes(tmp_path)


@pytest.mark.parametrize(
    "page",
    ["app/vue/index.html", "app/react/index.html", "seed/web/index.html.template"],
)
def test_a_new_page_links_the_theme_and_the_parts(page: str) -> None:
    text = (APP / page).read_text("utf-8")
    assert text.index("/api/v1/ui/theme.css") < text.index(UI_CSS)
