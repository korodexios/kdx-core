"""The shell's backend: window layout, side-list trees, dock/position, themes."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from kdx_core.cli.entry import main
from kdx_core.constants import ExitCode
from kdx_core.kernel.ui_manifest import build_manifest
from kdx_core.kernel.ui_prefs import PrefsError, PrefsStore, empty_prefs, validate_prefs
from kdx_core.kernel.ui_theme import (
    BUILTIN,
    HIGH_CONTRAST,
    ThemeError,
    ThemeStore,
    check_theme,
    complete,
    contrast_ratio,
    css_variables,
    parse_theme,
)
from kdx_core.kernel.ui_tree import TreeError, node, nodes_payload, page_nodes
from kdx_core.modules.web_console.personal_commands import pane_list as _pane_list

from .test_ipc import base_args, ipc_chassis
from .test_web_console import console_of

SHELL_SCRIPTS = (
    "shell.js",
    "shell-builtin.js",
    "shell-help.js",
    "shell-settings.js",
    "shell-signin.js",
    "shell-menus.js",
    "shell-overview.js",
    "shell-run.js",
    "shell-table.js",
    "shell-config.js",
    "shell-address.js",
    "shell-frame.js",
    "shell-pages.js",
    "shell-search.js",
    "shell-reader.js",
)

# -- layout preferences ----------------------------------------------------------


def test_layout_is_validated_and_patched_key_by_key(tmp_path: Path) -> None:
    store = PrefsStore(tmp_path / "ui")
    store.patch("ann", {"layout": {"sizes": {"side": 300}, "hidden": ["bottom"]}})
    prefs = store.patch("ann", {"layout": {"sizes": {"inspector": 320}, "ribbon": "labels"}})
    assert prefs["layout"] == {
        "sizes": {"side": 300, "inspector": 320},
        "hidden": ["bottom"],
        "ribbon": "labels",
    }
    cleared = store.patch("ann", {"layout": {"sizes": {"side": None}}})
    assert cleared["layout"]["sizes"] == {"inspector": 320}
    assert store.reset("ann", ("layout",))["layout"] == {}
    assert empty_prefs()["layout"] == {}


@pytest.mark.parametrize(
    "layout",
    [
        {"sizes": {"side": 20}},  # below the pane's limit
        {"sizes": {"side": True}},
        {"sizes": {"ribbon": 44}},  # the ribbon is not resizable
        {"hidden": ["sidebar"]},
        {"ribbon": "huge"},
        {"open": ["a b"]},
        {"open": ["x"] * 201},
        {"nonsense": 1},
        {"area": "Not Valid"},
        "wide",
    ],
)
def test_layout_refuses_nonsense(layout: object) -> None:
    with pytest.raises(PrefsError):
        validate_prefs({"layout": layout})


def test_layout_keeps_open_nodes_unique_and_hidden_in_pane_order() -> None:
    clean = validate_prefs(
        {"layout": {"open": ["a", "b", "a"], "hidden": ["inspector", "ribbon"], "area": "items"}}
    )["layout"]
    assert clean == {"open": ["a", "b"], "hidden": ["ribbon", "inspector"], "area": "items"}


def test_pane_list_understands_all_and_rejects_unknown() -> None:
    assert _pane_list("all") == ["ribbon", "side", "bottom", "inspector"]
    assert _pane_list(" side , bottom ") == ["side", "bottom"]
    assert _pane_list(None) == []
    with pytest.raises(ValueError):
        _pane_list("left")


# -- manifest: placement, sections, dock -----------------------------------------


def _ui(**extra: object) -> dict[str, object]:
    panel = [{"id": "p", "type": "text", "text": "hi"}]
    return {"panels": panel, **extra}


def test_manifest_carries_position_counts_sections_and_dock() -> None:
    manifest = build_manifest(
        [
            (
                "items",
                {
                    "position": "bottom",
                    "counts": "/api/v1/x/count",
                    "sections": [
                        {"id": "groups", "title": "Groups", "tree": "/api/v1/x/tree"},
                        {"id": "labels", "tree": "/api/v1/x/labels", "empty": "None"},
                    ],
                    "panels": [
                        {
                            "id": "player",
                            "type": "text",
                            "text": "x",
                            "dock": "bottom",
                            "locked": True,
                        },
                        {"id": "plain", "type": "text", "text": "y"},
                    ],
                },
            )
        ]
    )
    entry = manifest["modules"][0]
    assert entry["position"] == "bottom" and entry["counts"] == "/api/v1/x/count"
    assert [s["id"] for s in entry["sections"]] == ["groups", "labels"]
    assert entry["sections"][1]["title"] == "labels" and entry["sections"][1]["empty"] == "None"
    player, plain = entry["panels"]
    assert player["dock"] == "bottom" and player["locked"] is True
    assert "dock" not in plain and "locked" not in plain
    assert manifest["issues"] == []


def test_manifest_without_shell_keys_keeps_its_old_shape() -> None:
    entry = build_manifest([("m", _ui())])["modules"][0]
    assert set(entry) == {"module", "title", "icon", "order", "panels"}


def test_manifest_drops_bad_shell_declarations_and_says_why() -> None:
    manifest = build_manifest(
        [
            (
                "m",
                _ui(
                    position="left",
                    counts="http://elsewhere/x",
                    sections=[
                        {"id": "ok", "tree": "/api/v1/t"},
                        {"id": "ok", "tree": "/api/v1/t"},  # duplicate
                        {"id": "notree"},
                        {"id": "../x", "tree": "/api/v1/t"},
                        "nope",
                    ],
                ),
            )
        ]
    )
    entry = manifest["modules"][0]
    assert "position" not in entry and "counts" not in entry
    assert [s["id"] for s in entry["sections"]] == ["ok"]
    assert len(manifest["issues"]) >= 5


def test_an_area_with_only_sections_is_still_an_entry() -> None:
    manifest = build_manifest([("m", {"sections": [{"id": "a", "tree": "/api/v1/t"}]})])
    assert manifest["modules"][0]["panels"] == []


def test_bad_dock_is_reported_and_ignored() -> None:
    manifest = build_manifest(
        [("m", {"panels": [{"id": "p", "type": "text", "text": "x", "dock": "left"}]})]
    )
    assert "dock" not in manifest["modules"][0]["panels"][0]
    assert any("dock" in issue["message"] for issue in manifest["issues"])


# -- tree nodes ------------------------------------------------------------------


def test_tree_nodes_are_checked_and_unique() -> None:
    payload = nodes_payload(
        [
            {
                "id": "c1",
                "label": "Item 1",
                "meta": "pending",
                "state": "warning",
                "has_children": True,
                "opens": "item-detail",
            },
            {"id": "c2", "label": "Item 2"},
        ]
    )
    assert payload["nodes"][0] == {
        "id": "c1",
        "label": "Item 1",
        "meta": "pending",
        "state": "warning",
        "has_children": True,
        "opens": "item-detail",
    }
    assert payload["nodes"][1] == {"id": "c2", "label": "Item 2"}
    for bad in (
        lambda: node("a b", "x"),
        lambda: node("a", ""),
        lambda: node("a", "x\ny"),
        lambda: node("a", "x", state="purple"),
        lambda: node("a", "x", opens="Bad Panel"),
        lambda: nodes_payload([{"id": "a", "label": "x"}, {"id": "a", "label": "y"}]),
        lambda: nodes_payload({"id": str(i), "label": "x"} for i in range(501)),
    ):
        with pytest.raises(TreeError):
            bad()


# -- themes ----------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(BUILTIN))
def test_every_builtin_theme_meets_aa_and_contrast_meets_aaa(name: str) -> None:
    assert all(row["ok"] for row in check_theme(BUILTIN[name], "AA")), name
    if name in HIGH_CONTRAST:
        assert all(row["ok"] for row in check_theme(BUILTIN[name], "AAA"))


def test_contrast_ratio_matches_the_wcag_extremes() -> None:
    assert contrast_ratio("#000", "#fff") == pytest.approx(21.0)
    assert contrast_ratio("#777777", "#777777") == pytest.approx(1.0)
    with pytest.raises(ThemeError):
        check_theme(BUILTIN["light"], "A")


def test_css_and_json_themes_parse_and_inherit() -> None:
    css = ":root[data-x] { --kdx-bg: #101010; --kdx-accent:#ff00aa }"
    assert parse_theme(css, ".css", "t.css") == {"bg": "#101010", "accent": "#ff00aa"}
    assert parse_theme('{"tokens": {"text": "#fff"}}', ".json", "t.json") == {"text": "#fff"}
    full = complete({"bg": "#101010"})
    assert full["bg"] == "#101010" and full["text"] == BUILTIN["graphite"]["text"]
    variables = css_variables(full)
    assert variables["--kdx-text"] == variables["--fg"] == variables["--text"]
    assert variables["--kdx-muted"] == variables["--mut"]


@pytest.mark.parametrize(
    ("text", "suffix"),
    [
        (":root { --kdx-bg: red; }", ".css"),
        (":root { --kdx-nothing: #fff; }", ".css"),
        ("body { color: #fff }", ".css"),
        ("[1]", ".json"),
        ("{", ".json"),
        ('{"tokens": {"bg": 5}}', ".json"),
        ("x" * 20000, ".css"),
    ],
)
def test_bad_theme_files_are_refused(text: str, suffix: str) -> None:
    with pytest.raises(ThemeError):
        parse_theme(text, suffix, "bad")


def test_theme_store_merges_sources_and_reports_bad_files(tmp_path: Path) -> None:
    project, user = tmp_path / "themes", tmp_path / "user"
    project.mkdir()
    user.mkdir()
    (project / "ocean.css").write_text(":root { --kdx-bg: #001a2c; }", encoding="utf-8")
    (project / "light.json").write_text('{"bg": "#ffffff"}', encoding="utf-8")  # overrides built-in
    (user / "ocean.css").write_text(":root { --kdx-bg: #002b45; }", encoding="utf-8")
    (user / "broken.css").write_text(":root { --kdx-bg: nope; }", encoding="utf-8")
    (user / "Bad Name.css").write_text(":root { --kdx-bg: #fff; }", encoding="utf-8")
    found, problems = ThemeStore(project, user).themes()
    assert found["ocean"].source == "user" and found["ocean"].tokens["bg"] == "#002b45"
    assert found["light"].source == "project" and found["light"].tokens["bg"] == "#ffffff"
    assert found["graphite"].source == "builtin"
    assert len(problems) == 2
    with pytest.raises(ThemeError, match="available"):
        ThemeStore(project).get("missing")


def test_theme_route_follows_the_callers_choice_and_survives_a_missing_theme(
    project_root,
) -> None:
    chassis = ipc_chassis(project_root)
    chassis.initialize()
    try:
        console = console_of(chassis)
        assert console.theme_desk.payload("ann")["active"] == "system"
        console.prefs.patch("ann", {"settings": {"theme": "light"}})
        light = console.theme_desk.payload("ann")
        assert light["active"] == "light" and light["tokens"]["bg"] == "#f6f5fa"
        assert "--kdx-bg: #f6f5fa;" in light["css"]
        assert console.theme_desk.payload("bob")["active"] == "system"  # per person
        assert console.theme_desk.payload("ann", "contrast")["active"] == "contrast"
        console.prefs.patch("ann", {"settings": {"theme": "system"}})
        system = console.theme_desk.payload("ann")
        assert system["system"] == {"dark": "graphite", "light": "light"}
        console.prefs.patch("ann", {"settings": {"theme": "gone"}})
        fallback = console.theme_desk.payload("ann")
        assert fallback["active"] == "graphite" and fallback["problems"]
        assert {"graphite", "light", "contrast", "system"} <= {
            t["name"] for t in fallback["themes"]
        }
        json.dumps(fallback)  # the payload is plain JSON
    finally:
        chassis.shutdown()


# -- the terminal does everything the shell does ------------------------------------


def test_layout_commands_round_trip(project_root, capsys) -> None:
    base = [*base_args(project_root), "ui", "layout"]
    assert main([*base, "set", "--side", "300", "--hide", "bottom,inspector", "--user", "t"]) == 0
    assert main([*base, "set", "--show", "inspector", "--ribbon", "labels", "--user", "t"]) == 0
    capsys.readouterr()
    assert main([*base, "show", "--user", "t", "--json"]) == 0
    layout = json.loads(capsys.readouterr().out)
    assert layout == {
        "sizes": {"side": 300},
        "hidden": ["bottom"],
        "shown": ["inspector"],
        "ribbon": "labels",
    }
    assert main([*base, "set", "--hide", "all", "--show", "side", "--user", "t"]) == 0
    capsys.readouterr()
    assert main([*base, "show", "--user", "t", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["hidden"] == ["ribbon", "bottom", "inspector"]
    assert main([*base, "set", "--user", "t"]) == int(ExitCode.USAGE_ERROR)  # nothing to change
    assert main([*base, "set", "--hide", "left", "--user", "t"]) == int(ExitCode.USAGE_ERROR)
    assert main([*base, "reset", "--user", "t"]) == 0
    capsys.readouterr()
    assert main([*base, "show", "--user", "t", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {}


def test_theme_commands_choose_check_and_print_css(project_root, capsys, tmp_path) -> None:
    base = [*base_args(project_root), "ui", "theme"]
    assert main([*base, "set", "light", "--user", "t"]) == 0
    assert main([*base, "set", "nonsuch", "--user", "t"]) == int(ExitCode.USAGE_ERROR)
    capsys.readouterr()
    assert main([*base, "list", "--user", "t", "--json"]) == 0
    listing = json.loads(capsys.readouterr().out)
    assert listing["active"] == "light"
    assert {"graphite", "light", "contrast", "system"} <= {t["name"] for t in listing["themes"]}
    assert main([*base, "show", "--css", "--user", "t"]) == 0
    assert "--kdx-bg: #f6f5fa;" in capsys.readouterr().out
    assert main([*base, "check", "contrast", "--level", "AAA"]) == 0
    weak = tmp_path / "weak.css"
    weak.write_text(":root { --kdx-text: #888888; --kdx-bg: #909090; }", encoding="utf-8")
    capsys.readouterr()
    assert main([*base, "check", str(weak), "--json"]) == int(ExitCode.ERROR)
    report = json.loads(capsys.readouterr().out)
    assert report["ok"] is False and report["pairs"][0]["ok"] is False
    assert main([*base, "check", str(tmp_path / "missing.css")]) == int(ExitCode.USAGE_ERROR)
    assert main([*base, "set", "system", "--user", "t"]) == 0


# -- the shell page ----------------------------------------------------------------


def test_shell_page_ships_and_keeps_the_console_security_rules() -> None:
    from kdx_core.modules.web_console.front import STATIC_DIR

    for name in ("shell.html", "shell.js", "shell.css"):
        assert (STATIC_DIR / name).is_file(), name
    page = (STATIC_DIR / "shell.html").read_text(encoding="utf-8")
    assert "script-src 'self'" in page and "style-src 'self'" in page
    assert "unsafe-inline" not in page and "<script>" not in page and "style=" not in page
    script = "".join((STATIC_DIR / name).read_text(encoding="utf-8") for name in SHELL_SCRIPTS)
    assert "innerHTML" not in script  # daemon data is only ever written as text
    assert "eval(" not in script and 'setAttribute("style"' not in script
    for endpoint in (
        "/api/v1/ui/manifest",
        "/api/v1/ui/theme",
        "/api/v1/ui/prefs",
        "/api/v1/rpc",
        "/api/v1/jobs",
        "/api/v1/ui/config/edit",
        "/api/v1/ui/catalog",
        "/api/v1/status",
        "/api/v1/ui/logs",
        "/api/v1/ui/config",
        "/api/v1/ui/audit",
        "/api/v1/reload",
        "/api/v1/shutdown",
    ):
        assert endpoint in script


def test_the_shell_holds_everything_the_classic_console_did() -> None:
    from kdx_core.modules.web_console.front import STATIC_DIR

    builtin = (STATIC_DIR / "shell-builtin.js").read_text(encoding="utf-8")
    for area in ('id: "home"', 'id: "commands"', 'id: "activity"', 'id: "system"'):
        assert area in builtin, area
    for kind in (
        "command",
        "daemon",
        "modules",
        "diagnostics",
        "tasks",
        "config",
        "logs",
        "events",
        "jobs",
        "audit",
    ):
        assert re.search(rf"\b{kind}: render\w+", builtin), kind
    overview = (STATIC_DIR / "shell-overview.js").read_text(encoding="utf-8")
    assert "home: renderHome" in overview
    shell = (STATIC_DIR / "shell.js").read_text(encoding="utf-8")
    assert "window.kdxShellParts" in shell and "K.renderers[panel.type]" in shell
    # a command form shows the line a terminal user would type
    assert "Same in a terminal:" in shell


def test_the_shell_helps_a_first_time_user() -> None:
    from kdx_core.modules.web_console.front import STATIC_DIR

    page = (STATIC_DIR / "shell.html").read_text(encoding="utf-8")
    assert page.index('src="shell-help.js"') < page.index('src="shell.js"')
    assert 'id="banner"' in page and 'id="banner-retry"' in page  # offline: say so, offer a retry
    shell = (STATIC_DIR / "shell.js").read_text(encoding="utf-8")
    assert 'layout().ribbon !== "icons"' in shell  # labels unless a person turned them off
    assert '.start_area || "home"' in shell  # opens on Home
    assert "problem(error, draw)" in shell  # a failed panel says why and offers to try again
    help_js = (STATIC_DIR / "shell-help.js").read_text(encoding="utf-8")
    assert 'id: "help"' in help_js and "data-tour-skip" in help_js
    assert 'settings: { tour: "done" }' in help_js


def test_start_area_and_tour_are_remembered_settings() -> None:
    prefs = validate_prefs({"settings": {"start_area": "last", "tour": "done"}})
    assert prefs["settings"] == {"start_area": "last", "tour": "done"}
    with pytest.raises(PrefsError):
        validate_prefs({"settings": {"tour": "x" * 500}})


def test_console_url_can_point_at_the_shell() -> None:
    from kdx_core.kernel.ipc import IpcDiscovery
    from kdx_core.modules.web_console.front import SHELL_PAGE
    from kdx_core.modules.web_console.login_cli import console_url

    discovery = IpcDiscovery(pid=1, host="127.0.0.1", port=1234, token="tok", started_at=0.0)
    assert console_url(discovery).endswith("/ui/")
    assert console_url(discovery, f"/ui/{SHELL_PAGE}").endswith("/ui/shell.html")


def test_split_layout_is_validated_and_set_from_the_terminal(project_root, capsys) -> None:
    assert validate_prefs({"layout": {"split": "vertical"}})["layout"] == {"split": "vertical"}
    for bad in ("diagonal", 3):
        with pytest.raises(PrefsError):
            validate_prefs({"layout": {"split": bad}})
    base = [*base_args(project_root), "ui", "layout"]
    assert main([*base, "set", "--split", "horizontal", "--user", "t"]) == 0
    capsys.readouterr()
    assert main([*base, "show", "--user", "t", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"split": "horizontal"}
    assert main([*base, "reset", "--user", "t"]) == 0


def test_tabs_are_off_unless_chosen_and_can_be_closed_in_groups(project_root, capsys) -> None:
    assert validate_prefs({"layout": {"tabs": "on"}})["layout"] == {"tabs": "on"}
    with pytest.raises(PrefsError):
        validate_prefs({"layout": {"tabs": "maybe"}})
    base = [*base_args(project_root), "ui", "layout"]
    assert main([*base, "set", "--tabs", "on", "--user", "t"]) == 0
    capsys.readouterr()
    assert main([*base, "show", "--user", "t", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"tabs": "on"}
    assert main([*base, "reset", "--user", "t"]) == 0
    static = Path(__file__).resolve().parents[1] / "src/kdx_core/modules/web_console/static"
    shell = (static / "shell.js").read_text(encoding="utf-8")
    assert 'const tabsOn = () => layout().tabs === "on";' in shell  # off unless chosen
    assert "overflow-y: hidden" in (static / "shell.css").read_text(encoding="utf-8")
    frame = (static / "shell-frame.js").read_text(encoding="utf-8")
    for which in ('"one"', '"others"', '"right"', '"all"'):
        assert which in frame
    assert 'id="tabbar" class="tabbar" hidden' in (static / "shell.html").read_text("utf-8")


def test_empty_panes_can_be_kept_and_any_screen_docked_at_the_bottom(project_root, capsys) -> None:
    layout = {"shown": ["inspector", "bottom"], "docked": ["activity/logs"]}
    assert validate_prefs({"layout": layout})["layout"] == {
        "shown": ["bottom", "inspector"],
        "docked": ["activity/logs"],
    }
    for wrong in ({"shown": ["side"]}, {"docked": ["no slash"]}):
        with pytest.raises(PrefsError):
            validate_prefs({"layout": wrong})
    base = [*base_args(project_root), "ui", "layout"]
    assert main([*base, "set", "--hide", "bottom", "--user", "d"]) == 0
    assert (
        main(
            [
                *base,
                "set",
                "--show",
                "bottom,inspector",
                "--dock",
                "activity/logs",
                "--dock",
                "system/modules",
                "--user",
                "d",
            ]
        )
        == 0
    )
    assert (
        main([*base, "set", "--undock", "activity/logs", "--hide", "inspector", "--user", "d"]) == 0
    )
    capsys.readouterr()
    assert main([*base, "show", "--user", "d", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "hidden": ["inspector"],
        "shown": ["bottom"],
        "docked": ["system/modules"],
    }
    static = Path(__file__).resolve().parents[1] / "src/kdx_core/modules/web_console/static"
    shell = (static / "shell.js").read_text(encoding="utf-8")
    assert "function dockButton(tab)" in shell and "keep-${pane}" in shell
    assert ".app.no-dock:not(.keep-bottom) #bottom" in (static / "shell.css").read_text("utf-8")
    assert "K.paneVisible(pane)" in (static / "shell-frame.js").read_text(encoding="utf-8")


def test_shell_files_stay_project_neutral_and_have_palette_split_and_language() -> None:
    from kdx_core.modules.web_console.front import STATIC_DIR

    page = (STATIC_DIR / "shell.html").read_text(encoding="utf-8")
    script = (STATIC_DIR / "shell.js").read_text(encoding="utf-8")
    for needle in ("palette", "shortcuts", "surface-b", 'id="btn-view"', 'id="state-pill"'):
        assert needle in page, needle
    for needle in ("openPalette", "setSplit", "loadI18n", "/api/v1/ui/i18n"):
        assert needle in script, needle
    # that the core names no project using it is guarded in test_no_downstream_names.py


def test_shell_script_has_no_shorthand_property_for_an_undefined_variable() -> None:
    """A text-column cell once read `el("td", { plain })` with no such variable."""
    from kdx_core.modules.web_console.front import STATIC_DIR

    script = (STATIC_DIR / "shell.js").read_text(encoding="utf-8")
    assert "{ plain }" not in script
    assert 'default: return el("td", { plain: text });' in script


# -- {node}, paged trees, detail kinds ---------------------------------------------


def _panel(**extra: object) -> dict[str, object]:
    return {"id": "p", "type": "table", "columns": ["id"], **extra}


def test_panel_source_may_name_the_selected_node() -> None:
    manifest = build_manifest(
        [("m", {"panels": [_panel(source="/api/v1/kb/list?under={node}", path="rows")]})]
    )
    assert manifest["issues"] == []
    assert manifest["modules"][0]["panels"][0]["source"] == "/api/v1/kb/list?under={node}"


@pytest.mark.parametrize(
    "source",
    [
        "/api/v1/kb/list?under={id}",  # only {node} is allowed in a panel source
        "/api/v1/kb/list?under={node",  # unbalanced
        "/api/v1/kb/list?under=node}",
        "/api/v1/kb/{node}/../x",
        "/api/v1/kb/list?a={node}{}",
        "/elsewhere/list?under={node}",
    ],
)
def test_panel_source_refuses_other_placeholders(source: str) -> None:
    manifest = build_manifest([("m", {"panels": [_panel(source=source, path="rows")]})])
    assert manifest["modules"] == []  # the only panel is dropped, so the entry is too
    assert manifest["issues"]


def test_detail_kinds_are_kept_and_checked() -> None:
    detail = {
        "source": "/api/v1/kb/read?path={path}",
        "path": "data",
        "kinds": {"body": "text", "title": "line", "x": "html"},
    }
    panel = _panel(source="/api/v1/kb/list", path="r", detail=detail)
    manifest = build_manifest([("m", {"panels": [panel]})])
    kept = manifest["modules"][0]["panels"][0]["detail"]["kinds"]
    assert kept == {"body": "text", "title": "line"}
    assert any("html" in issue["message"] for issue in manifest["issues"])


def test_more_node_carries_a_cursor_and_opens_nothing() -> None:
    marker = node("more.100", "Load more", more=True, next="100")
    assert marker == {"id": "more.100", "label": "Load more", "more": True, "next": "100"}
    for bad in (
        lambda: node("m", "x", more=True),  # no cursor
        lambda: node("m", "x", more=True, next="a b"),
        lambda: node("m", "x", more=True, next="1", opens="panel"),
        lambda: node("m", "x", more=True, next="1", has_children=True),
        lambda: node("m", "x", next="1"),  # a cursor without 'more'
        lambda: nodes_payload(
            [{"id": "m", "label": "x", "more": True, "next": "1"}, {"id": "b", "label": "y"}]
        ),
    ):
        with pytest.raises(TreeError):
            bad()


def test_page_nodes_walks_a_long_list_without_losing_or_repeating_items() -> None:
    items = [{"id": f"i{n}", "label": f"Item {n}"} for n in range(1234)]
    seen: list[str] = []
    cursor = ""
    pages = 0
    while True:
        payload = page_nodes(items, after=cursor, size=499)
        assert len(payload["nodes"]) <= 500
        pages += 1
        last = payload["nodes"][-1]
        seen.extend(n["id"] for n in payload["nodes"] if not n.get("more"))
        if not last.get("more"):
            break
        cursor = last["next"]
    assert seen == [i["id"] for i in items]
    assert pages == 3


def test_page_nodes_edges() -> None:
    assert page_nodes([]) == {"nodes": []}
    exact = [{"id": f"i{n}", "label": "x"} for n in range(5)]
    assert not any(n.get("more") for n in page_nodes(exact, size=5)["nodes"])  # fits, no marker
    assert page_nodes(exact, after="5") == {"nodes": []}
    for bad_cursor in ("abc", "-1", "6"):
        with pytest.raises(TreeError):
            page_nodes(exact, after=bad_cursor)
    for bad_size in (0, 500, -3):
        with pytest.raises(TreeError):
            page_nodes(exact, size=bad_size)


def test_shell_script_wires_node_paging_long_values_and_a_phone_layout() -> None:
    from kdx_core.modules.web_console.front import STATIC_DIR

    script = (STATIC_DIR / "shell.js").read_text(encoding="utf-8")
    css = (STATIC_DIR / "shell.css").read_text(encoding="utf-8")
    html = (STATIC_DIR / "shell.html").read_text(encoding="utf-8")
    assert "encodeURIComponent(nodeId())" in script and "refreshNodePanels" in script
    assert "after=${encodeURIComponent(after)}" in script and "node.more" in script
    assert "LONG_TEXT" in script and 'el("details"' in script
    assert 'id="btn-list"' in html and 'id="side-back"' in html
    assert "@media (max-width: 699px)" in css and ".bottom.empty" in css
    assert "overflow: hidden; } /* splitter hit areas" in css


def test_shell_script_parses_when_node_is_installed() -> None:
    import shutil
    import subprocess

    from kdx_core.modules.web_console.front import STATIC_DIR

    node_exe = shutil.which("node")
    if node_exe is None:
        pytest.skip("node is not installed")
    for name in (*SHELL_SCRIPTS, "console-redirect.js", "token-store.js"):
        result = subprocess.run(
            [node_exe, "--check", str(STATIC_DIR / name)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert result.returncode == 0, (name, result.stderr)


def test_shell_no_longer_links_a_classic_console_and_a_picked_panel_takes_the_narrow_page() -> None:
    from kdx_core.modules.web_console.front import STATIC_DIR

    script = (STATIC_DIR / "shell.js").read_text(encoding="utf-8")
    assert 'href: "./"' not in script and 'location.href = "./"' not in script
    assert "console.html" not in script
    assert "console.html" not in (STATIC_DIR / "shell.html").read_text(encoding="utf-8")
    opened = script[script.index("function openPanel") : script.index("function closeTab")]
    assert 'classList.add("hide-side")' in opened


# -- personal: look, menu, favourites (phase 3 of the GUI overhaul) ---------------------


def test_look_settings_are_checked_value_by_value() -> None:
    clean = validate_prefs(
        {
            "settings": {
                "accent": "#ABCDEF",
                "density": "compact",
                "font_size": "large",
                "start_area": "last",
            }
        }
    )
    assert clean["settings"] == {
        "accent": "#abcdef",
        "density": "compact",
        "font_size": "large",
        "start_area": "last",
    }
    for bad in (
        {"accent": "red"},
        {"density": "tight"},
        {"font_size": "huge"},
        {"start_area": "Not An Id"},
        {"colour": "#000000"},
    ):
        with pytest.raises(PrefsError):
            validate_prefs({"settings": bad})


def test_favourites_are_area_slash_panel_and_unique() -> None:
    layout = validate_prefs(
        {"layout": {"favorites": ["system/daemon", "commands/backup.run", "system/daemon"]}}
    )["layout"]
    assert layout == {"favorites": ["system/daemon", "commands/backup.run"]}
    for bad in (["no-slash"], ["Bad/x"], "system/daemon", ["a/b"] * 51):
        with pytest.raises(PrefsError):
            validate_prefs({"layout": {"favorites": bad}})


def test_look_and_menu_commands_round_trip(project_root, capsys) -> None:
    ui = [*base_args(project_root), "ui"]
    assert main([*ui, "look", "--accent", "#0E7490", "--font-size", "large", "--user", "t"]) == 0
    assert main([*ui, "look", "--accent", "teal", "--user", "t"]) == int(ExitCode.USAGE_ERROR)
    capsys.readouterr()
    assert main([*ui, "look", "--json", "--user", "t"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "accent": "#0e7490",
        "density": "",
        "font_size": "large",
        "start_area": "",
        "states": {},
        "technical": "fold",
    }
    assert main([*ui, "look", "--accent", "none", "--user", "t"]) == 0
    assert (
        main(
            [
                *ui,
                "menu",
                "--order",
                "home,commands",
                "--rename",
                "commands=Run",
                "--rename",
                "system/config=Settings file",
                "--hide",
                "activity/audit",
                "--favorite",
                "system/daemon",
                "--favorite",
                "home/overview",
                "--user",
                "t",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                *ui,
                "menu",
                "--unfavorite",
                "home/overview",
                "--show",
                "activity/audit",
                "--rename",
                "commands=",
                "--user",
                "t",
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert main([*ui, "menu", "--json", "--user", "t"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "nav": {"home": {"order": 0}, "commands": {"order": 1}},
        "panels": {"system.config": {"label": "Settings file"}},
        "favorites": ["system/daemon"],
    }
    # a layout reset forgets the window shape, not the favourites of the menu
    assert main([*ui, "layout", "set", "--side", "300", "--user", "t"]) == 0
    assert main([*ui, "layout", "reset", "--user", "t"]) == 0
    capsys.readouterr()
    assert main([*ui, "layout", "show", "--json", "--user", "t"]) == 0
    assert json.loads(capsys.readouterr().out) == {"favorites": ["system/daemon"]}


def test_a_terminal_without_user_changes_what_the_owner_sees(project_root, capsys) -> None:
    from kdx_core.kernel.users import OWNER_NAME

    assert main([*base_args(project_root), "ui", "look", "--density", "compact"]) == 0
    store = PrefsStore(project_root / "data" / "ui")
    assert store.load(OWNER_NAME)["settings"] == {"density": "compact"}


def test_the_shell_draws_every_personal_choice() -> None:
    from kdx_core.modules.web_console.front import STATIC_DIR

    page = (STATIC_DIR / "shell.html").read_text(encoding="utf-8")
    assert page.index('src="shell-settings.js"') < page.index('src="shell.js"')
    shell = (STATIC_DIR / "shell.js").read_text(encoding="utf-8")
    for needle in (
        "function overlay(",
        "function applyLook(",
        "function pinButton(",
        "function askButton(",
        '"settings" || item.id === "help"',
    ):
        assert needle in shell, needle
    settings = (STATIC_DIR / "shell-settings.js").read_text(encoding="utf-8")
    for kind in ("appearance", "menu", '"home-items"', "layout"):
        assert re.search(rf"{kind}: render\w+", settings), kind
    assert "innerHTML" not in settings and "eval(" not in settings


def test_the_frame_has_a_view_menu_connection_details_and_a_useful_status_bar() -> None:
    from kdx_core.modules.web_console.front import STATIC_DIR

    page = (STATIC_DIR / "shell.html").read_text(encoding="utf-8")
    assert page.index('src="shell-frame.js"') < page.index('src="shell.js"')
    # no loose pane toggles or selects in the top bar: one View button and the state pill
    for gone in ('id="pane-toggles"', 'id="theme-select"', '<select id="lang"', "status-theme"):
        assert gone not in page, gone
    for needle in (
        'aria-controls="view-menu"',
        'aria-controls="conn"',
        'id="status-uptime"',
        'id="status-save"',
        'id="status-user"',
        'id="brand"',
    ):
        assert needle in page, needle
    frame = (STATIC_DIR / "shell-frame.js").read_text(encoding="utf-8")
    for needle in (
        '"data-pane": pane',
        "K.togglePane",
        "K.setSplit",
        "K.chooseTheme",
        "K.setLocale",
        "density",
        "KdxToken.forget",
        "uptime_seconds",
        "K.onStatus.push",
        "Escape",
    ):
        assert needle in frame, needle
    shell = (STATIC_DIR / "shell.js").read_text(encoding="utf-8")
    # tabs per area, a single card without a second title, panes that show only when useful
    for needle in (
        "state.lastTab[tab.area] = key",
        'card.classList.add("solo")',
        '"no-dock"',
        '"no-inspect"',
        'saved("saving")',
        "buildToggles",
    ):
        assert (needle in shell) is (needle != "buildToggles"), needle


def test_a_weak_accent_is_named_with_its_contrast(project_root, capsys) -> None:
    from kdx_core.modules.web_console.personal_commands import accent_contrast

    ratios = accent_contrast("#ffff00")
    assert ratios["light"] < 3 < ratios["graphite"]
    assert main([*base_args(project_root), "ui", "look", "--accent", "#ffff00"]) == 0
    assert "light" in capsys.readouterr().out
    assert main([*base_args(project_root), "ui", "look", "--accent", "#5b3fd1", "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["accent"] == "#5b3fd1" and shown["accent_contrast"]["light"] > 3


def test_the_shell_can_be_used_with_a_keyboard_and_a_screen_reader() -> None:
    from kdx_core.modules.web_console.front import STATIC_DIR

    page = (STATIC_DIR / "shell.html").read_text(encoding="utf-8")
    for needle in ('id="skip"', 'role="tabpanel"', 'aria-label="Open screens"'):
        assert needle in page, needle
    shell = (STATIC_DIR / "shell.js").read_text(encoding="utf-8")
    # tabs and the areas strip move with arrow keys; a tab closes with its own button
    for needle in (
        "function tabKeys(",
        "function ribbonKeys(",
        '"tab-close"',
        "ArrowRight",
        '"aria-current": state.active === key ? "page" : null',
    ):
        assert needle in shell, needle
    # buttons in the side list are not listbox options
    assert 'tree-node", "aria-selected"' not in shell
    settings = (STATIC_DIR / "shell-settings.js").read_text(encoding="utf-8")
    assert "K.contrast(" in settings and "3:1" in settings


def test_the_sign_in_page_is_wired_for_people() -> None:
    """The gate's forms, their accessibility, the link without F5 and the boot hook."""
    from kdx_core.modules.web_console.front import STATIC_DIR

    page = (STATIC_DIR / "shell.html").read_text(encoding="utf-8")
    assert page.index('src="shell-signin.js"') < page.index('src="shell.js"')
    for needle in (
        'autocomplete="username"',
        'autocomplete="current-password"',
        'autocomplete="new-password"',
        'autocomplete="one-time-code"',
        'inputmode="numeric"',
        'id="signin-remember" type="checkbox" checked',
        'role="alert"',
        '<details id="gate-other"',
        "<code>kdx tls init</code>",
        "<code>kdx run --tls</code>",
    ):
        assert needle in page, needle
    for field in ("setup-name", "setup-password", "setup-again", "setup-code", "signin-name"):
        assert f'<label for="{field}">' in page, field
    store = (STATIC_DIR / "token-store.js").read_text(encoding="utf-8")
    assert 'addEventListener("hashchange"' in store and '"kdx-signed-in"' in store
    shell = (STATIC_DIR / "shell.js").read_text(encoding="utf-8")
    assert 'addEventListener("kdx-signed-in"' in shell and "K.signIn.show(" in shell
    assert "if (!state.ticking)" in shell  # signing in again keeps one status timer
    signin = (STATIC_DIR / "shell-signin.js").read_text(encoding="utf-8")
    assert "/api/v1/ui/setup" in signin and "/api/v1/ui/password-login" in signin
    assert "if (info.setup_needs_code) body.code" in signin  # no code field unless one is asked
    assert "localStorage" not in signin and "sessionStorage" not in signin
    settings = (STATIC_DIR / "shell-settings.js").read_text(encoding="utf-8")
    assert "account: renderAccount" in settings and "K.signIn.changePassword(" in settings
    assert '$("gate-other").open = !password' in signin  # each draw decides afresh
    assert 'status === 401) form.querySelector("#account-old").value = ""' in settings


