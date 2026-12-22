"""The first account in the browser: who may create it, with which code, exactly once."""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from kdx_core.kernel.chassis import Chassis
from kdx_core.kernel.ipc import IpcRequest
from kdx_core.kernel.user_names import AdminExists, UsersDamaged
from kdx_core.kernel.user_passwords import check_password, has_admin
from kdx_core.kernel.users import Caller
from kdx_core.modules.web_console.first_account import (
    SETUP_CODE_PATH,
    SETUP_PATH,
    SetupCode,
    _code_route,
)
from kdx_core.modules.web_console.password_login import SIGN_IN_INFO_PATH

from .test_console_token import TOKEN, build, call
from .test_login_link import _kdx

PASSWORD = "correct horse battery"
FAR = {"X-Forwarded-For": "203.0.113.9"}
OWNER = {"X-Kdx-Token": TOKEN}


@pytest.fixture
def chassis(project_root: Path) -> Iterator[Chassis]:
    built = build(project_root)
    yield built
    built.shutdown()


def _setup(chassis: Chassis, headers: Any = None, **body: Any) -> Any:
    fields = {"name": "ada", "password": PASSWORD, **body}
    return call(chassis, "POST", SETUP_PATH, headers or {}, fields)


def _code(chassis: Chassis) -> str:
    status, data, _ = call(chassis, "GET", SETUP_CODE_PATH, OWNER)
    assert status == 200, data
    return str(data["code"])


def _wrong(chassis: Chassis) -> str:
    """Return a well-formed code that is not the daemon's."""
    return "000000" if _code(chassis) != "000000" else "111111"


def test_a_local_request_needs_no_code_and_makes_an_admin(chassis: Chassis) -> None:
    status, data, response = _setup(chassis)
    assert status == 201 and data["user"] == "ada" and data["role"] == "admin"
    assert response.getheader("Set-Cookie", "").startswith("kdx_session_")
    users = chassis.ipc.users
    assert users.get("ada").role == "admin" and check_password(users, "ada", PASSWORD)
    assert users.authenticate(data["token"]).name == "ada"
    who = call(chassis, "GET", "/api/v1/whoami", {"X-Kdx-Token": data["token"]})
    assert who[1]["name"] == "ada"
    pair = response.getheader("Set-Cookie", "").split(";", 1)[0]
    assert call(chassis, "GET", "/api/v1/whoami", {"Cookie": pair})[1]["name"] == "ada"


def test_a_remote_request_needs_the_code(chassis: Chassis) -> None:
    assert _setup(chassis, FAR)[0] == 403
    assert _setup(chassis, FAR, code=_wrong(chassis))[0] == 403
    assert not has_admin(chassis.ipc.users)
    code = _code(chassis)
    assert re.fullmatch(r"\d{6}", code)
    spaced = f"{code[:3]} {code[3:]}"
    status, data, _ = _setup(chassis, FAR, code=spaced)
    assert status == 201 and data["role"] == "admin"


def test_a_second_setup_is_refused_with_409(chassis: Chassis) -> None:
    assert _setup(chassis)[0] == 201
    status, data, _ = _setup(chassis, name="eve")
    assert status == 409 and "already done" in data["error"]
    assert chassis.ipc.users.get("eve") is None


