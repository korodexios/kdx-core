"""The control plane's listen queue holds a burst of clients instead of dropping their SYN.

socketserver's default queue is 5: a burst of 32 clients overflowed it, and every dropped
connection waited for the kernel's one-second SYN retry (p99 1-2 s on a 2-core host).
"""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler

from kdx_core.kernel import http_guard
from kdx_core.kernel.request_tracker import TrackedHTTPServer


def test_the_listen_queue_holds_as_many_clients_as_are_served() -> None:
    assert TrackedHTTPServer.request_queue_size >= http_guard.MAX_CONNECTIONS


def test_the_listening_socket_uses_that_queue() -> None:
    server = TrackedHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    try:
        assert server.request_queue_size >= http_guard.MAX_CONNECTIONS
    finally:
        server.server_close()
