"""Loose ends of 0.11.0 around the sign-in settings, saved form values and the key files.

M3: a public_url without trusted_proxies is said at start-up, not only by 'kdx doctor'.
T10: a public_url with a query or a fragment is refused. M10: saved form values and defaults
drop names that look like secrets. M9: the owner key and the session key ring are described as
what they are, owner-only (0600) files, not as sealed ones.
"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from korodexios_core.kernel import owner_secret, session_keys
from korodexios_core.kernel.client_origin import clean_public_url
from korodexios_core.kernel.ui_prefs import PrefsStore, validate_prefs
from korodexios_core.kernel.users import UserStore
from korodexios_core.modules.web_console.first_account import announce_proxy

from .test_console_token import build

DOCS = Path(__file__).resolve().parents[1] / "docs"


@pytest.mark.parametrize(
    "value",
    ["https://console.example/?next=/ui", "https://console.example/#top", "http://h.example?x"],
)
def test_a_public_url_with_a_query_or_fragment_is_refused(value: str) -> None:
    with pytest.raises(ValueError, match="query or fragment"):
        clean_public_url(value)


def test_a_plain_public_url_still_passes() -> None:
    assert clean_public_url(" https://console.example/base/ ") == "https://console.example/base"
    assert clean_public_url("") == ""


def test_start_up_warns_when_every_visitor_would_share_the_proxy_address(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    built = build(project_root, **{"core.ui.public_url": "https://console.example"})
    try:
        err = capsys.readouterr().err
        assert "core.ipc.trusted_proxies is empty" in err
        assert "kdx config set core.ipc.trusted_proxies 127.0.0.1" in err
    finally:
        built.shutdown()


def test_no_start_up_warning_once_the_proxy_is_trusted(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    built = build(
        project_root,
        **{
            "core.ui.public_url": "https://console.example",
            "core.ipc.trusted_proxies": ["127.0.0.1"],
        },
    )
    try:
        assert "trusted_proxies is empty" not in capsys.readouterr().err
    finally:
        built.shutdown()


def test_no_start_up_warning_for_a_public_url_that_is_refused(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    built = build(project_root, **{"core.ui.public_url": "https://console.example/?next=/ui"})
    try:
        assert "trusted_proxies is empty" not in capsys.readouterr().err
    finally:
        built.shutdown()


class _Logs:
    def __init__(self) -> None:
        self.said: list[str] = []

    def get(self, _name: str) -> Any:
        return SimpleNamespace(warning=self.said.append)


def _context(host: str) -> Any:
    values = {"core.ui.public_url": "https://console.example", "core.ipc.host": host}
    config = SimpleNamespace(
        get=lambda key, default=None: values.get(key, default),
        get_str=lambda key, default="": str(values.get(key, default)),
    )
    return SimpleNamespace(config=config, logs=_Logs())


@pytest.mark.parametrize(
    ("host", "warned"),
    [
        ("127.0.0.1", True),
        ("::1", True),
        ("localhost", True),
        ("0.0.0.0", False),
        ("192.0.2.10", False),
        ("::", False),
        ("console.example", False),
    ],
)
def test_the_start_up_warning_needs_a_daemon_bound_to_loopback(
    capsys: pytest.CaptureFixture[str], host: str, warned: bool
) -> None:
    context = _context(host)
    announce_proxy(context)
    err = capsys.readouterr().err
    assert ("trusted_proxies is empty" in err) is warned, (host, err)
    assert bool(context.logs.said) is warned


def test_saved_form_values_and_defaults_drop_secret_looking_names() -> None:
    clean = validate_prefs(
        {
            "values": {"tickets.add": {"title": "Printer", "password": "x1", "api_key": "k"}},
            "defaults": {"tickets.add": {"token": "t", "queue": "front"}},
        }
    )
    assert clean["values"] == {"tickets.add": {"title": "Printer"}}
    assert clean["defaults"] == {"tickets.add": {"queue": "front"}}
    only_secret = validate_prefs({"values": {"ui.users.add": {"password": "x"}}})
    assert only_secret["values"] == {}, "a form left with nothing is not kept"


def test_prefs_saved_earlier_with_a_password_are_cleaned_when_read(tmp_path: Path) -> None:
    store = PrefsStore(tmp_path / "ui")
    store.replace("ann", {"values": {"tickets.add": {"title": "Printer"}}})
    path = store.path_for("ann")
    data = json.loads(path.read_text(encoding="utf-8"))
    data["values"]["ui.users.add"] = {"name": "ann", "password": "kept-by-an-old-shell"}
    path.write_text(json.dumps(data), encoding="utf-8")
    assert store.load("ann")["values"] == {
        "tickets.add": {"title": "Printer"},
        "ui.users.add": {"name": "ann"},
    }


def test_the_key_files_are_described_as_owner_only_files(tmp_path: Path) -> None:
    for text in (owner_secret.__doc__ or "", session_keys.__doc__ or ""):
        assert "sealed like" not in text
        assert "0600" in text
    assert "sealed at rest" not in (session_keys.use_io.__doc__ or "")
    security = (DOCS / "SECURITY.md").read_text(encoding="utf-8")
    assert "plain owner-only (0600) files, not encrypted" in security
    store = UserStore(tmp_path / "users.json")
    owner_secret.owner_secret(store)
    key = tmp_path / owner_secret.OWNER_FILE
    assert key.is_file()
    if os.name == "posix":
        assert stat.S_IMODE(key.stat().st_mode) == 0o600
