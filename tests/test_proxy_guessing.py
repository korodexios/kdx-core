"""Behind a declared proxy each visitor is counted, and recorded, under an address of their own."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from kdx_core.kernel.audit import read_audit
from kdx_core.kernel.caller_check import GUESS_LIMIT
from kdx_core.kernel.chassis import Chassis
from kdx_core.kernel.users import UserStore

from .test_console_role import fetch, port_of
from .test_console_token import build


@pytest.fixture
def chassis(project_root: Path) -> Iterator[Chassis]:
    built = build(project_root, **{"core.ipc.trusted_proxies": ["127.0.0.1"]})
    yield built
    built.shutdown()


def by_way_of(address: str) -> dict[str, str]:
    return {"X-Forwarded-For": address}


def test_one_visitor_guessing_does_not_lock_the_others_out(chassis: Chassis) -> None:
    assert isinstance(chassis.users, UserStore)
    token, port = chassis.users.add("ana", "viewer"), port_of(chassis)
    for number in range(GUESS_LIMIT):
        fetch(port, "GET", "/api/v1/status", f"wrong-{number}", None, by_way_of("203.0.113.9"))
    status = "/api/v1/status"
    assert fetch(port, "GET", status, token, None, by_way_of("203.0.113.9"))[0] == 429
    assert fetch(port, "GET", status, token, None, by_way_of("203.0.113.7"))[0] == 200
    # an address the client itself put in front changes nothing: the proxy's own word counts
    assert fetch(port, "GET", status, token, None, by_way_of("1.2.3.4, 203.0.113.9"))[0] == 429


def test_the_audit_log_and_the_last_use_name_the_visitor(chassis: Chassis) -> None:
    assert isinstance(chassis.users, UserStore) and chassis.audit is not None
    token = chassis.users.add("ana", "viewer")
    asked = {"command": "metrics"}
    assert fetch(port_of(chassis), "POST", "/api/v1/rpc", token, asked, by_way_of("203.0.113.7"))
    assert read_audit(chassis.audit.path)[-1]["address"] == "203.0.113.7"
    assert chassis.users.usage.usage()["ana"].address == "203.0.113.7"


def test_a_peer_that_is_no_declared_proxy_names_nobody_else(project_root: Path) -> None:
    built = build(project_root)
    try:
        assert isinstance(built.users, UserStore)
        token = built.users.add("ana", "viewer")
        fetch(port_of(built), "GET", "/api/v1/status", token, None, by_way_of("203.0.113.7"))
        assert built.users.usage.usage()["ana"].address == "127.0.0.1"
    finally:
        built.shutdown()


def test_a_body_in_chunks_is_refused_not_dropped(chassis: Chassis) -> None:
    assert isinstance(chassis.users, UserStore)
    token = chassis.users.add("ana", "contributor")
    path = "/api/v1/webhooks/inbound?event=order"
    chunked = {"Transfer-Encoding": "chunked"}
    status, answer, _ = fetch(port_of(chassis), "POST", path, token, None, chunked)
    assert status == 411 and "Content-Length" in answer["error"]
