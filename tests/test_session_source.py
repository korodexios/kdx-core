"""A console session counts only as the HttpOnly cookie, never as a presented token.

Otherwise anyone holding a session value (every local server on the host receives the
cookie) could send it as 'X-Kdx-Token' and mint a fresh session from it, again and again,
so a 'core.ipc.ui_token_ttl' ceiling would never end a session.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from kdx_core.modules.web_console.token_session import SESSION_PATH

from .test_console_token import TOKEN, build, call


@pytest.fixture
def chassis(project_root: Path):  # type: ignore[no-untyped-def]
    built = build(
        project_root,
        **{
            "core.ipc.ui_token_cookie": True,
            "core.ipc.ui_token_store": "ttl",
            "core.ipc.ui_token_ttl": "1h",
        },
    )
    yield built
    built.shutdown()


def _session_value(chassis: Any) -> tuple[str, str]:
    status, _, response = call(chassis, "POST", SESSION_PATH, {"X-Kdx-Token": TOKEN}, None)
    assert status == 200
    pair = (response.getheader("Set-Cookie") or "").split(";", 1)[0]
    return pair, pair.partition("=")[2]


def test_the_cookie_itself_still_signs_in(chassis: Any) -> None:
    pair, _ = _session_value(chassis)
    assert call(chassis, "GET", "/api/v1/status", {"Cookie": pair})[0] == 200


@pytest.mark.parametrize("header", ["X-Kdx-Token", "Authorization"])
def test_a_session_value_is_not_a_token(chassis: Any, header: str) -> None:
    _, value = _session_value(chassis)
    sent = {header: value if header == "X-Kdx-Token" else f"Bearer {value}"}
    assert call(chassis, "GET", "/api/v1/status", sent)[0] == 401


def test_a_session_cannot_mint_a_new_session(chassis: Any) -> None:
    _, value = _session_value(chassis)
    status, _, response = call(chassis, "POST", SESSION_PATH, {"X-Kdx-Token": value}, None)
    assert status == 401
    assert not response.getheader("Set-Cookie")