def test_the_sign_in_page_holds_the_keyboard() -> None:
    """Behind the sign-in page nothing takes focus and no shortcut opens a hidden overlay."""
    from kdx_core.modules.web_console.front import STATIC_DIR

    shell = (STATIC_DIR / "shell.js").read_text(encoding="utf-8")
    gate = shell[shell.index("function showGate") : shell.index("async function refreshStatus")]
    assert "behindGate(true)" in gate and "node.inert = asleep" in shell
    assert "behindGate(false)" in shell[shell.index("async function boot") :]
    keys = shell[shell.index("function shortcuts(event)") :]
    assert '!$("token-gate").hidden' in keys[: keys.index('event.key === "?"')]


# -- the console after a person acts (core-proposal 016) -----------------------------------


def _function_body(source: str, name: str) -> str:
    start = source.index(f"function {name}(")
    return source[start : source.index("\n  }\n", start)]


def test_shell_refreshes_counts_after_a_command() -> None:
    from kdx_core.modules.web_console.front import STATIC_DIR

    shell = (STATIC_DIR / "shell.js").read_text(encoding="utf-8")
    run = _function_body(shell, "runCommand")
    assert run.index("await followJob(") < run.index("refreshCounts()")  # success or failure alike
    assert "finally" in run
    # a live event of a panel in an area with counts asks again, once, debounced
    assert "countsSoon" in _function_body(shell, "watchTopics")
    # the inspector follows the reloaded row, or clears; another panel's inspector is left alone
    assert "state.inspected = " in _function_body(shell, "renderInspector")
    table = _function_body(shell, "renderTable")
    assert "K.rows.sameTable(state.inspected, area, panel)" in table and "K.rows.rowKey(" in table
    rows = (STATIC_DIR / "shell-rows.js").read_text(encoding="utf-8")
    assert "function rowKey(columns, row)" in rows and "rowKey" in rows.split("K.rows = {")[1]


