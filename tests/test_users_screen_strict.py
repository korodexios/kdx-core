"""At the strict level the Users screen sends no password over plain http, like sign-in.

A password typed into the Users screen travels in the body of ``POST /api/v1/rpc``. From
another device over plain http, ``core.security.level: strict`` refuses it the way it refuses
a password sign-in; this machine, https, and the commands that carry no password still work.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from kdx_core.kernel.chassis import Chassis
from kdx_core.kernel.ipc import TOKEN_HEADER
from kdx_core.kernel.user_passwords import check_password

from .test_console_token import build, call

SECRET = "tangerine-mountain-91"
FAR = {"X-Forwarded-For": "203.0.113.9"}
FAR_HTTPS = {**FAR, "X-Forwarded-Proto": "https"}
BEHIND_PROXY = {"core.security.level": "strict", "core.ipc.trusted_proxies": ["127.0.0.1"]}


def _boss(chassis: Chassis) -> dict[str, str]:
    assert chassis.ipc is not None and chassis.ipc.users is not None
    chassis.ipc.users.add("eve", "viewer")
    return {TOKEN_HEADER: chassis.ipc.users.add("boss", "admin")}


def _run(
    chassis: Chassis, headers: dict[str, str], command: str, argv: list[str], **named: Any
) -> Any:
    body = {"command": command, "args": {"argv": argv, **named}}
    status, data, _ = call(chassis, "POST", "/api/v1/rpc", headers, body)
    assert status == 200, data
    return data["result"]["exit_code"], json.dumps(data)


def test_strict_refuses_a_password_from_afar_over_plain_http(project_root: Path) -> None:
    built = build(project_root, **BEHIND_PROXY)
    try:
        boss = {**_boss(built), **FAR}
        code, text = _run(built, boss, "ui users add", ["anna"], password=SECRET)
        assert code != 0 and "https" in text and SECRET not in text
        assert built.ipc.users.get("anna") is None  # type: ignore[union-attr]
        code, text = _run(built, boss, "ui users passwd", ["eve"], password=SECRET)
        assert code != 0 and "https" in text
        assert check_password(built.ipc.users, "eve", SECRET) is None  # type: ignore[union-attr]
        code, _ = _run(built, boss, "ui users role", ["eve", "operator"])
        assert code == 0, "a change without a password is not about the wire"
    finally:
        built.shutdown()


def test_strict_lets_a_password_through_over_https(project_root: Path) -> None:
    built = build(project_root, **BEHIND_PROXY)
    try:
        boss = {**_boss(built), **FAR_HTTPS}
        code, text = _run(built, boss, "ui users add", ["anna"], password=SECRET)
        assert code == 0, text
        assert check_password(built.ipc.users, "anna", SECRET) is not None  # type: ignore[union-attr]
    finally:
        built.shutdown()


def test_strict_lets_this_machine_send_a_password(project_root: Path) -> None:
    built = build(project_root, **{"core.security.level": "strict"})
    try:
        code, text = _run(built, _boss(built), "ui users add", ["anna"], password=SECRET)
        assert code == 0, text
    finally:
        built.shutdown()


def test_the_standard_level_keeps_the_warning_only(project_root: Path) -> None:
    built = build(project_root, **{"core.ipc.trusted_proxies": ["127.0.0.1"]})
    try:
        boss = {**_boss(built), **FAR}
        code, text = _run(built, boss, "ui users add", ["anna"], password=SECRET)
        assert code == 0, text
    finally:
        built.shutdown()
