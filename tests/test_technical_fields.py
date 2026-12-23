"""Technical fields: what the manifest sends, what may be saved, and what the shell is told."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from kdx_core.cli.config_edit import apply_edits
from kdx_core.config.defaults import CORE_DEFAULTS
from kdx_core.config.editor import ConfigEditError, declared_keys, plan_edits
from kdx_core.config.ui_fields import MAX_SHOW_FIELDS, clean_show_fields
from kdx_core.kernel.ipc import IpcRequest
from kdx_core.kernel.ui_manifest import build_manifest
from kdx_core.kernel.ui_prefs import PrefsError, PrefsStore, validate_prefs
from kdx_core.kernel.ui_status import TECHNICAL_PATTERNS
from kdx_core.modules.web_console import technical_fields
from kdx_core.modules.web_console.front import STATIC_DIR
from kdx_core.modules.web_console.module import CONFIG_EDIT_PATH

from .test_status_demo import demo_chassis
from .test_web_console import console_of, ipc_chassis

ROOT = Path(__file__).resolve().parents[1]
CLAUSE = 'show = ["id"] keeps a default-technical field visible'
TABLE: dict[str, Any] = {
    "id": "queue",
    "type": "table",
    "source": "/api/v1/tickets/queue",
    "path": "tickets",
    "columns": ["title"],
    "actions": [
        {
            "id": "reply",
            "label": "Reply",
            "command": "tickets reply",
            "form": True,
            "args": {"ticket": "{id}"},
        },
    ],
}


def _post(body: Any) -> IpcRequest:
    return IpcRequest(method="POST", path=CONFIG_EDIT_PATH, query={}, payload=body)


# -- the manifest ------------------------------------------------------------------


def test_the_key_exists_and_starts_empty() -> None:
    assert CORE_DEFAULTS["core.ui.show_fields"] == []


def test_the_manifest_carries_the_patterns_and_the_chosen_fields(project_root: Path) -> None:
    chassis = ipc_chassis(project_root)
    chassis.initialize()
    try:
        module = console_of(chassis)
        first = module.manifest()["technical_fields"]
        assert first == {"patterns": list(TECHNICAL_PATTERNS), "show": []}
        answer = module._config_edit_route(
            _post({"set": {"core.ui.show_fields": ["tickets/queue:id"]}})
        )
        assert answer["keys"][0]["key"] == "core.ui.show_fields"
        assert module.manifest()["technical_fields"]["show"] == ["tickets/queue:id"]
        assert module._manifest_route(IpcRequest("GET", "/api/v1/ui/manifest", {}))[
            "technical_fields"
        ]["patterns"] == list(TECHNICAL_PATTERNS)
    finally:
        chassis.shutdown()


class _Config:
    def __init__(self, value: Any) -> None:
        self.value = value

    def get(self, key: str, default: Any = None) -> Any:
        return self.value


def test_a_hand_edited_file_cannot_put_junk_in_front_of_the_browser() -> None:
    junk = ["tickets/queue:id", "tickets/queue:id", "nope", 7, "a/b:c d", "x" * 300, None]
    manifest = technical_fields.annotate({"modules": []}, _Config(junk))
    assert manifest["technical_fields"]["show"] == ["tickets/queue:id"]
    assert clean_show_fields("tickets/queue:id") == []  # a bare string is not a list
    many = [f"a/p:f{n}" for n in range(MAX_SHOW_FIELDS + 50)]
    assert len(clean_show_fields(many)) == MAX_SHOW_FIELDS


# -- saving core.ui.show_fields ----------------------------------------------------


def _plan(value: Any) -> Any:
    return plan_edits(declared_keys({}), sets={"core.ui.show_fields": value})


def test_valid_entries_are_saved_as_a_list() -> None:
    assert _plan(["tickets/queue:id", "loans/open:sha.256"]).sets["core.ui.show_fields"] == [
        "tickets/queue:id",
        "loans/open:sha.256",
    ]
    assert _plan("tickets/queue:id, loans/open:etag").sets["core.ui.show_fields"] == [
        "tickets/queue:id",
        "loans/open:etag",
    ]


@pytest.mark.parametrize(
    "value",
    [
        ["tickets/queue"],  # no field
        ["queue:id"],  # no area
        ["tickets/queue:id extra"],
        ["tickets/queue:*"],  # a name, never a pattern
        ["tickets/queue:" + "x" * 80],
        ["a/" + "b" * 200 + ":c"],
        [f"a/p:f{n}" for n in range(MAX_SHOW_FIELDS + 1)],
        [7],
        ["../x/y:z"],
    ],
)
def test_bad_entries_are_refused_with_the_key_named(value: Any) -> None:
    with pytest.raises(ConfigEditError) as caught:
        _plan(value)
    assert "core.ui.show_fields" in str(caught.value)


def test_only_an_admin_can_show_a_field_to_everyone(project_root: Path) -> None:
    chassis = ipc_chassis(project_root)
    chassis.initialize()
    try:
        route = next(r for r in console_of(chassis).ipc_routes() if r.path == CONFIG_EDIT_PATH)
        assert route.role == "admin"  # the daemon refuses an operator before the handler runs
        done = apply_edits(chassis, sets={"core.ui.show_fields": ["tickets/queue:id"]})
        assert done["keys"][0]["key"] == "core.ui.show_fields"
    finally:
        chassis.shutdown()


# -- the personal switch ------------------------------------------------------------


def test_the_personal_switch_is_validated_server_side(tmp_path: Path) -> None:
    store = PrefsStore(tmp_path / "ui")
    assert store.patch("ann", {"settings": {"technical": "shown"}})["settings"] == {
        "technical": "shown"
    }
    assert store.patch("ann", {"settings": {"technical": None}})["settings"] == {}
    for bad in ("always", "yes", "true"):
        with pytest.raises(PrefsError):
            validate_prefs({"settings": {"technical": bad}})


# -- row forms -----------------------------------------------------------------------


def _action(**extra: Any) -> tuple[dict[str, Any], list[str]]:
    table = {**TABLE, "actions": [{**TABLE["actions"][0], **extra}]}
    manifest = build_manifest([("tickets", {"panels": [table]})], known_commands=["tickets reply"])
    panels = manifest["modules"][0]["panels"] if manifest["modules"] else []
    action = panels[0]["actions"][0] if panels and panels[0].get("actions") else {}
    return action, [issue["message"] for issue in manifest["issues"]]


def test_a_row_action_can_open_a_form() -> None:
    action, issues = _action()
    assert action["form"] is True and action["args"] == {"ticket": "{id}"} and not issues
    plain, _ = _action(form=False)
    assert "form" not in plain


def test_form_must_be_a_bool_and_cannot_mix_with_secret() -> None:
    _, issues = _action(form="yes")
    assert any("form must be true or false" in text for text in issues)
    action, issues = _action(secret="password")
    assert not action and any("form or secret" in text for text in issues)


# -- the demo area and the shell --------------------------------------------------------


def test_the_demo_ticket_has_technical_values_and_a_form_action(tmp_path: Path) -> None:
    chassis = demo_chassis(tmp_path)
    chassis.initialize()
    chassis.start()
    try:
        from .test_ipc import http_call

        base = chassis.ipc.discovery.base_url()  # type: ignore[union-attr]
        token = chassis.ipc.discovery.token  # type: ignore[union-attr]
        _, answer = http_call(base, "/api/v1/tickets/ticket?id=t-2", token=token)
        ticket = answer["ticket"]  # type: ignore[index]
        assert re.fullmatch(r"[0-9a-f]{64}", ticket["checksum"])
        assert ticket["etag"].startswith('W/"') and ticket["revision"] == 2
        _, manifest = http_call(base, "/api/v1/ui/manifest", token=token)
        assert not manifest["issues"]  # type: ignore[index]
        entry = next(m for m in manifest["modules"] if m["module"] == "tickets")  # type: ignore[index]
        queue = next(p for p in entry["panels"] if p["id"] == "queue")
        assert queue["actions"][0]["form"] is True
        assert queue["detail"]["source"] == "/api/v1/tickets/ticket?id={id}"
        assert manifest["technical_fields"]["patterns"] == list(TECHNICAL_PATTERNS)  # type: ignore[index]
    finally:
        chassis.shutdown()
        chassis.signals.uninstall()


def test_the_shell_folds_by_the_manifests_patterns_in_one_place() -> None:
    page = (STATIC_DIR / "shell.html").read_text(encoding="utf-8")
    assert page.index('src="shell-detail.js"') < page.index('src="shell.js"')
    script = (STATIC_DIR / "shell-detail.js").read_text(encoding="utf-8")
    assert "innerHTML" not in script and "eval(" not in script
    assert "technical_fields" in script and "{32,}" in script
    assert "sha*" not in script and '"etag"' not in script  # the list is the manifest's, not a copy
    assert script.index("const isShown") < script.index("const isTechnical")  # show wins
    shell = (STATIC_DIR / "shell.js").read_text(encoding="utf-8")
    assert "K.technical" in shell and "K.rowForm" in shell
    assert "SECRET_NAME" in script and "isSecret(dest) || SECRET_NAME.test(dest)" in script
    assert "core.ui.show_fields" in script and "/api/v1/ui/config/edit" in shell + script


def test_the_words_are_in_every_catalogue() -> None:
    locales = STATIC_DIR.parent / "locales"
    words = (
        "Technical details ({count})",
        "Show to everyone",
        "Always show technical details",
        "Copy",
        "Copied",
        "{action}: {row}",
    )
    for path in [locales / "kdx-web.pot", *sorted(locales.glob("*/kdx-web.po"))]:
        text = path.read_text(encoding="utf-8")
        for word in words:
            assert f'msgid "{word}"' in text, (path.parent.name, word)
    slovak = (locales / "sk" / "kdx-web.po").read_text(encoding="utf-8")
    assert 'msgstr "Technické údaje ({count})"' in slovak


def test_the_docs_say_that_show_wins_and_name_the_key() -> None:
    for name in ("docs/AGENTS_GUIDE.md", "llms.txt"):
        assert CLAUSE in (ROOT / name).read_text(encoding="utf-8"), name
    reference = (ROOT / "docs" / "CLI_REFERENCE.md").read_text(encoding="utf-8")
    assert "core.ui.show_fields" in reference and "KDX_CORE__UI__SHOW_FIELDS" in reference
    guide = (ROOT / "docs" / "AGENTS_GUIDE.md").read_text(encoding="utf-8")
    assert "form = true" in guide and "Technical details" in guide