def test_row_actions_are_drawn_only_where_they_apply() -> None:
    from kdx_core.modules.web_console.front import STATIC_DIR

    shell = (STATIC_DIR / "shell.js").read_text(encoding="utf-8")
    rows = (STATIC_DIR / "shell-rows.js").read_text(encoding="utf-8")
    assert "function applies(action, row)" in rows and "applies" in rows.split("K.rows = {")[1]
    applies = _function_body(rows, "applies")
    assert "String(value)" in applies and "undefined" in applies  # a missing column never matches
    # the filter sits on the buttons only: the cell is always drawn, so the column keeps its place
    start = shell.index("const actionCell = ")
    cell = shell[start : shell.index("const head = el(", start)]
    assert "actions.filter((action) => K.rows.applies(action, row))" in cell
    assert 'el("td", { class: "row-actions" })' in cell


def test_forms_for_people_fold_hidden_arguments_and_name_a_missing_required_one() -> None:
    from kdx_core.modules.web_console.front import STATIC_DIR

    shell = (STATIC_DIR / "shell.js").read_text(encoding="utf-8")
    detail = (STATIC_DIR / "shell-detail.js").read_text(encoding="utf-8")
    assert "folded" in detail.split("K.rowForm = {")[1]
    rule = _function_body(detail, "folded")
    assert "hidden === true" in rule and 'dest === "as_json"' in rule and "hidden !== false" in rule
    form = _function_body(shell, "renderForm")
    assert "spec.label" in form and "spec.text" in form and "spec.label ?" not in form
    assert "K.rowForm.folded(" in form and "arg.required" in form
    note = _function_body(detail, "formFold")  # the note says only what is true of the fields in it
    assert "Filled in from the row." in note and "Arguments most people leave alone." in note
    assert "Filled in from the row, or arguments most people leave alone." in note
    assert "fold.open = true" in form  # a required argument in the fold stays reachable
    assert '"{field} is required."' in form
    assert "fields: action.fields || {}" in shell


