"""Sign in with a name and a password: the info route, the cookie route, the gates."""

from __future__ import annotations

import logging
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from kdx_core.kernel.chassis import Chassis
from kdx_core.kernel.ipc import TOKEN_HEADER
from kdx_core.kernel.signin_limit import SignInLimiter
from kdx_core.kernel.user_passwords import set_password
from kdx_core.modules.web_console import password_login, sign_in_shared
from kdx_core.modules.web_console import sign_in_settings as sign_in_settings_module
from kdx_core.modules.web_console.login_link import LOGIN_CODE_PATH, LOGIN_PATH
from kdx_core.modules.web_console.password_login import (
    PASSWORD_LOGIN_PATH,
    SIGN_IN_INFO_PATH,
)
from kdx_core.modules.web_console.sign_in_settings import sign_in_settings
from kdx_core.modules.web_console.token_session import SESSION_PATH

from .test_console_token import TOKEN, build, call

QS = "hunter2-xyz"
PASSWORD = "correct horse battery"
QUOTED = PASSWORD.replace(" ", "%20")
WRONG = "not-the-password-xyz"


def _daemon(project_root: Path, **overrides: Any) -> Chassis:
    built = build(project_root, **overrides)
    assert built.ipc is not None and built.ipc.users is not None
    built.ipc.users.add("alice", "operator")
    set_password(built.ipc.users, "alice", PASSWORD)
    built.ipc.users.add("bob", "viewer")  # no password
    built.ipc.users.add("boss", "admin")
    return built


@pytest.fixture
def chassis(project_root: Path) -> Iterator[Chassis]:
    built = _daemon(project_root)
    yield built
    built.shutdown()


def _login(chassis: Chassis, name: str, password: str, headers: Any = None, **extra: Any) -> Any:
    body = {"name": name, "password": password, **extra}
    return call(chassis, "POST", PASSWORD_LOGIN_PATH, headers or {}, body)


def test_the_right_password_gives_a_cookie_whoami_accepts(chassis: Chassis) -> None:
    status, data, response = _login(chassis, "alice", PASSWORD, remember=True)
    assert status == 200 and data == {"authenticated": True, "user": "alice"}
    line = response.getheader("Set-Cookie") or ""
    assert "HttpOnly" in line and "Max-Age=" in line and "Secure" not in line
    pair = line.split(";", 1)[0]
    assert PASSWORD not in line
    status, who, _ = call(chassis, "GET", "/api/v1/whoami", {"Cookie": pair})
    assert status == 200 and who["name"] == "alice"


def test_without_remember_the_cookie_has_no_max_age(chassis: Chassis) -> None:
    status, _, response = _login(chassis, "alice", PASSWORD, remember=False)
    assert status == 200
    assert "Max-Age" not in (response.getheader("Set-Cookie") or "")


def test_unknown_wrong_and_passwordless_answer_alike(chassis: Chassis) -> None:
    answers = [
        _login(chassis, "alice", WRONG)[:2],
        _login(chassis, "nobody", WRONG)[:2],
        _login(chassis, "bob", WRONG)[:2],
    ]
    assert all(a == (401, {"error": "wrong name or password"}) for a in answers)


def test_after_six_wrong_tries_the_next_one_waits(chassis: Chassis) -> None:
    for _ in range(6):  # five are free; the sixth failure starts the wait
        assert _login(chassis, "alice", WRONG)[0] == 401
    status, data, response = _login(chassis, "alice", PASSWORD)
    assert status == 429 and data["retry_after"] > 0
    assert int(response.getheader("Retry-After") or 0) == data["retry_after"]


def test_strict_refuses_plain_http_from_afar(project_root: Path) -> None:
    built = _daemon(project_root, **{"core.security.level": "strict"})
    try:
        far = {"X-Forwarded-For": "203.0.113.9"}
        status, data, _ = _login(built, "alice", PASSWORD, far)
        assert status == 403 and "kdx tls init" in data["hint"]
        status, info, _ = call(built, "GET", SIGN_IN_INFO_PATH, far)
        assert info["strict_refuses_http"] is True and info["local"] is False
        assert _login(built, "alice", PASSWORD)[0] == 200, "loopback itself is fine"
    finally:
        built.shutdown()


def test_strict_accepts_https_through_a_trusted_proxy(project_root: Path) -> None:
    built = _daemon(
        project_root,
        **{"core.security.level": "strict", "core.ipc.trusted_proxies": ["127.0.0.1"]},
    )
    try:
        proxied = {"X-Forwarded-For": "203.0.113.9", "X-Forwarded-Proto": "https"}
        status, _, response = _login(built, "alice", PASSWORD, proxied)
        assert status == 200 and "Secure" in (response.getheader("Set-Cookie") or "")
        assert _login(built, "alice", PASSWORD)[0] == 403, "a declared proxy: nothing is local"
    finally:
        built.shutdown()


