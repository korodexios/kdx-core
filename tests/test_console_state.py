"""What a browser would trip over in the console and the project apps, read from their sources.

scripts/console_state_check.py checks the same in a real browser.
"""

from __future__ import annotations

import re
from pathlib import Path

from kdx_core.kernel.http_files import PAGE_POLICY
from kdx_core.modules.web_console.front import STATIC_DIR

from .test_console_token import TOKEN, TOKEN_HEADER, build, call
from .test_form_words import LOCALES, _pairs

APP_ROOT = Path(__file__).resolve().parents[1] / "src" / "kdx_core" / "resources" / "app"
COMMENT_OR_TEXT = re.compile(
    r"""/\*.*?\*/|(?<![:"'`\\])//[^\n]*|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'""", re.S
)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_every_constant_the_console_uses_exists() -> None:
    """A renamed constant is an error only when its line runs: here, when the daemon is gone."""
    missing = {}
    for path in sorted(STATIC_DIR.glob("*.js")):
        code = COMMENT_OR_TEXT.sub('""', _read(path))
        used = set(re.findall(r"(?<![.\w$])([A-Z][A-Z0-9]*_[A-Z0-9_]+)\b(?!\s*:)", code))
        known = set(re.findall(r"\b(?:const|let|var)\s+([A-Z][A-Z0-9_]+)\b", code))
        for group in re.findall(r"\b(?:const|let)\s*\{([^}]*)\}\s*=", code):
            known.update(re.findall(r"\w+", group))
        if used - known:
            missing[path.name] = sorted(used - known)
    assert not missing


def test_the_page_allows_what_the_daemon_s_own_policy_allows() -> None:
    page = _read(STATIC_DIR / "shell.html")
    for source in ("img-src", "media-src"):
        wanted = re.search(rf"{source} [^;]+", PAGE_POLICY)
        assert wanted is not None and wanted.group(0) in page, source


def test_an_answer_with_data_is_kept_in_no_cache(project_root: Path) -> None:
    chassis = build(project_root)
    try:
        for path in ("/api/v1/status", "/api/v1/ui/prefs"):
            status, _, answer = call(chassis, "GET", path, {TOKEN_HEADER: TOKEN})
            assert status == 200
            assert answer.headers.get_all("Cache-Control") == ["no-store"], path
    finally:
        chassis.shutdown()


def test_pins_are_put_on_top_of_what_is_stored() -> None:
    """Two windows each hold the list as they loaded it: sending it whole loses the other's pin."""
    for path in STATIC_DIR.glob("*.js"):
        assert not re.search(
            r"saveLayout\(\{ (?:favorites|docked): (?!favourites \})", _read(path)
        ), path.name


def test_a_path_never_leads_to_another_host() -> None:
    """A browser reads a backslash after the first slash, and a tab, as part of '//host'."""
    for path in (STATIC_DIR / "shell.js", APP_ROOT / "common/src/kdx/media.ts"):
        rule = re.search(r"/\^\\/\(\?!\[(.+?)\]\)/\.test\(text\)", _read(path))
        assert rule is not None and rule.group(1) == r"/\\", path.name
        assert r"/[\\\u0000-\u001f]/.test(text)" in _read(path), path.name


def test_signing_out_starts_the_page_anew() -> None:
    shell = _read(STATIC_DIR / "shell.js")
    start_over = shell[shell.index("function startOver(") :].split("\n  }\n", 1)[0]
    assert "location.reload()" in start_over
    for name in ("shell-frame.js", "shell-signin.js"):
        assert 'K.showGate(t("Signed out."), true)' in _read(STATIC_DIR / name)
    for tier in ("vue/src/App.vue", "react/src/App.tsx"):
        assert re.search(
            r"signOut\(\)\.finally\(\(\) => window\.location\.reload\(\)\)", _read(APP_ROOT / tier)
        ), tier


def test_the_app_forms_mask_a_secret_and_never_save_it() -> None:
    for tier, field, mask in (
        ("vue/src/panels/FormPanel.vue", "vue/src/panels/FormField.vue", "isSecret(arg, fields)"),
        ("react/src/form.tsx", "react/src/form.tsx", "isSecret(arg, panel.fields)"),
    ):
        text = _read(APP_ROOT / tier)
        assert mask in _read(APP_ROOT / field), field
        saved = re.findall(r"save\(\{ (?:values|defaults): \{ \[[\w.]+\]: (\w+)", text)
        assert saved == ["open", "open"], (tier, saved)


def test_the_words_of_the_app_tiers_are_in_the_catalogue() -> None:
    known = _pairs(_read(LOCALES / "kdx-web.pot"))
    for tier in ("vue", "react"):
        for path in (APP_ROOT / tier / "src").rglob("*.*"):
            if path.suffix not in {".vue", ".tsx", ".ts"} or ".test." in path.name:
                continue
            for word in re.findall(r'\bt\((?:"([^"]+)"|\'([^\']+)\')\)', _read(path)):
                assert "".join(word) in known, (path.name, word)


def test_a_finished_command_is_read_out() -> None:
    shell = _read(STATIC_DIR / "shell.js")
    assert 'role: "status", "aria-busy": "true"' in shell
    assert 'card.meta.removeAttribute("aria-busy")' in shell
    for name, wanted in (
        ("vue/src/panels/ActionButton.vue", 1),
        ("vue/src/panels/FormPanel.vue", 1),
        ("vue/src/panels/TablePanel.vue", 1),
        ("react/src/panels.tsx", 1),
        ("react/src/form.tsx", 1),
        ("react/src/table.tsx", 1),
    ):
        found = re.findall(r'<div role="status" :?aria-busy=', _read(APP_ROOT / name))
        assert len(found) == wanted, name


def test_a_hint_in_a_field_of_an_app_is_readable() -> None:
    css = _read(APP_ROOT / "common/src/styles.css")
    assert "::placeholder { color: var(--kdx-muted); opacity: 1; }" in css
    assert (
        "button, input, select, textarea { font: inherit; color: inherit; max-width: 100%; }" in css
    )
