"""Outbound requests must not hand a token or a signature to somebody else."""

from __future__ import annotations

import contextlib
import threading
import urllib.request
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from kdx_core.events.bus import Event
from kdx_core.kernel.ipc import IpcDiscovery
from kdx_core.modules.webhooks.module import WebhooksModule, parse_target


@contextlib.contextmanager
def server(status: int, location: str = "") -> Iterator[tuple[str, int, list[dict[str, str]]]]:
    seen: list[dict[str, str]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            seen.append({key.lower(): value for key, value in self.headers.items()})
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            self.send_response(status)
            if location:
                self.send_header("Location", location)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        do_POST = do_GET

        def log_message(self, *args: Any) -> None:
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{httpd.server_port}", httpd.server_port, seen
    finally:
        httpd.shutdown()
        httpd.server_close()


def client(port: int) -> IpcDiscovery:
    return IpcDiscovery(pid=1, host="127.0.0.1", port=port, token="s3cret", started_at=0.0)


def test_the_daemon_client_does_not_follow_a_redirect_with_its_token() -> None:
    with server(200) as (other, _, stolen), server(302, other + "/x") as (_, port, _seen):
        code, _ = client(port).request()
    assert stolen == [] and code == 302


def test_a_loopback_call_never_goes_through_a_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    with server(200) as (proxy, _, at_proxy), server(200) as (_, port, at_daemon):
        for name in ("http_proxy", "HTTP_PROXY"):
            monkeypatch.setenv(name, proxy)
        for name in ("no_proxy", "NO_PROXY"):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setattr(urllib.request, "_opener", None)  # as a new process starts
        client(port).request()
    assert at_proxy == [] and len(at_daemon) == 1


def test_a_redirected_webhook_is_not_followed_and_not_called_delivered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = {"retries": 1, "timeout": 2.0, "secret": "k"}
    config = type(
        "C",
        (),
        {
            "get_int": lambda self, key, default=0: settings.get(key, default),
            "get_float": lambda self, key, default=0.0: settings.get(key, default),
            "get_str": lambda self, key, default="": settings.get(key, default),
        },
    )()
    quiet = type("L", (), {"warning": lambda *a, **k: None})()
    monkeypatch.setattr(WebhooksModule, "config", config, raising=False)
    monkeypatch.setattr(WebhooksModule, "logger", quiet, raising=False)
    with server(200) as (other, _, stolen), server(302, other + "/x") as (url, _, _seen):
        ok, status, _error = WebhooksModule().deliver(parse_target(url), Event(name="a.b"))
    assert stolen == [] and ok is False and status == 302
