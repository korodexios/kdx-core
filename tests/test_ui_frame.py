"""core.ui.frame, core.ui.side_list and a person's own choice: how many menus a page has."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from kdx_core.cli.entry import main
from kdx_core.config.ui_fields import FRAMES, SIDE_LISTS, frame_of
from kdx_core.kernel.chassis import Chassis
from kdx_core.kernel.ui_manifest import build_manifest
from kdx_core.kernel.ui_personal import PrefsError
from kdx_core.kernel.ui_prefs import PrefsStore
from kdx_core.modules.web_console.front import STATIC_DIR
from kdx_core.security.console_doctor import console_checks

from .test_console_role import fetch, port_of
from .test_console_token import TOKEN, build

MANIFEST = "/api/v1/ui/manifest"


@pytest.fixture
def chassis(project_root: Path) -> Iterator[Chassis]:
    built = build(project_root)
    yield built
    built.shutdown()


def frame_in(chassis: Chassis) -> object:
    status, body, _ = fetch(port_of(chassis), "GET", MANIFEST, TOKEN)
    assert status == 200
    return body["frame"]


def test_a_project_that_says_nothing_has_two_menus_and_the_second_hides(chassis: Chassis) -> None:
    assert frame_in(chassis) == {"kind": "two", "side_list": "auto"}


@pytest.mark.parametrize("kind", FRAMES)
def test_the_page_learns_the_frame_of_the_project(project_root: Path, kind: str) -> None:
    built = build(project_root, **{"core.ui.frame": kind, "core.ui.side_list": "always"})
    try:
        assert frame_in(built) == {"kind": kind, "side_list": "always"}
    finally:
        built.shutdown()


def test_a_changed_frame_needs_no_restart(chassis: Chassis, project_root: Path) -> None:
    (project_root / "kdx.local.yml").write_text("core: {ui: {frame: tabs}}\n")
    assert fetch(port_of(chassis), "POST", "/api/v1/reload", TOKEN)[0] == 200
    assert frame_in(chassis) == {"kind": "tabs", "side_list": "auto"}


class Config:
    def __init__(self, values: dict[str, object]) -> None:
        self.values = values

    def get(self, key: str, default: object = None) -> object:
        return self.values.get(key, default)

    def get_int(self, key: str, default: int = 0) -> int:
        return default

    def get_str(self, key: str, default: str = "") -> str:
        return default


def test_a_word_that_is_no_frame_reads_as_the_default_and_the_doctor_says_so() -> None:
    config = Config({"core.ui.frame": "three", "core.ui.side_list": 7})
    assert frame_of(config) == {"kind": "two", "side_list": "auto"}
    said = [check.message for check in console_checks(config, None)]
    assert any("core.ui.frame" in line and "'three'" in line for line in said)
    assert any("core.ui.side_list" in line for line in said)
    good = Config({"core.ui.frame": "one", "core.ui.side_list": "always"})
    assert not console_checks(good, None)


@pytest.mark.parametrize("key", ["core.ui.frame", "core.ui.side_list"])
def test_the_settings_command_takes_only_known_words(
    project_root: Path, capsys: pytest.CaptureFixture[str], key: str
) -> None:
    base = ["--home", str(project_root), "--no-log-file", "config", "set", key]
    assert main([*base, "three"]) != 0
    printed = capsys.readouterr()
    assert ("tabs" if key.endswith("frame") else "always") in printed.out + printed.err
    assert main([*base, (FRAMES if key.endswith("frame") else SIDE_LISTS)[-1]]) == 0


def test_a_person_keeps_the_side_list_or_gives_the_choice_back(tmp_path: Path) -> None:
    store = PrefsStore(tmp_path / "ui")
    kept = store.patch("ann", {"layout": {"side_list": "always"}})
    assert kept["layout"] == {"side_list": "always"}
    assert store.patch("ann", {"layout": {"side_list": None}})["layout"] == {}
    with pytest.raises(PrefsError, match=r"layout\.side_list must be one of: auto, always"):
        store.patch("ann", {"layout": {"side_list": "never"}})


def test_the_terminal_has_the_same_choice(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base = ["--home", str(project_root), "--no-log-file", "ui", "layout"]
    assert main([*base, "set", "--side-list", "always", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["side_list"] == "always"
    assert main([*base, "set", "--side-list", "auto"]) == 0


def test_a_filling_page_may_drop_its_title_bar() -> None:
    page = {"id": "desk", "type": "embed", "title": "Desk", "src": "/desk/", "height": "fill"}

    def panel(**more: object) -> dict[str, object]:
        manifest = build_manifest([("desk", {"title": "Desk", "panels": [{**page, **more}]})])
        assert not manifest["issues"]
        return dict(manifest["modules"][0]["panels"][0])

    assert panel(bare=True)["bare"] is True
    assert "bare" not in panel() and "bare" not in panel(bare=False)
    # only a page that fills the screen can stand without a title
    assert "bare" not in panel(bare=True, height=400)


def test_the_shell_loads_the_menus_and_names_every_frame() -> None:
    page = (STATIC_DIR / "shell.html").read_text("utf-8")
    script = (STATIC_DIR / "shell-menus.js").read_text("utf-8")
    assert page.index("shell-menus.js") < page.index('src="shell.js"')
    assert 'id="chips"' in page and 'id="btn-corner"' in page
    assert "innerHTML" not in script
    for kind in FRAMES:
        assert f'"{kind}"' in script, kind
