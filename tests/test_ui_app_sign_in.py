"""The Vue and React app templates sign in with a password and know the status types."""

from __future__ import annotations

import re
from pathlib import Path

from kdx_core.cli.entry import main
from kdx_core.modules.web_console.module import STATIC_DIR

from .test_ipc import base_args

APP_ROOT = Path(__file__).resolve().parents[1] / "src" / "kdx_core" / "resources" / "app"
KDX = APP_ROOT / "common" / "src" / "kdx"
SIGN_IN_FIELD = (
    r"<input\b[^>]*aria-label=[^>]*(?:Your name|Password|Password again|Token)[^>]*[^>]*>"
)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_the_client_talks_to_the_password_routes_the_daemon_serves() -> None:
    auth = _read(KDX / "auth.ts")
    routes = _read(STATIC_DIR / "shell-signin.js")
    for path in ("/api/v1/ui/sign-in", "/api/v1/ui/password-login", "/api/v1/ui/setup"):
        assert path in auth and path in routes
    assert "/api/v1/ui/password" in auth
    for name in ("signInInfo", "signInWithPassword", "createFirstAccount", "changePassword"):
        assert f"export async function {name}(" in auth
    # a password goes into a JSON body with the cookie on; never into storage or the address
    assert 'credentials: "same-origin"' in auth
    assert "JSON.stringify(body)" in auth
    assert "setItem(KEY, password" not in auth


def test_the_status_types_are_shared_by_every_app_tier() -> None:
    types = _read(KDX / "types.ts")
    states = '"error" | "waiting" | "warning" | "running" | "ok" | "done"'
    assert f"export type State = {states};" in types
    order = '["error", "waiting", "warning", "running", "ok", "done"]'
    assert f"STATE_ORDER: State[] = {order}" in types
    assert "export type Counts = Partial<Record<State, number>>;" in types
    assert "export interface SignInInfo" in types
    assert 'export * from "./types";' in _read(KDX / "index.ts")


def _block(types: str, name: str) -> str:
    found = re.search(rf"export interface {name} \{{(.*?)\n\}}", types, re.S)
    assert found is not None, name
    return found.group(1)


def test_the_manifest_keys_for_states_and_counts_are_typed() -> None:
    """Every key ui_status adds to a panel, and an area's counts, has a field in types.ts."""
    types = _read(KDX / "types.ts")
    panel, area, status = (_block(types, n) for n in ("PanelSpec", "ModuleSpec", "StatusSpec"))
    assert "\n  counts?: string;" in panel and "\n  counts?: string;" in area
    assert "\n  status?: StatusSpec;" in panel
    assert "\n  technical?: string[];" in panel and "\n  show?: string[];" in panel
    assert "\n  column: string;" in status
    assert "\n  map?: Record<string, State>;" in status and "\n  since?: string;" in status


def test_both_app_tiers_show_the_password_and_first_account_forms() -> None:
    vue = _read(APP_ROOT / "vue" / "src" / "SignIn.vue")
    react = _read(APP_ROOT / "react" / "src" / "App.tsx")
    for text in (vue, react):
        for word in ("signInWithPassword", "createFirstAccount", "signInInfo", "setup_needs_code"):
            assert word in text
        assert "innerHTML" not in text and "dangerouslySetInnerHTML" not in text
    assert "v-html" not in vue


def test_a_seeded_vue_project_carries_the_new_client(tmp_path) -> None:
    root = tmp_path / "shop_demo"
    args = [*base_args(tmp_path), "init", "shop_demo", "--path", str(root), "--yes"]
    assert main([*args, "--ui", "vue", "--pm", "npm"]) == 0
    seeded = _read(root / "web" / "src" / "kdx" / "auth.ts")
    assert "signInWithPassword" in seeded
    assert "STATE_ORDER" in _read(root / "web" / "src" / "kdx" / "types.ts")


def test_the_token_fallback_after_the_first_account_says_why() -> None:
    for path in (APP_ROOT / "vue" / "src" / "SignIn.vue", APP_ROOT / "react" / "src" / "App.tsx"):
        lines = _read(path).splitlines()
        at = next(i for i, line in enumerate(lines) if ".catch(() => signIn(first))" in line)
        above = lines[at - 1].strip()
        assert above.startswith("//") and "token" in above and "core.ui.sign_in" in above, path.name


def test_every_sign_in_field_of_the_app_tiers_says_what_it_wants() -> None:
    # an aria-label is heard, not seen: without a word in the box a person sees empty fields
    for path in (APP_ROOT / "vue" / "src" / "SignIn.vue", APP_ROOT / "react" / "src" / "App.tsx"):
        text = _read(path)
        fields = re.findall(SIGN_IN_FIELD, text)
        assert len(fields) == 6, path.name
        for field in fields:
            assert "placeholder" in field.lower(), (path.name, field)