def test_narrow_tables_become_cards() -> None:
    from kdx_core.modules.web_console.front import STATIC_DIR

    shell = (STATIC_DIR / "shell.js").read_text(encoding="utf-8")
    rows = (STATIC_DIR / "shell-rows.js").read_text(encoding="utf-8")
    css = (STATIC_DIR / "shell.css").read_text(encoding="utf-8")
    assert "function cardTitle(columns, row)" in rows and "cardTitle" in rows.split("K.rows = {")[1]
    title = _function_body(rows, "cardTitle")
    assert "rowKey" not in title and "dig(" in title
    table = _function_body(shell, "renderTable")
    assert "K.rows.cardTitle(columns, row)" in table  # the card's accessible name
    assert "data-row-key" in table and "K.rows.rowKey(columns, row)" in table
    assert "tabindex" in table and "Enter" in table  # a card opens from the keyboard
    assert "data-label" in table  # one DOM: the CSS switch shows the column label on a card
    # the switch is at 900 CSS px; the old phone-only scrolling table rule is gone
    assert "@media (max-width: 899px)" in css
    assert ".card .content table { width: max-content" not in css


def test_builtin_tables_are_cards_too() -> None:
    from kdx_core.modules.web_console.front import STATIC_DIR

    builtin = (STATIC_DIR / "shell-builtin.js").read_text(encoding="utf-8")
    table = _function_body(builtin, "tableOf")
    assert 'class: "rows"' in table and "data-label" in table and "data-row-key" in table
    assert "K.rows.cardTitle(columns, row)" in table and "tabindex" in table