def test_two_threads_make_exactly_one_admin(chassis: Chassis) -> None:
    answers: list[int] = []
    gate = threading.Barrier(2)

    def go(name: str) -> None:
        gate.wait()
        answers.append(_setup(chassis, name=name)[0])

    threads = [threading.Thread(target=go, args=(n,)) for n in ("ada", "bea")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(answers) == [201, 409]
    assert [u.role for u in chassis.ipc.users.users()] == ["admin"]


def test_behind_a_same_host_proxy_the_code_is_required(chassis: Chassis) -> None:
    assert _setup(chassis, FAR)[0] == 403
    assert _setup(chassis, FAR, code=_code(chassis))[0] == 201


def test_a_proxy_that_forwards_nothing_still_needs_the_code(project_root: Path) -> None:
    """Peer 127.0.0.1, Host 127.0.0.1, no forwarding header: only the declared public URL tells."""
    built = build(project_root, **{"core.ui.public_url": "https://console.example.org"})
    try:
        assert _setup(built)[0] == 403
        code = call(built, "GET", SETUP_CODE_PATH, OWNER)
        assert code[0] == 200 and code[1]["needed"], "the owner on the machine still reads it"
        assert _setup(built, code=code[1]["code"])[0] == 201
    finally:
        built.shutdown()


def test_a_declared_proxy_makes_every_request_remote(project_root: Path) -> None:
    built = build(project_root, **{"core.ipc.trusted_proxies": ["127.0.0.1"]})
    try:
        assert _setup(built)[0] == 403
        info = call(built, "GET", SIGN_IN_INFO_PATH)[1]
        assert info["setup_needed"] and info["setup_needs_code"]
    finally:
        built.shutdown()


def test_without_the_code_switch_nobody_needs_one(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    built = build(project_root, **{"core.ui.setup_code": False, "core.ipc.host": "0.0.0.0"})
    try:
        out = capsys.readouterr().err
        line = out.split("first account", 1)[1].split("\n", 1)[0]
        assert "[!]" in out and "whoever opens the page first" in out and "code" not in line
        info = call(built, "GET", SIGN_IN_INFO_PATH, FAR)[1]
        assert info["setup_needed"] and info["setup_needs_code"] is False
        assert _setup(built, FAR)[0] == 201
    finally:
        built.shutdown()


def test_start_up_prints_the_code_but_never_logs_it(
    project_root: Path, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")
    built = build(project_root)
    try:
        out = capsys.readouterr().err
        match = re.search(r"first account: open (\S+) .* code (\d{3}) (\d{3})", out)
        assert match, out
        assert _code(built) == match.group(2) + match.group(3)
        assert "[!]" not in out
        assert match.group(2) + match.group(3) not in caplog.text
        assert match.group(2) + " " + match.group(3) not in caplog.text
    finally:
        built.shutdown()


def test_no_start_up_line_when_an_admin_exists(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (project_root / "data").mkdir(exist_ok=True)
    built = build(project_root)
    built.ipc.users.add("boss", "admin")
    built.shutdown()
    capsys.readouterr()
    built = build(project_root)
    try:
        assert "first account" not in capsys.readouterr().err
    finally:
        built.shutdown()


def test_an_existing_token_only_admin_closes_setup(chassis: Chassis) -> None:
    chassis.ipc.users.add("boss", "admin")  # a token, no password
    info = call(chassis, "GET", SIGN_IN_INFO_PATH)[1]
    assert info["setup_needed"] is False and info["setup_needs_code"] is False
    assert _setup(chassis)[0] == 409


@pytest.mark.parametrize(
    ("body", "text"),
    [
        ({"password": "short"}, "at least"),
        ({"name": "Not A Name"}, "user name"),
        ({"name": "owner"}, "owner"),
    ],
)
def test_a_bad_name_or_weak_password_is_a_400(chassis: Chassis, body: Any, text: str) -> None:
    status, data, _ = _setup(chassis, **body)
    assert status == 400 and text in data["error"]
    assert not has_admin(chassis.ipc.users)


def test_the_body_must_be_json_text_fields_and_never_the_query(chassis: Chassis) -> None:
    assert _setup(chassis, password=123)[0] == 400
    assert call(chassis, "POST", SETUP_PATH + "?password=x", {}, {"name": "ada"})[0] == 400
    assert call(chassis, "POST", SETUP_PATH + "?code=123456", {}, {"name": "ada"})[0] == 400
    assert call(chassis, "POST", SETUP_PATH, {}, {"name": "ada", "password": ""})[0] == 400
    assert not has_admin(chassis.ipc.users)


def test_wrong_codes_wait_by_address_and_the_right_one_works_after(chassis: Chassis) -> None:
    for _ in range(6):
        assert _setup(chassis, FAR, code=_wrong(chassis))[0] == 403
    status, data, response = _setup(chassis, FAR, code=_code(chassis))
    assert status == 429 and data["retry_after"] > 0
    assert int(response.getheader("Retry-After") or 0) == data["retry_after"]
    assert not has_admin(chassis.ipc.users)


def test_the_secrets_are_not_audited_or_answered_twice(chassis: Chassis) -> None:
    status, data, _ = _setup(chassis, FAR, code=_wrong(chassis))
    assert status == 403 and PASSWORD not in str(data)
    audit = call(chassis, "GET", "/api/v1/ui/audit", OWNER)[1]
    assert PASSWORD not in str(audit) and _code(chassis) not in str(audit)


def test_strict_refuses_a_plain_http_setup_from_afar(project_root: Path) -> None:
    built = build(project_root, **{"core.security.level": "strict"})
    try:
        assert _setup(built, FAR)[0] == 403
        assert not has_admin(built.ipc.users)
    finally:
        built.shutdown()


def test_cookie_sessions_off_refuses_before_creating_anyone(project_root: Path) -> None:
    built = build(project_root, **{"core.ipc.ui_token_cookie": False})
    try:
        assert _setup(built)[0] == 403
        assert not has_admin(built.ipc.users)
    finally:
        built.shutdown()


def test_the_code_route_is_for_the_local_owner_token_only(chassis: Chassis) -> None:
    assert call(chassis, "GET", SETUP_CODE_PATH)[0] == 401
    status, data, _ = call(chassis, "GET", SETUP_CODE_PATH, OWNER)
    assert status == 200 and data["needed"] is True and re.fullmatch(r"\d{6}", data["code"])
    foreign = IpcRequest("GET", SETUP_CODE_PATH, {}, None, {}, Caller("owner", "admin", "shared"))
    context = chassis.registry.require("web_console").module.require_context()
    refused = _code_route(replace(foreign, peer="203.0.113.5"), context, SetupCode())
    assert refused[0] == 403, "a socket that is not loopback never gets the code"
    chassis.ipc.users.add("boss", "admin")
    admin_token = chassis.ipc.users.add("root", "admin")
    assert call(chassis, "GET", SETUP_CODE_PATH, {"X-Kdx-Token": admin_token})[0] == 403
    status, data, _ = call(chassis, "GET", SETUP_CODE_PATH, OWNER)
    assert status == 200 and data == {"code": "", "needed": False, "damaged": False}


def test_kdx_ui_setup_code_prints_the_code_or_says_none_is_needed(
    chassis: Chassis, project_root: Path
) -> None:
    done = _kdx(project_root, "ui", "setup-code")
    code = _code(chassis)
    assert done.returncode == 0, done.stdout + done.stderr
    assert f"{code[:3]} {code[3:]}" in done.stdout
    _setup(chassis)
    done = _kdx(project_root, "ui", "setup-code")
    assert done.returncode == 0 and "no setup needed" in done.stdout
    assert TOKEN not in done.stdout + done.stderr


def test_the_code_object_compares_digits_only() -> None:
    code = SetupCode()
    one = code.current()
    assert re.fullmatch(r"\d{6}", one) and code.current() == one
    assert code.matches(one) and code.matches(f" {one[:3]} {one[3:]} ")
    other = "000000" if one != "000000" else "111111"
    assert not code.matches(other) and not code.matches("")
    assert not code.matches(one + "0") and not code.matches(one[:5])
    assert not code.matches("١٢٣٤٥٦")  # other scripts' digits are no digits here
    assert not code.matches(one[:3] + "-" + one[3:])


def test_the_store_refuses_a_second_admin_when_asked(chassis: Chassis) -> None:
    users = chassis.ipc.users
    users.add("ada", "admin", PASSWORD, unless_admin=True)
    with pytest.raises(AdminExists):
        users.add("bea", "admin", PASSWORD, unless_admin=True)
    users.add("bea", "viewer")  # the guard is only for those who ask


def _module(chassis: Chassis) -> Any:
    return chassis.registry.require("web_console").module


def test_the_code_is_retired_by_a_setup_and_a_new_one_follows_a_reopening(
    chassis: Chassis,
) -> None:
    old = _code(chassis)
    assert _setup(chassis, FAR, code=old)[0] == 201
    chassis.ipc.users.remove("ada")  # the last admin is gone: setup is open again
    _module(chassis).sign_limiter.clear()
    _module(chassis).sign_limiter.clear()
    assert _setup(chassis, FAR, code=old)[0] == 403, "the code that made the account is spent"
    fresh = _code(chassis)
    assert fresh != old
    assert _setup(chassis, FAR, code=fresh)[0] == 201


def test_ten_wrong_codes_replace_the_code(chassis: Chassis) -> None:
    original = _code(chassis)
    for tries in range(10):
        _module(chassis).sign_limiter.clear()  # the limiter is a second line, not the only one
        assert _setup(chassis, FAR, code=_wrong(chassis))[0] == 403, tries
    _module(chassis).sign_limiter.clear()
    assert _setup(chassis, FAR, code=original)[0] == 403
    assert _setup(chassis, FAR, code=_code(chassis))[0] == 201


def test_the_code_object_replaces_itself_after_ten_wrong_tries() -> None:
    code = SetupCode()
    first = code.current()
    wrong = "000000" if first != "000000" else "111111"
    for _ in range(9):
        assert not code.matches(wrong)
    assert code.matches(first), "nine wrong tries leave it alone"
    for _ in range(10):
        code.matches(wrong)
    assert code.current() != first, "the tenth wrong try replaced it"
    code.retire()
    assert code.current() != "" and len(code.current()) == 6


def _damage(project_root: Path) -> Path:
    """Make the admin's record unreadable (no token hash) the way a bad edit could."""
    path = project_root / "data" / "users.json"
    document = json.loads(path.read_text())
    del document["users"][0]["token_sha256"]
    path.write_text(json.dumps(document))
    return path


def test_a_damaged_users_file_never_reopens_setup(project_root: Path) -> None:
    built = build(project_root)
    built.ipc.users.add("boss", "admin")
    path = _damage(project_root)
    before = path.read_text()
    try:
        info = call(built, "GET", SIGN_IN_INFO_PATH)[1]
        assert info["setup_needed"] is False
        status, data, _ = _setup(built)
        assert status == 503 and "users.json" in data["error"]
        assert path.read_text() == before, "nothing was written over the damaged file"
        assert call(built, "GET", SETUP_CODE_PATH, OWNER)[1] == {
            "code": "",
            "needed": False,
            "damaged": True,
        }
        done = _kdx(project_root, "ui", "setup-code")
        assert done.returncode == 1, done.stdout + done.stderr
        assert "users.json" in done.stdout and "an admin exists" not in done.stdout
        with pytest.raises(UsersDamaged):
            built.ipc.users.add("ada", "admin", PASSWORD, unless_admin=True)
    finally:
        built.shutdown()


def test_start_up_names_a_damaged_file_instead_of_offering_setup(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    built = build(project_root)
    built.ipc.users.add("boss", "admin")
    built.shutdown()
    _damage(project_root)
    capsys.readouterr()
    built = build(project_root)
    try:
        err = capsys.readouterr().err
        assert "users.json" in err and "first account: open" not in err
    finally:
        built.shutdown()


def test_a_viewer_does_not_close_setup_and_stays_as_it_was(chassis: Chassis) -> None:
    chassis.ipc.users.add("vera", "viewer")
    before = chassis.ipc.users.get("vera")
    assert call(chassis, "GET", SIGN_IN_INFO_PATH)[1]["setup_needed"] is True
    status, data, _ = _setup(chassis)
    assert status == 201 and data["role"] == "admin"
    assert chassis.ipc.users.get("vera") == before


def test_a_name_that_exists_is_a_400(chassis: Chassis) -> None:
    chassis.ipc.users.add("vera", "viewer")
    status, data, _ = _setup(chassis, name="vera")
    assert status == 400 and "already exists" in data["error"]
    assert chassis.ipc.users.get("vera").role == "viewer"


def test_kdx_ui_setup_code_works_under_a_declared_proxy(project_root: Path) -> None:
    built = build(project_root, **{"core.ui.public_url": "https://console.example.org"})
    try:
        done = _kdx(project_root, "ui", "setup-code")
        code = _code(built)
        assert done.returncode == 0, done.stdout + done.stderr
        assert f"{code[:3]} {code[3:]}" in done.stdout
    finally:
        built.shutdown()


def test_the_start_up_listener_is_withdrawn_at_stop(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    built = build(project_root)
    bus = built.bus
    built.shutdown()
    capsys.readouterr()
    bus.publish("core.ipc.started", {}, source="chassis")
    assert capsys.readouterr().err == ""
