"""What a credential opened ends with it: sessions, sign-in codes, sockets, jobs, preferences."""

from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from kdx_core.kernel.chassis import Chassis
from kdx_core.kernel.user_passwords import set_password
from kdx_core.kernel.users import UserStore

from .test_console_role import Socket, add_shop, fetch, port_of, rpc, until
from .test_console_token import build

PASSWORD = "violet-harbour-77"


@pytest.fixture
def chassis(project_root: Path) -> Iterator[Chassis]:
    add_shop(project_root)
    built = build(project_root, **{"core.modules.extra_paths": [str(project_root / "modules")]})
    yield built
    built.shutdown()


def people(chassis: Chassis) -> UserStore:
    assert isinstance(chassis.users, UserStore)
    return chassis.users


def who(chassis: Chassis, cookie: str) -> Any:
    answer = fetch(port_of(chassis), "GET", "/api/v1/whoami", "", None, {"Cookie": cookie})
    return answer[1].get("name")


def session_of(chassis: Chassis, token: str) -> tuple[int, str]:
    status, _, headers = fetch(port_of(chassis), "POST", "/api/v1/ui/session", token, {})
    return status, str(headers.get("Set-Cookie", "")).split(";")[0]


def code_of(chassis: Chassis, token: str, **body: str) -> tuple[int, Any]:
    status, data, _ = fetch(port_of(chassis), "POST", "/api/v1/ui/login-code", token, body)
    return status, data.get("code")


def redeem(chassis: Chassis, code: Any) -> int:
    return fetch(port_of(chassis), "POST", "/api/v1/ui/login", "", {"code": code})[0]


def closes(socket: Socket) -> bool:
    """Send one message: a socket whose caller lost their way in ends instead of answering."""
    before = len(socket.replies)
    socket.send({"type": "ping"})
    assert until(lambda: socket.ended.is_set() or len(socket.replies) > before)
    return socket.ended.is_set()


def end_grace(users: UserStore, name: str) -> None:
    users.update(name, old_until=time.time() - 1)


def test_a_session_of_a_rotated_out_token_ends_with_its_grace(chassis: Chassis) -> None:
    users = people(chassis)
    old = users.add("ana", "operator")
    new = users.rotate("ana", 3600)
    status, cookie = session_of(chassis, old)
    assert status == 200 and who(chassis, cookie) == "ana"
    _, lasting = session_of(chassis, new)
    end_grace(users, "ana")
    assert who(chassis, cookie) is None
    assert who(chassis, lasting) == "ana"


def test_a_session_of_a_rotated_out_token_is_never_extended(chassis: Chassis) -> None:
    from kdx_core.kernel import ui_session

    users = people(chassis)
    users.add("ana", "operator")
    users.rotate("ana", 3600)
    limits = (30 * 86400, 0, 30)
    long_ago = int(time.time()) - 5 * 86400
    ends = long_ago + 30 * 86400
    for key, renews in (
        (ui_session.grace_key("ana", users, limits), False),
        (ui_session.signing_key("ana", "", users, limits), True),
    ):
        value = ui_session._value(key, "ana", long_ago, ends, 30 * 86400)
        assert ui_session.caller_for(value, "", users) is not None
        assert (ui_session.renewed(value, "", users, limits) is not None) is renews


def test_a_rotated_out_token_makes_no_sign_in_link(chassis: Chassis) -> None:
    users = people(chassis)
    old = users.add("ana", "admin")
    new = users.rotate("ana", 3600)
    assert code_of(chassis, old)[0] == 403
    assert code_of(chassis, new)[0] == 200


@pytest.mark.parametrize("change", ["rotate", "password", "again"])
def test_a_sign_in_code_ends_with_the_credentials_it_was_made_for(
    chassis: Chassis, change: str
) -> None:
    users = people(chassis)
    boss = users.add("boss", "admin")
    users.add("ana", "viewer", PASSWORD)
    status, code = code_of(chassis, boss, user="ana")
    assert status == 200
    if change == "rotate":
        users.rotate("ana")
    elif change == "password":
        set_password(users, "ana", "another-harbour-78")
    else:
        users.remove("ana")
        users.add("ana", "admin", PASSWORD)
    assert redeem(chassis, code) == 401
    assert redeem(chassis, code_of(chassis, boss, user="ana")[1]) == 200


@pytest.mark.parametrize("change", ["rotate", "demote", "remove"])
def test_a_sign_in_code_for_another_ends_with_the_admin_who_made_it(
    chassis: Chassis, change: str
) -> None:
    users = people(chassis)
    users.add("chief", "admin")
    boss = users.add("boss", "admin")
    users.add("ana", "viewer", PASSWORD)
    status, code = code_of(chassis, boss, user="ana")
    assert status == 200
    if change == "rotate":
        users.rotate("boss")
    elif change == "demote":
        users.update("boss", role="viewer")
    else:
        users.remove("boss")
    assert redeem(chassis, code) == 401


def test_an_open_socket_of_a_session_ends_with_the_password(chassis: Chassis) -> None:
    users = people(chassis)
    token = users.add("ana", "operator", PASSWORD)
    _, cookie = session_of(chassis, token)
    port = port_of(chassis)
    by_session, by_token = Socket(port, "", cookie), Socket(port, token)
    assert until(lambda: len(by_session.replies) > 1 and len(by_token.replies) > 1)
    set_password(users, "ana", "another-harbour-78")
    assert closes(by_session)
    assert not closes(by_token)  # the token still is good: a machine keeps its socket


def test_an_open_socket_of_a_rotated_out_token_ends_with_its_grace(chassis: Chassis) -> None:
    users = people(chassis)
    old = users.add("ana", "operator")
    users.rotate("ana", 3600)
    socket = Socket(port_of(chassis), old)
    assert until(lambda: len(socket.replies) > 1)
    assert not closes(socket)
    end_grace(users, "ana")
    assert closes(socket)


def test_a_new_person_of_an_old_name_inherits_nothing(chassis: Chassis) -> None:
    users, port = people(chassis), port_of(chassis)
    first = users.add("ana", "operator")
    job = rpc(chassis, first, "shop", background=True)[1]["job"]["id"]
    path = f"/api/v1/jobs?id={job}"
    assert fetch(port, "GET", path, first)[0] == 200
    fetch(port, "PATCH", "/api/v1/ui/prefs", first, {"settings": {"theme": "light"}})
    assert fetch(port, "GET", path, users.rotate("ana"))[0] == 200
    users.remove("ana")
    second = users.add("ana", "viewer")
    assert fetch(port, "GET", path, second)[0] == 404
    assert fetch(port, "GET", "/api/v1/ui/prefs", second)[1]["settings"] == {}