def test_inspector_speaks_like_the_table() -> None:
    from kdx_core.modules.web_console.front import STATIC_DIR

    shell = (STATIC_DIR / "shell.js").read_text(encoding="utf-8")
    # the row's column kinds reach the inspector; the same formatters draw them
    table = _function_body(shell, "renderTable")
    assert "kinds: K.rows.kindsOf(columns)" in table
    assert "K.kindNode(" in _function_body(shell, "valueNode")
    detail = (STATIC_DIR / "shell-detail.js").read_text(encoding="utf-8")
    kind = _function_body(detail, "kindNode")
    words = ("time", "bytes", "duration", "prose", "K.fmtTime", "K.fmtBytes")
    words += ("K.fmtDuration", "proseBox(")
    for word in words:
        assert word in kind
    assert "function proseBox(" in detail and "K.proseBox = proseBox" in detail
    assert "function proseBox(" not in shell and "K.proseBox(" in _function_body(shell, "proseNode")
    assert "ctx.kinds" in _function_body(shell, "pairList")
    # "Details" draws the columns' kinds too; the detail's own kinds (text, line) win
    assert "Object.assign({}, K.rows.kindsOf(columns), panel.detail.kinds)" in table
    rows = (STATIC_DIR / "shell-rows.js").read_text(encoding="utf-8")
    assert "function kindsOf(columns)" in rows and "kindsOf" in rows.split("K.rows = {")[1]


