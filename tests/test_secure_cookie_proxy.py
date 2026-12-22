"""Behind an https proxy every session cookie keeps Secure: sign-in, renewal, link and token.

The daemon itself speaks plain http to the proxy on the same machine. Only the declared
``core.ui.public_url`` (or the proxy's X-Forwarded-Proto) says the browser is on https, and
one decision, ``client_origin.request_secure``, reads it for every cookie the daemon sets.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from kdx_core.kernel.ipc import TOKEN_HEADER
from kdx_core.kernel.user_passwords import set_password
from kdx_core.modules.web_console.login_link import LOGIN_CODE_PATH, LOGIN_PATH
from kdx_core.modules.web_console.password_login import PASSWORD_LOGIN_PATH
from kdx_core.modules.web_console.token_session import SESSION_PATH

from .test_console_token import TOKEN, build, call
from .test_session_sliding import Clock

PASSWORD = "correct horse battery"
PUBLIC = "https://localhost"
VIA_PROXY = {"Host": "localhost"}
"""What a same-host proxy forwards to a loopback daemon: the public name, no forwarding header."""
FORWARDED = {"X-Forwarded-Proto": "https", "X-Forwarded-For": "198.51.100.7"}


@pytest.fixture
def proxied(project_root: Path):  # type: ignore[no-untyped-def]
    built = build(
        project_root,
        **{"core.ui.public_url": PUBLIC, "core.ipc.trusted_proxies": ["127.0.0.1"]},
    )
    assert built.ipc is not None and built.ipc.users is not None
    built.ipc.users.add("alice", "operator")
    set_password(built.ipc.users, "alice", PASSWORD)
    yield built
    built.shutdown()


def _secure(line: str) -> bool:
    return "Secure" in [part.strip() for part in line.split(";")]


def _sign_in(chassis: Any) -> str:
    body = {"name": "alice", "password": PASSWORD, "remember": True}
    status, _, response = call(chassis, "POST", PASSWORD_LOGIN_PATH, dict(VIA_PROXY), body)
    line = response.getheader("Set-Cookie") or ""
    assert status == 200 and _secure(line), line
    return line.split(";", 1)[0]


def test_a_renewed_password_session_keeps_secure_behind_an_https_proxy(
    proxied: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = Clock(monkeypatch)
    pair = _sign_in(proxied)
    clock.advance(2)  # renewal is due at most once a day
    status, who, response = call(proxied, "GET", "/api/v1/whoami", {"Cookie": pair, **VIA_PROXY})
    renewed = response.getheader("Set-Cookie") or ""
    assert status == 200 and who["name"] == "alice", "identify accepted the user's session"
    assert renewed and _secure(renewed), renewed
    assert "HttpOnly" in renewed


def test_a_renewed_session_keeps_secure_when_the_proxy_says_https(
    proxied: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = Clock(monkeypatch)
    pair = _sign_in(proxied)
    clock.advance(2)
    headers = {"Cookie": pair, **VIA_PROXY, **FORWARDED}  # the proxy's own word decides
    status, who, response = call(proxied, "GET", "/api/v1/whoami", headers)
    renewed = response.getheader("Set-Cookie") or ""
    assert status == 200 and who["name"] == "alice"
    assert renewed and _secure(renewed), renewed


def test_a_renewed_session_has_no_secure_flag_on_plain_http(
    project_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = build(project_root)
    try:
        assert built.ipc is not None and built.ipc.users is not None
        built.ipc.users.add("alice", "operator")
        set_password(built.ipc.users, "alice", PASSWORD)
        clock = Clock(monkeypatch)
        body = {"name": "alice", "password": PASSWORD, "remember": True}
        _, _, response = call(built, "POST", PASSWORD_LOGIN_PATH, {}, body)
        pair = (response.getheader("Set-Cookie") or "").split(";", 1)[0]
        clock.advance(2)
        renewed = call(built, "GET", "/api/v1/whoami", {"Cookie": pair})[2]
        line = renewed.getheader("Set-Cookie") or ""
        assert line and not _secure(line)
    finally:
        built.shutdown()


def test_the_token_cookie_is_secure_behind_an_https_proxy(proxied: Any) -> None:
    status, _, response = call(
        proxied, "POST", SESSION_PATH, {TOKEN_HEADER: TOKEN, **VIA_PROXY}, {}
    )
    assert status == 200 and _secure(response.getheader("Set-Cookie") or "")
    status, _, response = call(proxied, "DELETE", SESSION_PATH, dict(VIA_PROXY))
    assert status == 200 and _secure(response.getheader("Set-Cookie") or "")


def test_the_link_cookie_is_secure_behind_an_https_proxy(proxied: Any) -> None:
    status, made, _ = call(proxied, "POST", LOGIN_CODE_PATH, {TOKEN_HEADER: TOKEN}, {})
    assert status == 200, made
    status, _, response = call(proxied, "POST", LOGIN_PATH, dict(VIA_PROXY), {"code": made["code"]})
    assert status == 200 and _secure(response.getheader("Set-Cookie") or "")


def test_a_forwarded_proto_from_a_peer_nobody_trusts_never_makes_a_cookie_secure(
    project_root: Path,
) -> None:
    built = build(project_root)
    try:
        headers = {TOKEN_HEADER: TOKEN, "X-Forwarded-Proto": "https"}
        status, _, response = call(built, "POST", SESSION_PATH, headers, {})
        assert status == 200 and not _secure(response.getheader("Set-Cookie") or "")
    finally:
        built.shutdown()
