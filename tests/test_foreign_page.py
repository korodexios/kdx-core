"""Which page of a browser may write: its scheme counts, and what the browser says of it."""

from __future__ import annotations

import http.client
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from kdx_core.kernel.foreign_page import foreign_page

from .test_console_role import port_of
from .test_console_token import TOKEN, build


def server(
    tls: bool = False, proxies: tuple[str, ...] = (), public: str = "", cors: str = ""
) -> Any:
    return SimpleNamespace(
        tls=tls,
        front=(proxies, public),
        cors_origin=lambda origin: origin if origin == cors else "",
    )


PROXY = {"X-Forwarded-Proto": "https"}


@pytest.mark.parametrize(
    ("asked", "headers", "refused"),
    [
        (server(tls=True), {"Origin": "http://nas.lan"}, True),
        (server(tls=True), {"Origin": "https://nas.lan"}, False),
        (server(), {"Origin": "http://nas.lan"}, False),
        # nobody told the daemon that a proxy speaks https in front of it: it cannot know
        (server(), {"Origin": "https://nas.lan"}, False),
        (server(proxies=("10.0.0.9",)), {"Origin": "http://nas.lan", **PROXY}, True),
        (server(proxies=("10.0.0.9",)), {"Origin": "https://nas.lan", **PROXY}, False),
        (server(), {"Origin": "http://nas.lan", **PROXY}, False),  # not a trusted proxy: ignored
        (server(tls=True, cors="http://app.lan"), {"Origin": "http://app.lan"}, False),
    ],
)
def test_a_plain_page_may_not_write_to_a_secure_daemon(
    asked: Any, headers: dict[str, str], refused: bool
) -> None:
    why = foreign_page(asked, "10.0.0.9", {"Host": "nas.lan", **headers}, "POST")
    assert bool(why) is refused
    if why:
        assert why.count("http://nas.lan") > 0


@pytest.mark.parametrize(
    ("method", "headers", "refused"),
    [
        ("POST", {"Sec-Fetch-Site": "cross-site"}, True),
        ("DELETE", {"Sec-Fetch-Site": "Cross-Site"}, True),
        ("GET", {"Sec-Fetch-Site": "cross-site"}, False),  # a link from another page
        ("POST", {"Sec-Fetch-Site": "same-origin"}, False),
        ("POST", {"Sec-Fetch-Site": "none"}, False),
        ("POST", {}, False),  # the CLI, curl
        ("POST", {"Sec-Fetch-Site": "cross-site", "Origin": "https://app.lan"}, False),
    ],
)
def test_a_write_from_another_site_without_an_origin_is_refused(
    method: str, headers: dict[str, str], refused: bool
) -> None:
    asked = server(cors="https://app.lan")
    assert bool(foreign_page(asked, "127.0.0.1", {"Host": "nas.lan", **headers}, method)) is refused


def test_the_running_daemon_asks(project_root: Path) -> None:
    built = build(project_root)
    try:
        for site, expected in (("cross-site", 403), ("same-origin", 200)):
            connection = http.client.HTTPConnection("127.0.0.1", port_of(built), timeout=5)
            headers = {"X-Kdx-Token": TOKEN, "Sec-Fetch-Site": site}
            connection.request("POST", "/api/v1/reload", headers=headers)
            assert connection.getresponse().status == expected
            connection.close()
    finally:
        built.shutdown()
