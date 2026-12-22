"""Hardening phase 4: the console's session cookie holds no token, expires on the server,
is named after the daemon's port, and is Secure over TLS."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest

from kdx_core.kernel import ui_session
from kdx_core.kernel.users import UserStore
from kdx_core.modules.web_console.token_session import SESSION_PATH

from .test_console_token import TOKEN, build, call


def _sign_in(chassis: Any, token: str = TOKEN, **body: Any) -> tuple[str, str]:
    status, _, response = call(chassis, "POST", SESSION_PATH, {"X-Kdx-Token": token}, body or None)
    assert status == 200
    cookie = response.getheader("Set-Cookie") or ""
    return cookie, cookie.split(";", 1)[0]


@pytest.fixture
def chassis(project_root: Path):  # type: ignore[no-untyped-def]
    built = build(project_root, **{"core.ipc.ui_token_cookie": True})
    yield built
    built.shutdown()


def test_the_cookie_holds_no_token_and_is_named_after_the_port(chassis) -> None:  # type: ignore[no-untyped-def]
    cookie, pair = _sign_in(chassis)
    port = chassis.ipc.discovery.port
    name, _, value = pair.partition("=")
    assert name == f"kdx_session_{port}"
    assert TOKEN not in cookie, "the admin token itself went into a cookie every local port sees"
    assert call(chassis, "GET", "/api/v1/status", {"Cookie": pair})[0] == 200
    # the raw token in the cookie (the 0.9.7 form) is no longer a session
    raw = f"kdx_session_{port}={TOKEN}"
    assert call(chassis, "GET", "/api/v1/status", {"Cookie": raw})[0] == 401
    # another daemon's cookie (another port's name) is not read
    assert call(chassis, "GET", "/api/v1/status", {"Cookie": f"kdx_session_1={value}"})[0] == 401
    assert "Secure" not in cookie


def test_a_session_expires_on_the_server(chassis, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    _, pair = _sign_in(chassis)
    real = time.time
    monkeypatch.setattr(ui_session.time, "time", lambda: real() + 500 * 86400)
    assert call(chassis, "GET", "/api/v1/status", {"Cookie": pair})[0] == 401


def test_rotating_a_users_token_ends_their_sessions(chassis) -> None:  # type: ignore[no-untyped-def]
    store: UserStore = chassis.ipc.users
    token = store.add("alice", "operator")
    _, pair = _sign_in(chassis, token)
    status, data, _ = call(chassis, "GET", "/api/v1/whoami", {"Cookie": pair})
    assert status == 200 and data["name"] == "alice"
    store.rotate("alice")
    assert call(chassis, "GET", "/api/v1/status", {"Cookie": pair})[0] == 401


def test_a_forged_or_altered_session_is_refused(chassis) -> None:  # type: ignore[no-untyped-def]
    _, pair = _sign_in(chassis)
    name, _, value = pair.partition("=")
    parts = value.split(".")
    for altered in (
        ".".join([*parts[:-1], "0" * len(parts[-1])]),  # wrong signature
        ".".join([parts[0], "alice", *parts[2:]]),  # another name, same signature
        ".".join([parts[0], parts[1], "9999999999", *parts[3:]]),  # a later expiry
        "garbage",
    ):
        assert call(chassis, "GET", "/api/v1/status", {"Cookie": f"{name}={altered}"})[0] == 401


def test_the_cookie_is_secure_over_tls() -> None:
    line = ui_session.cookie_line("kdx_session_1", "v", 60, secure=True)
    assert "Secure" in line and "HttpOnly" in line and "SameSite=Lax" in line
    assert "Secure" not in ui_session.cookie_line("kdx_session_1", "v", 60, secure=False)