def test_the_info_route_holds_no_secret_and_no_names(chassis: Chassis) -> None:
    status, info, _ = call(chassis, "GET", SIGN_IN_INFO_PATH)
    assert status == 200
    assert info == {
        "methods": ["password", "link", "token"],
        "setup_needed": False,
        "setup_needs_code": False,
        "secure": False,
        "local": True,
        "public_url": "",
        "strict_refuses_http": False,
    }
    assert "alice" not in str(info) and TOKEN not in str(info)


def test_setup_is_needed_while_no_admin_exists(project_root: Path) -> None:
    built = build(project_root)
    try:
        _, info, _ = call(built, "GET", SIGN_IN_INFO_PATH)
        assert info["setup_needed"] is True and info["setup_needs_code"] is False
        _, far, _ = call(built, "GET", SIGN_IN_INFO_PATH, {"X-Forwarded-For": "203.0.113.9"})
        assert far["setup_needs_code"] is True
    finally:
        built.shutdown()


def test_sign_in_without_password_is_refused(project_root: Path) -> None:
    built = _daemon(project_root, **{"core.ui.sign_in": ["token"]})
    try:
        assert _login(built, "alice", PASSWORD)[0] == 403
        assert call(built, "POST", LOGIN_PATH, {}, {"code": "x"})[0] == 403
        assert call(built, "POST", LOGIN_CODE_PATH, {TOKEN_HEADER: TOKEN}, {})[0] == 403
        status, _, _ = call(built, "POST", SESSION_PATH, {TOKEN_HEADER: TOKEN}, {})
        assert status == 200
    finally:
        built.shutdown()


def test_without_token_the_token_cookie_is_refused_but_the_header_works(
    project_root: Path,
) -> None:
    built = _daemon(project_root, **{"core.ui.sign_in": ["password", "link"]})
    try:
        assert call(built, "POST", SESSION_PATH, {TOKEN_HEADER: TOKEN}, {})[0] == 403
        assert call(built, "GET", "/api/v1/status", {TOKEN_HEADER: TOKEN})[0] == 200
        assert _login(built, "alice", PASSWORD)[0] == 200
    finally:
        built.shutdown()


class Tap(logging.Handler):
    """Collect everything the daemon logs, fields included."""

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(f"{record.getMessage()} {record.__dict__}")


@pytest.fixture
def tap() -> Iterator[Tap]:
    handler = Tap()
    yield handler
    for name in ("kdx", "kdx.audit"):
        logging.getLogger(name).removeHandler(handler)


def attach(handler: Tap) -> None:
    """Listen to the daemon's own loggers; the chassis resets them while it is built."""
    for name in ("kdx", "kdx.audit"):
        logging.getLogger(name).addHandler(handler)


def test_the_password_reaches_no_log_no_audit_and_no_event(project_root: Path, tap: Tap) -> None:
    built = _daemon(project_root, **{"core.log.level": "DEBUG", "core.log.file_enabled": True})
    try:
        attach(tap)
        seen: list[Any] = []
        built.context.bus.subscribe("*", seen.append, name="t")
        _login(built, "alice", WRONG)
        _login(built, "alice", PASSWORD)
        status, _, _ = call(
            built, "POST", PASSWORD_LOGIN_PATH + "?password=" + QS + "&name=alice", {}, {}
        )
        assert status == 400
        built.context.logs.root_logger.handlers[0].flush()
        files = [p for p in Path(built.context.paths.root).rglob("*") if p.is_file()]
        text = "\n".join(tap.lines) + repr(seen)
        text += "".join(
            p.read_text(errors="ignore") for p in files if p.suffix in (".log", ".jsonl")
        )
        assert any("ipc" in line for line in tap.lines), "the tap sees the daemon's own log"
        assert WRONG not in text and PASSWORD not in text and QS not in text
        events = [e for e in seen if e.name == "ui.sign_in"]
        assert [e.payload["ok"] for e in events] == [False, True]
    finally:
        built.shutdown()


def test_the_password_is_read_from_the_body_only(chassis: Chassis) -> None:
    url = PASSWORD_LOGIN_PATH + "?name=alice&password=" + QUOTED
    assert call(chassis, "POST", url, {}, {})[0] == 400
    assert call(chassis, "POST", url, {}, {"name": "alice", "password": PASSWORD})[0] == 400
    assert (
        call(
            chassis,
            "POST",
            PASSWORD_LOGIN_PATH + "?name=x",
            {},
            {"name": "alice", "password": PASSWORD},
        )[0]
        == 200
    )
    assert call(chassis, "POST", PASSWORD_LOGIN_PATH, {}, ["alice", PASSWORD])[0] == 401


def test_remember_must_be_a_boolean(chassis: Chassis) -> None:
    for bad in ("yes", 1, None):
        assert _login(chassis, "alice", PASSWORD, remember=bad)[0] == 400


