"""'kdx ui' signs the browser in with a one-time code, never with the token in the address.

Before, 'kdx ui' opened '/ui/#token=<admin token>': the full admin token sat in the address
bar, the browser history and - with --no-browser - the terminal. Now the daemon issues a code
that works once within 60 s; the page trades it for the HttpOnly session cookie. 'kdx ui link'
prints such a link for another device (an admin may make one for another user).
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from kdx_core.kernel.cli_contract import CliRequest
from kdx_core.modules.web_console.login_link import (
    CODE_SECONDS,
    LOGIN_CODE_PATH,
    LOGIN_PATH,
    LoginCodes,
)

from .test_console_token import TOKEN, build, call
from .test_ipc import base_args
from .test_web_console import console_of

CODE = re.compile(r"#login=([A-Za-z0-9_-]+)")


@pytest.fixture
def chassis(project_root: Path):  # type: ignore[no-untyped-def]
    built = build(project_root)
    yield built
    built.shutdown()


def _kdx(project_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run the CLI as its own process, as a person in another terminal would."""
    env = {**os.environ, "BROWSER": "true"}
    return subprocess.run(
        [sys.executable, "-m", "kdx_core", *base_args(project_root), *args],
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
        check=False,
    )


def _code_of(text: str) -> str:
    found = CODE.search(text)
    assert found, text
    return found.group(1)


def _redeem(chassis: Any, code: str) -> tuple[int, str]:
    status, _, response = call(chassis, "POST", LOGIN_PATH, {}, {"code": code})
    return status, (response.getheader("Set-Cookie") or "").split(";", 1)[0]


def test_kdx_ui_prints_a_one_time_link_without_the_token(chassis: Any, project_root: Path) -> None:
    done = _kdx(project_root, "ui", "--no-browser")
    out = done.stdout + done.stderr
    assert done.returncode == 0, out
    assert TOKEN not in out and "#token=" not in out
    code = _code_of(out)
    status, pair = _redeem(chassis, code)
    assert status == 200 and pair.startswith("kdx_session_")
    assert TOKEN not in pair
    status, data, _ = call(chassis, "GET", "/api/v1/whoami", {"Cookie": pair})
    assert status == 200 and data["name"] == "owner"
    assert _redeem(chassis, code)[0] == 401, "a code works once"


def test_the_browser_gets_the_one_time_link(chassis: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[str] = []
    module = console_of(chassis)
    monkeypatch.setattr(module, "opener", lambda url: opened.append(url) or True)
    module._announce(*_remote_link(chassis)(chassis.ipc.discovery), True, chassis.ipc.discovery, "")
    assert len(opened) == 1 and TOKEN not in opened[0]
    assert _redeem(chassis, _code_of(opened[0]))[0] == 200


def _remote_link(chassis: Any) -> Any:
    """'kdx ui' in this process shares the module with the daemon: ask the daemon itself."""
    from kdx_core.modules.web_console.login_cli import console_url, login_url

    def link(discovery: Any, page: str = "", **_: Any) -> tuple[str, str]:
        status, data, _ = call(chassis, "POST", LOGIN_CODE_PATH, {"X-Kdx-Token": TOKEN}, {})
        assert status == 200, data
        return login_url(console_url(discovery, page), data["code"]), ""

    return link


def test_a_code_expires_after_sixty_seconds() -> None:
    now = [1000.0]
    codes = LoginCodes(clock=lambda: now[0])
    late, fresh = codes.issue("alice"), codes.issue("bob")
    now[0] += CODE_SECONDS + 1
    assert codes.redeem(late) is None
    assert codes.redeem("made-up") is None
    soon = codes.issue("carol")
    now[0] += CODE_SECONDS - 1
    assert codes.redeem(soon) == "carol" and codes.redeem(soon) is None
    assert codes.redeem(fresh) is None


def test_kdx_ui_link_prints_a_link_for_another_device(
    chassis: Any, project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    store = chassis.ipc.users
    store.add("vera", "viewer")
    done = _kdx(project_root, "ui", "link", "--user", "vera", "--host", "192.0.2.7")
    assert done.returncode == 0, done.stdout + done.stderr
    out = done.stdout + done.stderr
    assert TOKEN not in out and "http://192.0.2.7:" in out
    status, pair = _redeem(chassis, _code_of(out))
    assert status == 200
    assert call(chassis, "GET", "/api/v1/whoami", {"Cookie": pair})[1]["name"] == "vera"


def test_only_a_token_holder_makes_codes_and_only_admins_for_others(chassis: Any) -> None:
    store = chassis.ipc.users
    viewer = store.add("vera", "viewer")
    store.add("otto", "operator")
    assert call(chassis, "POST", LOGIN_CODE_PATH, {}, {})[0] == 401
    status, data, _ = call(chassis, "POST", LOGIN_CODE_PATH, {"X-Kdx-Token": viewer}, {})
    assert status == 200 and data["user"] == "vera" and data["expires_in"] == CODE_SECONDS
    refused = call(chassis, "POST", LOGIN_CODE_PATH, {"X-Kdx-Token": viewer}, {"user": "otto"})
    assert refused[0] == 403, "a viewer must not sign in as an operator"
    missing = call(chassis, "POST", LOGIN_CODE_PATH, {"X-Kdx-Token": TOKEN}, {"user": "nobody"})
    assert missing[0] == 404
    # a browser session must not mint codes: that would outlive the server's ceiling
    status, pair = _redeem(chassis, data["code"])
    assert status == 200
    assert call(chassis, "POST", LOGIN_CODE_PATH, {"Cookie": pair}, {})[0] in (401, 403)


def test_a_removed_user_cannot_spend_an_open_code(chassis: Any) -> None:
    store = chassis.ipc.users
    token = store.add("gone", "viewer")
    code = call(chassis, "POST", LOGIN_CODE_PATH, {"X-Kdx-Token": token}, {})[1]["code"]
    store.remove("gone")
    assert _redeem(chassis, code)[0] == 401


def test_kdx_ui_booting_a_daemon_prints_a_code_not_the_token(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    chassis = build(project_root)
    chassis.shutdown()
    from .test_ipc import ipc_chassis

    chassis = ipc_chassis(project_root)
    chassis.initialize()
    module = chassis.registry.require("web_console").module
    request = CliRequest(
        context=chassis.context,
        command="ui",
        namespace=argparse.Namespace(no_browser=True),
        options={"chassis": chassis},
    )
    result: dict[str, Any] = {}
    runner = threading.Thread(target=lambda: result.update(code=module._ui_command(request)))
    runner.start()
    seen = ""
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and "#login=" not in seen:
        seen += capsys.readouterr().out
        time.sleep(0.02)
    assert chassis.ipc is not None
    token = chassis.ipc.discovery.token
    status, pair = _redeem(chassis, _code_of(seen))
    chassis.ipc.request_shutdown()
    runner.join(timeout=10)
    assert result == {"code": 0}
    assert status == 200 and pair and token not in seen
