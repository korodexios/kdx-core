"""People choose status colours, which states show as bubbles, and number or dot."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from kdx_core.cli.entry import main
from kdx_core.kernel.ui_prefs import PrefsError, PrefsStore, validate_prefs
from kdx_core.modules.web_console.module import STATIC_DIR

from .test_ipc import base_args

LOCALES = Path(__file__).resolve().parents[1] / "src/kdx_core/modules/web_console/locales"
ORANGE = "#b45309"  # readable on every built-in panel, light and dark


def states_of(prefs: dict) -> dict:
    return prefs["settings"].get("states", {})


def test_nothing_chosen_stores_nothing() -> None:
    assert validate_prefs({})["settings"] == {}
    assert validate_prefs({"settings": {"states": {}}})["settings"] == {}
    # the defaults are never stored: the core may change them later
    same = {"bubbles": ["error", "waiting", "warning", "running"], "bubble_style": "number"}
    assert validate_prefs({"settings": {"states": same}})["settings"] == {}


def test_a_colour_a_list_and_a_style_are_kept(tmp_path: Path) -> None:
    store = PrefsStore(tmp_path / "ui")
    wanted = {"colors": {"waiting": ORANGE}, "bubbles": ["error", "waiting"], "bubble_style": "dot"}
    prefs = store.patch("ann", {"settings": {"states": wanted}})
    assert states_of(prefs) == wanted
    assert store.load("bob")["settings"] == {}  # per person
    # a short colour is stored in full, in lower case; an empty list means no bubbles at all
    short = {"colors": {"done": "#B45"}, "bubbles": []}
    assert states_of(validate_prefs({"settings": {"states": short}})) == {
        "colors": {"done": "#bb4455"},
        "bubbles": [],
    }


def test_bubbles_come_back_in_severity_order_once() -> None:
    chosen = {"bubbles": ["running", "error", "running", "waiting"]}
    clean = validate_prefs({"settings": {"states": chosen}})
    assert states_of(clean)["bubbles"] == ["error", "waiting", "running"]


@pytest.mark.parametrize("state", ["ok", "done"])
def test_ok_and_done_never_become_bubbles(state: str) -> None:
    with pytest.raises(PrefsError, match=rf"{state}.*never.*bubble"):
        validate_prefs({"settings": {"states": {"bubbles": ["error", state]}}})


@pytest.mark.parametrize(
    "states",
    [
        {"bubbles": ["red"]},
        {"bubbles": "error"},
        {"bubbles": [1]},
        {"bubble_style": "square"},
        {"colors": {"loud": ORANGE}},
        {"colors": {"error": "red"}},
        {"colors": {"error": "#12345"}},
        {"colors": {"error": "#12345g"}},
        {"colors": {"error": "#b4530900"}},
        {"colors": {"error": 5}},
        {"colors": ["error"]},
        {"shape": "round"},
        "dots",
    ],
)
def test_anything_else_is_refused(states: object) -> None:
    with pytest.raises(PrefsError):
        validate_prefs({"settings": {"states": states}})


def settings_of(theme: str | None, colors: dict) -> dict:
    settings: dict = {"states": {"colors": colors}}
    if theme:
        settings["theme"] = theme
    return {"settings": settings}


def test_contrast_is_checked_on_the_theme_the_person_uses(tmp_path: Path) -> None:
    store = PrefsStore(tmp_path / "ui")
    # a pale colour suits a person who only uses a dark theme
    kept = store.patch("dark", settings_of("graphite", {"warning": "#ffff00"}))
    assert states_of(kept)["colors"] == {"warning": "#ffff00"}
    # and not one who uses a light theme, or follows the system (light and dark)
    for theme in ("light", None, "system", "my-own-theme"):
        with pytest.raises(PrefsError) as pale:
            store.patch("p", settings_of(theme, {"warning": "#ffff00"}))
        text = str(pale.value)
        assert "warning" in text and "#ffff00" in text and "3:1" in text, text
        assert re.search(r"1\.\d+:1", text) and "light" in text, text
    # a dark colour is the other way round, and the message names the scheme
    with pytest.raises(PrefsError) as dark:
        store.patch("p", settings_of("graphite", {"error": "#202020"}))
    assert "graphite" in str(dark.value) and re.search(r"1\.\d+:1", str(dark.value))
    assert states_of(store.patch("light", settings_of("light", {"error": "#202020"})))["colors"]
    # the theme and the colours of the same request are read together
    with pytest.raises(PrefsError):
        store.patch("p", settings_of("light", {"warning": "#ffff00"}))


def custom_store(tmp_path: Path) -> PrefsStore:
    """A store that knows two installed themes: one with a dark panel, one with a white one."""
    from kdx_core.kernel.ui_theme import ThemeStore

    folder = tmp_path / "themes"
    folder.mkdir()
    (folder / "night.json").write_text('{"panel": "#050505"}', encoding="utf-8")
    (folder / "paper.json").write_text('{"panel": "#ffffff"}', encoding="utf-8")
    finder = ThemeStore(folder)
    return PrefsStore(tmp_path / "ui", lambda: finder.themes()[0])


def test_a_custom_theme_is_checked_against_its_own_panel(tmp_path: Path) -> None:
    store = custom_store(tmp_path)
    pale = {"warning": "#ffff00"}
    assert states_of(store.patch("a", settings_of("night", pale)))["colors"] == pale
    with pytest.raises(PrefsError, match="paper"):  # white panel: yellow is lost on it
        store.patch("b", settings_of("paper", pale))
    # a theme nobody installed is read as a light and a dark one, as the browser does
    with pytest.raises(PrefsError, match="light"):
        store.patch("c", settings_of("nope", pale))
    assert states_of(store.patch("d", settings_of("paper", {"error": "#202020"})))["colors"]


def test_replace_checks_the_contrast_too(tmp_path: Path) -> None:
    store = PrefsStore(tmp_path / "ui")
    with pytest.raises(PrefsError, match="3:1"):
        store.replace("a", settings_of("light", {"warning": "#ffff00"}))
    assert not (tmp_path / "ui").exists() or not list((tmp_path / "ui").glob("prefs-a*"))
    kept = store.replace("a", settings_of("graphite", {"warning": "#ffff00"}))
    assert states_of(kept)["colors"] == {"warning": "#ffff00"}


def test_a_theme_switch_never_breaks_a_stored_colour(tmp_path: Path) -> None:
    store = PrefsStore(tmp_path / "ui")
    store.patch("ann", settings_of("graphite", {"warning": "#ffff00"}))
    prefs = store.patch("ann", {"settings": {"theme": "light"}})  # the browser falls back
    assert prefs["settings"]["theme"] == "light"
    assert states_of(store.load("ann"))["colors"] == {"warning": "#ffff00"}
    assert not list((tmp_path / "ui").glob("*.bad"))


def test_every_core_default_passes_on_its_own_theme() -> None:
    from kdx_core.kernel.ui_theme import BUILTIN, contrast_ratio

    css = (STATIC_DIR / "shell.css").read_text(encoding="utf-8")
    dark_done, light_done = re.findall(r"--state-done:\s*(#[0-9a-f]{6})", css)
    for theme, done in (("graphite", dark_done), ("light", light_done), ("contrast", dark_done)):
        tokens = BUILTIN[theme]
        defaults = [tokens[n] for n in ("error", "waiting", "warning", "ok", "accent")] + [done]
        for colour in defaults:
            assert contrast_ratio(colour, tokens["panel"]) >= 3.0, (theme, colour)


def test_the_terminal_twin_sets_shows_and_resets(project_root, capsys) -> None:
    base = [*base_args(project_root), "ui", "look", "--user", "t"]
    colours = f"waiting={ORANGE},done=#778"
    flags = ["--bubbles", "error,waiting", "--bubble-style", "dot", "--technical", "always"]
    assert main([*base, "--state-color", colours.replace("waiting", "WAITING"), *flags]) == 0
    capsys.readouterr()
    assert main([*base, "--json"]) == 0
    look = json.loads(capsys.readouterr().out)
    assert look["states"] == {
        "colors": {"waiting": ORANGE, "done": "#777788"},
        "bubbles": ["error", "waiting"],
        "bubble_style": "dot",
    }
    assert look["technical"] == "always"
    # one colour back to the default; the others stay
    assert main([*base, "--state-color", "Waiting=NONE", "--technical", "fold"]) == 0
    capsys.readouterr()
    assert main([*base, "--json"]) == 0
    look = json.loads(capsys.readouterr().out)
    assert look["states"]["colors"] == {"done": "#777788"} and look["technical"] == "fold"
    assert main([*base, "--bubbles", "None"]) == 0
    capsys.readouterr()
    assert main([*base, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["states"]["bubbles"] == []
    assert main([*base, "--states-reset"]) == 0
    capsys.readouterr()
    assert main([*base, "--json"]) == 0
    look = json.loads(capsys.readouterr().out)
    assert look["states"] == {} and look["technical"] == "fold"


@pytest.mark.parametrize(
    ("flags", "words"),
    [
        (["--state-color", "warning=#ffff00"], ["warning", "3:1", "light"]),
        (["--state-color", "warning"], ["STATE=COLOUR"]),
        (["--state-color", "loud=#b45309"], ["loud"]),
        (["--bubbles", "error,done"], ["done", "bubble"]),
        (["--bubbles", "red"], ["red"]),
        (["--bubble-style", "square"], []),
    ],
)
def test_the_terminal_twin_refuses_with_a_reason(project_root, capsys, flags, words) -> None:
    code = None
    try:
        code = main([*base_args(project_root), "ui", "look", "--user", "r", *flags])
    except SystemExit as stop:  # argparse refuses a value outside the choices
        code = int(stop.code or 0)
    captured = capsys.readouterr()
    assert code != 0
    for word in words:
        assert word in captured.out + captured.err
    assert main([*base_args(project_root), "ui", "look", "--user", "r", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["states"] == {}  # nothing half-saved


def test_the_shell_applies_the_choice_and_keeps_bubble_text_readable() -> None:
    status = (STATIC_DIR / "shell-status.js").read_text(encoding="utf-8")
    assert "bubble_style" in status and "--state-" in status and "K.contrast" in status
    assert "bubble-ink" in (STATIC_DIR / "shell.css").read_text(encoding="utf-8")
    settings = (STATIC_DIR / "shell-settings.js").read_text(encoding="utf-8")
    for word in ("Reset to defaults", "look-state-", "bubble_style", "kdx ui look --state-color"):
        assert word in settings, word
    assert 'typeof value === "object"' not in settings  # an empty bubbles list is "no bubbles"
    assert "ignored" in status and "Too faint on this theme" in settings
    assert "const chosen" in status  # the chosen theme, as the daemon reads it


def test_every_new_word_is_in_the_catalogues() -> None:
    settings = (STATIC_DIR / "shell-settings.js").read_text(encoding="utf-8")
    words = (
        "Status colours",
        "Reset to defaults",
        "Show as a bubble",
        "Bubbles show",
        "Too faint on this theme; the default is used.",
    )
    pot = (LOCALES / "kdx-web.pot").read_text(encoding="utf-8")
    for word in words:
        assert word in settings
        for catalogue in [LOCALES / "kdx-web.pot", *LOCALES.glob("*/kdx-web.po")]:
            assert f'msgid "{word}"' in catalogue.read_text(encoding="utf-8"), (catalogue, word)
    sk = (LOCALES / "sk/kdx-web.po").read_text(encoding="utf-8")
    assert pot and 'msgid "Reset to defaults"\nmsgstr ""' not in sk