def test_unknown_names_are_recorded_as_a_question_mark(chassis: Chassis) -> None:
    seen: list[Any] = []
    chassis.context.bus.subscribe("*", seen.append, name="t")
    _login(chassis, "nobody-here", WRONG)
    _login(chassis, "alice", WRONG)
    assert [e.payload["user"] for e in seen if e.name == "ui.sign_in"] == ["?", "alice"]


def test_cookies_off_refuses_before_any_work(project_root: Path, monkeypatch: Any) -> None:
    built = _daemon(project_root, **{"core.ipc.ui_token_cookie": False})
    calls: list[int] = []
    monkeypatch.setattr(password_login, "check_password", lambda *a: calls.append(1))
    monkeypatch.setattr(SignInLimiter, "begin", lambda *a: calls.append(2))
    try:
        assert _login(built, "alice", PASSWORD)[0] == 403
        assert not calls
    finally:
        built.shutdown()


def test_parallel_wrong_tries_cannot_outrun_the_limiter(chassis: Chassis, monkeypatch: Any) -> None:
    real, verified = password_login.check_password, []

    def counting(*args: Any) -> Any:
        verified.append(1)
        return real(*args)

    monkeypatch.setattr(password_login, "check_password", counting)
    codes: list[int] = []
    gate = threading.Barrier(50)

    def attempt() -> None:
        gate.wait()
        codes.append(_login(chassis, "alice", WRONG)[0])

    threads = [threading.Thread(target=attempt) for _ in range(50)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(verified) <= 6 and codes.count(429) >= 44


def test_bad_settings_are_reported_once_each_through_the_daemon_log(
    project_root: Path, tap: Tap
) -> None:
    built = _daemon(
        project_root,
        **{
            "core.ipc.trusted_proxies": ["nonsense"],
            "core.ui.public_url": "ftp://x",
            "core.ui.sign_in": "bogus",
            "core.ui.setup_code": True,
        },
    )
    try:
        attach(tap)
        sign_in_settings_module._reported.clear()  # the start-up banner reported them first
        config = built.context.config
        for _ in range(2):
            settings = sign_in_settings(config, built.context.logs)
        assert settings.trusted == () and settings.public_url == "" and not settings.proxied
        assert settings.methods == ()
        for word in ("core.ipc.trusted_proxies:", "core.ui.public_url:", "core.ui.sign_in:"):
            assert sum(word in line for line in tap.lines) == 1, word
        assert any("applied: none" in line and "bogus" in line for line in tap.lines)
        assert _login(built, "alice", PASSWORD)[0] == 403
        assert call(built, "GET", "/api/v1/status", {TOKEN_HEADER: TOKEN})[0] == 200
        fixed = config.with_cli_overrides({"core.ipc.trusted_proxies": ["127.0.0.1"]})
        sign_in_settings(fixed, built.context.logs)
        broken = config.with_cli_overrides({"core.ipc.trusted_proxies": ["again-bad"]})
        sign_in_settings(broken, built.context.logs)
        assert sum("again-bad" in line for line in tap.lines) == 1
    finally:
        built.shutdown()


@pytest.mark.parametrize("value", [None, 5, "bogus", {"password": True}, 1.5])
def test_a_malformed_sign_in_allows_nothing(project_root: Path, tap: Tap, value: Any) -> None:
    built = _daemon(project_root)
    try:
        attach(tap)
        config = built.context.config.with_cli_overrides({"core.ui.sign_in": value})
        assert sign_in_settings(config, built.context.logs).methods == ()
        assert any("core.ui.sign_in" in line and "applied: none" in line for line in tap.lines)
    finally:
        built.shutdown()


def test_a_single_method_name_allows_just_that_method(project_root: Path) -> None:
    built = _daemon(project_root)
    try:
        config = built.context.config.with_cli_overrides({"core.ui.sign_in": " Password "})
        assert sign_in_settings(config, built.context.logs).methods == ("password",)
    finally:
        built.shutdown()


def test_a_non_list_trusted_proxies_is_reported_and_read_as_empty(
    project_root: Path, tap: Tap
) -> None:
    built = _daemon(project_root)
    try:
        attach(tap)
        config = built.context.config.with_cli_overrides({"core.ipc.trusted_proxies": "127.0.0.1"})
        for _ in range(2):
            assert sign_in_settings(config, built.context.logs).trusted == ()
        assert sum("core.ipc.trusted_proxies:" in line for line in tap.lines) == 1
    finally:
        built.shutdown()


def test_no_sign_in_is_recorded_when_no_session_could_be_issued(
    chassis: Chassis, monkeypatch: Any
) -> None:
    monkeypatch.setattr(sign_in_shared, "signing_key", lambda *a: "")
    seen: list[Any] = []
    chassis.context.bus.subscribe("*", seen.append, name="t")
    assert _login(chassis, "alice", PASSWORD)[0] == 403
    assert not [e for e in seen if e.name == "ui.sign_in"]
