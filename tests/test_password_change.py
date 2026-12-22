"""A signed-in person changes their own password: POST /api/v1/ui/password."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from kdx_core.kernel.chassis import Chassis
from kdx_core.kernel.ipc import TOKEN_HEADER
from kdx_core.kernel.user_passwords import check_password, set_password
from kdx_core.modules.web_console.password_change import PASSWORD_CHANGE_PATH
from kdx_core.modules.web_console.password_login import PASSWORD_LOGIN_PATH

from .test_console_token import TOKEN, build, call

OLD = "correct horse battery"
NEW = "another staple clip"


@pytest.fixture
def chassis(project_root: Path) -> Iterator[Chassis]:
    built = build(project_root)
    assert built.ipc is not None and built.ipc.users is not None
    built.ipc.users.add("alice", "viewer")
    set_password(built.ipc.users, "alice", OLD)
    yield built
    built.shutdown()


def _cookie(chassis: Chassis, password: str = OLD) -> str:
    status, _, response = call(
        chassis, "POST", PASSWORD_LOGIN_PATH, {}, {"name": "alice", "password": password}
    )
    assert status == 200
    return (response.getheader("Set-Cookie") or "").split(";", 1)[0]


def _change(chassis: Chassis, cookie: str, old: Any, new: Any, path: str = "") -> Any:
    return call(
        chassis, "POST", path or PASSWORD_CHANGE_PATH, {"Cookie": cookie}, {"old": old, "new": new}
    )


def test_a_change_ends_old_sessions_and_hands_the_browser_a_fresh_cookie(chassis: Chassis) -> None:
    before = _cookie(chassis)
    status, data, response = _change(chassis, before, OLD, NEW)
    assert status == 200 and data == {"changed": True}
    line = response.getheader("Set-Cookie") or ""
    assert "HttpOnly" in line and OLD not in line and NEW not in line
    fresh = line.split(";", 1)[0]
    assert call(chassis, "GET", "/api/v1/whoami", {"Cookie": before})[1]["name"] is None
    assert call(chassis, "GET", "/api/v1/ui/prefs", {"Cookie": before})[0] == 401
    status, who, _ = call(chassis, "GET", "/api/v1/whoami", {"Cookie": fresh})
    assert status == 200 and who["name"] == "alice"
    assert chassis.ipc is not None and chassis.ipc.users is not None
    assert check_password(chassis.ipc.users, "alice", NEW) is not None
    assert check_password(chassis.ipc.users, "alice", OLD) is None


def test_a_wrong_old_password_is_401_and_changes_nothing(chassis: Chassis) -> None:
    status, data, _ = _change(chassis, _cookie(chassis), "not the password", NEW)
    assert status == 401 and "NEW" not in str(data)
    assert chassis.ipc is not None and chassis.ipc.users is not None
    assert check_password(chassis.ipc.users, "alice", OLD) is not None


def test_wrong_old_passwords_count_in_the_limiter(chassis: Chassis) -> None:
    cookie = _cookie(chassis)
    for _ in range(6):
        assert _change(chassis, cookie, "not the password", NEW)[0] == 401
    status, data, response = _change(chassis, cookie, OLD, NEW)
    assert status == 429 and data["retry_after"] > 0
    assert int(response.getheader("Retry-After") or 0) == data["retry_after"]
    assert chassis.ipc is not None and chassis.ipc.users is not None
    assert check_password(chassis.ipc.users, "alice", OLD) is not None


def test_a_short_new_password_is_refused_naming_eight(chassis: Chassis) -> None:
    status, data, _ = _change(chassis, _cookie(chassis), OLD, "1234567")
    assert status == 400 and "8" in data["error"]
    assert chassis.ipc is not None and chassis.ipc.users is not None
    assert check_password(chassis.ipc.users, "alice", OLD) is not None


def test_the_shared_owner_token_has_no_password_to_change(chassis: Chassis) -> None:
    status, data, _ = call(
        chassis, "POST", PASSWORD_CHANGE_PATH, {TOKEN_HEADER: TOKEN}, {"old": OLD, "new": NEW}
    )
    assert status == 403 and "create a user" in data["error"]


def test_a_user_token_may_change_its_own_password(chassis: Chassis) -> None:
    assert chassis.ipc is not None and chassis.ipc.users is not None
    token = chassis.ipc.users.add("bob", "viewer")
    set_password(chassis.ipc.users, "bob", OLD)
    status, _, response = call(
        chassis, "POST", PASSWORD_CHANGE_PATH, {TOKEN_HEADER: token}, {"old": OLD, "new": NEW}
    )
    assert status == 200 and response.getheader("Set-Cookie") is None
    assert check_password(chassis.ipc.users, "bob", NEW) is not None


def test_malformed_bodies_and_query_secrets_are_refused(chassis: Chassis) -> None:
    cookie = _cookie(chassis)
    assert _change(chassis, cookie, 5, NEW)[0] == 400
    assert _change(chassis, cookie, OLD, None)[0] == 400
    assert (
        _change(
            chassis, cookie, OLD, NEW, PASSWORD_CHANGE_PATH + "?new=" + NEW.replace(" ", "%20")
        )[0]
        == 400
    )
    assert call(chassis, "POST", PASSWORD_CHANGE_PATH, {"Cookie": cookie}, [1])[0] == 400


def test_anonymous_callers_are_refused(chassis: Chassis) -> None:
    status, _, _ = call(chassis, "POST", PASSWORD_CHANGE_PATH, {}, {"old": OLD, "new": NEW})
    assert status == 401


def test_the_old_cookie_is_refused_on_a_viewer_route_after_a_change(chassis: Chassis) -> None:
    before = _cookie(chassis)
    assert call(chassis, "GET", "/api/v1/ui/prefs", {"Cookie": before})[0] == 200
    assert _change(chassis, before, OLD, NEW)[0] == 200
    assert call(chassis, "GET", "/api/v1/ui/prefs", {"Cookie": before})[0] == 401


def test_a_token_caller_gets_no_cookie_and_a_change_never_answers_an_error(
    project_root: Path,
) -> None:
    built = build(project_root, **{"core.ipc.ui_token_cookie": False})
    try:
        assert built.ipc is not None and built.ipc.users is not None
        token = built.ipc.users.add("bob", "viewer")
        set_password(built.ipc.users, "bob", OLD)
        status, data, response = call(
            built, "POST", PASSWORD_CHANGE_PATH, {TOKEN_HEADER: token}, {"old": OLD, "new": NEW}
        )
        assert status == 200 and data == {"changed": True}
        assert response.getheader("Set-Cookie") is None
        assert check_password(built.ipc.users, "bob", NEW) is not None
    finally:
        built.shutdown()


def test_a_token_caller_gets_no_cookie_even_with_cookie_sessions_on(chassis: Chassis) -> None:
    assert chassis.ipc is not None and chassis.ipc.users is not None
    token = chassis.ipc.users.add("bob", "viewer")
    set_password(chassis.ipc.users, "bob", OLD)
    status, data, response = call(
        chassis, "POST", PASSWORD_CHANGE_PATH, {TOKEN_HEADER: token}, {"old": OLD, "new": NEW}
    )
    assert status == 200 and data == {"changed": True}
    assert response.getheader("Set-Cookie") is None


def test_the_fresh_cookie_keeps_the_persistence_of_the_session_it_replaces(
    chassis: Chassis,
) -> None:
    for remember in (True, False):
        status, _, response = call(
            chassis,
            "POST",
            PASSWORD_LOGIN_PATH,
            {},
            {"name": "alice", "password": OLD, "remember": remember},
        )
        assert status == 200
        before = (response.getheader("Set-Cookie") or "").split(";", 1)[0]
        status, _, response = _change(chassis, before, OLD, OLD)
        assert status == 200
        assert ("Max-Age=" in (response.getheader("Set-Cookie") or "")) is remember


def test_a_sign_in_that_verified_the_old_password_cannot_mint_under_the_new_one(
    chassis: Chassis, monkeypatch: pytest.MonkeyPatch
) -> None:
    from kdx_core.modules.web_console import password_login

    real = password_login.check_password

    def racing(store: Any, name: str, password: str) -> Any:
        found = real(store, name, password)
        set_password(store, name, NEW)  # the change lands between verify and mint
        return found

    monkeypatch.setattr(password_login, "check_password", racing)
    status, _, response = call(
        chassis, "POST", PASSWORD_LOGIN_PATH, {}, {"name": "alice", "password": OLD}
    )
    assert status == 401 and response.getheader("Set-Cookie") is None
