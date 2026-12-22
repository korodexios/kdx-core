"""An HTTP server that knows how many requests it is answering, so a stop can wait for them.

The control plane serves each request on a daemon thread, which the interpreter cuts off
mid-write when the process exits. `wait_idle` lets the shutdown give the requests that are
being answered (an RPC, a module route) a chance to finish inside the shutdown budget.
Long-lived streams (server-sent events, WebSocket) are not waited for: they end on their own
account when the daemon stops.
"""

from __future__ import annotations

import contextlib
import socketserver
import threading
import time
from collections.abc import Callable, Iterator
from http.server import ThreadingHTTPServer
from typing import Any

from . import http_guard

ARRIVING = 0.1
"""Seconds a stop waits for a connection that has not sent its request yet."""


class TrackedHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer that counts the requests being served."""

    # socketserver listens with a queue of 5; a burst beyond it waits for a SYN retry (1 s)
    request_queue_size = http_guard.MAX_CONNECTIONS

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self._busy = 0
        self._answering = 0
        self.turned_away = 0
        self._idle = threading.Condition()
        super().__init__(*args, **kwargs)

    def server_bind(self) -> None:
        """Bind without asking the name service who this machine is.

        http.server's own server_bind sets server_name from socket.getfqdn(host): for a
        wildcard bind that is a reverse lookup of the host name, which can stall the start
        for as long as the resolver likes (a macOS runner took more than 30 s). Nothing
        here reads server_name, so it keeps the bound address instead.
        """
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = str(host)
        self.server_port = int(port)

    def process_request(self, request: Any, client_address: Any) -> None:
        """Serve the connection on a thread, or turn it away when MAX_CONNECTIONS are busy."""
        with self._idle:
            if self._busy >= http_guard.MAX_CONNECTIONS:
                self.turned_away += 1
                full = True
            else:
                self._busy += 1
                full = False
        if full:
            http_guard.turn_away(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._release()
            raise

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._release()

    def _release(self) -> None:
        with self._idle:
            self._busy -= 1
            self._idle.notify_all()

    @contextlib.contextmanager
    def answering_one(self) -> Iterator[None]:
        """Count one request from its headers to its answer: this is what a stop waits for."""
        with self._idle:
            self._answering += 1
        try:
            yield
        finally:
            with self._idle:
                self._answering -= 1
                self._idle.notify_all()

    @property
    def answering(self) -> int:
        """Return how many requests (streams included) are being answered right now."""
        with self._idle:
            return self._answering

    def wait_idle(self, streams: Callable[[], int], timeout: float) -> bool:
        """Wait up to *timeout* seconds until only streams are left; return whether it did.

        A connection that sent no request (browsers keep a spare one open) gets ARRIVING
        seconds, enough for a request already on its way, and then does not count.
        """
        began = time.monotonic()
        deadline = began + max(0.0, float(timeout))
        with self._idle:
            while True:
                now, open_streams = time.monotonic(), streams()
                arriving = self._busy > open_streams and now - began < ARRIVING
                if self._answering <= open_streams and not arriving:
                    return True
                remaining = deadline - now
                if remaining <= 0:
                    return False
                self._idle.wait(min(remaining, 0.05))