def test_inspected_row_is_keyed_by_area_module_panel_and_key() -> None:
    from kdx_core.modules.web_console.front import STATIC_DIR

    shell = (STATIC_DIR / "shell.js").read_text(encoding="utf-8")
    render = _function_body(shell, "renderInspector")
    for part in ("area:", "module:", "panelId:", "key:"):
        assert part in render.split("state.inspected = ")[1].split(";")[0]
    follow = _function_body(shell, "renderTable").split("const followInspector")[1].split("};")[0]
    assert "K.rows.sameTable(state.inspected, area, panel)" in follow
    rows = (STATIC_DIR / "shell-rows.js").read_text(encoding="utf-8")
    same = _function_body(rows, "sameTable")
    assert "panelId" in same and "area" in same and "module" in same


def test_action_buttons_do_not_inspect_their_row() -> None:
    from kdx_core.modules.web_console.front import STATIC_DIR

    shell = (STATIC_DIR / "shell.js").read_text(encoding="utf-8")
    cell = _function_body(shell, "renderTable").split("const actionCell")[1].split("const head")[0]
    assert cell.count("stopPropagation()") >= 2  # the Details button and the action buttons


def test_form_fields_say_words_and_passwords_take_the_servers_length() -> None:
    from kdx_core.kernel.passwords import MAX_LENGTH
    from kdx_core.modules.web_console.front import STATIC_DIR
    from kdx_core.modules.web_console.sign_in_shared import MAX_FIELD

    shell = (STATIC_DIR / "shell.js").read_text(encoding="utf-8")
    detail = (STATIC_DIR / "shell-detail.js").read_text(encoding="utf-8")
    # "note_text" -> "Note text", then the module's words, then t()
    words = _function_body(detail, "fieldWords")
    assert 'replace(/[_-]+/g, " ")' in words and "toUpperCase()" in words and "K.tm(" in words
    assert "K.rowForm = { plan, formFold, folded, fieldWords }" in detail
    form = _function_body(shell, "renderForm")
    label_line = form.split("const label")[1].split("\n")[0]
    assert "K.rowForm.fieldWords(" in form and "arg.flags[" not in label_line
    assert f"PASSWORD_MAX = {MAX_LENGTH}" in detail
    assert f"PASSWORD_MAX = {MAX_FIELD}" in detail  # the sign-in route's own limit says the same
    assert (
        '"JSON output"' in words and "as_json" in words
    )  # the --json switch has a word of its own
    assert 'maxlength: "256"' not in shell
    assert "K.PASSWORD_MAX" in form


def test_a_time_is_drawn_in_the_page_language_and_a_cell_of_a_kind_stays_on_one_line() -> None:
    from kdx_core.modules.web_console.front import STATIC_DIR

    shell = (STATIC_DIR / "shell.js").read_text(encoding="utf-8")
    rows = (STATIC_DIR / "shell-rows.js").read_text(encoding="utf-8")
    css = (STATIC_DIR / "shell.css").read_text(encoding="utf-8")
    assert "toLocaleString(" not in shell and "K.rows.timeText(value, i18n.locale)" in shell
    assert "function timeText(" in rows and "toLocaleString(locale" in rows
    assert "timeText" in rows.split("K.rows = {")[1]
    assert shell.count('class: "cell-fit"') == 3 and "td.cell-fit { white-space: nowrap; }" in css
    assert ".row-actions { white-space: normal; }" in css  # the buttons wrap, none is cut off
    assert ".prose-box p { margin: 0 0 1.45em;" in css  # a blank line is a whole line of the clip
