"""Limits that keep slow or numerous clients from holding the control plane's threads.

The control plane answers each connection on a thread of its own, before any token is
checked. These limits keep that affordable on a LAN bind, where anyone who reaches the port
can connect:

* the request line and headers must arrive within ``HEADER_DEADLINE_SECONDS`` in total, so a
  client that sends one byte just inside the per-read timeout cannot keep its thread forever;
* the body has a total deadline too, longer the more it announces, and is answered 408 after it;
* at most ``MAX_CONNECTIONS`` connections are served at once (long-lived streams included,
  which have their own lower cap); one more is answered 503 and closed without a thread.

Infrastructure only, stdlib only; nothing here knows a route.
"""

from __future__ import annotations

import contextlib
import io
import socket
import ssl
import time
from typing import Any

from .ipc_hosts import cors_headers

HEADER_DEADLINE_SECONDS = 10.0
"""Total time a client has for the request line and headers (the TLS handshake included)."""
BODY_DEADLINE_SECONDS = 30.0
"""Total time for a request body, plus one second for each 64 KiB it announces."""
BODY_BYTES_PER_SECOND = 64 * 1024
MAX_CONNECTIONS = 256
"""Connections served at once; streams (MAX_STREAMS) count against it too."""

BUSY_ANSWER = (
    b"HTTP/1.1 503 Service Unavailable\r\nContent-Type: text/plain\r\nContent-Length: 29\r\n"
    b"Retry-After: 1\r\nConnection: close\r\n\r\ntoo many connections; retry\r\n"
)


class DeadlineReader(io.RawIOBase):
    """A raw socket reader that may be given a total deadline across all of its reads."""

    def __init__(self, sock: socket.socket, idle_timeout: float | None) -> None:
        super().__init__()
        self._socket = sock
        self._raw: Any = sock.makefile("rb", 0)  # counted by the socket like rfile was
        self._idle = idle_timeout
        self._deadline: float | None = None

    def readable(self) -> bool:
        return True

    def arm(self, seconds: float) -> None:
        """Start the total deadline for what is read from now on."""
        self._deadline = time.monotonic() + max(0.0, float(seconds))

    def disarm(self) -> None:
        """Drop the deadline; reads go back to the per-read idle timeout."""
        self._deadline = None
        self._socket.settimeout(self._idle)

    def readinto(self, buffer: Any) -> int | None:
        if self._deadline is not None:
            remaining = self._deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("the request did not arrive in time")
            idle = self._idle if self._idle is not None else remaining
            self._socket.settimeout(min(remaining, idle))
        result: int | None = self._raw.readinto(buffer)
        return result

    def close(self) -> None:
        with contextlib.suppress(OSError):
            self._raw.close()
        super().close()


def body_seconds(length: int) -> float:
    """Return how long a body of *length* bytes may take in all."""
    return BODY_DEADLINE_SECONDS + length / BODY_BYTES_PER_SECOND


class HeaderDeadline:
    """Handler mixin: a deadline for the headers from the connect on, and one for the body.

    Mixed in before ``BaseHTTPRequestHandler``; long-lived streams keep the handler's
    ordinary per-read timeout.
    """

    connection: socket.socket
    rfile: Any
    _guarded_in: DeadlineReader

    def setup(self) -> None:
        super().setup()  # type: ignore[misc]
        self.rfile.close()  # replaced below; closing it keeps the socket's reference count right
        self._guarded_in = DeadlineReader(self.connection, getattr(self, "timeout", None))
        self._guarded_in.arm(HEADER_DEADLINE_SECONDS)
        self.rfile = io.BufferedReader(self._guarded_in, io.DEFAULT_BUFFER_SIZE)

    def parse_request(self) -> bool:
        parsed: bool = super().parse_request()  # type: ignore[misc]
        self._guarded_in.disarm()
        return parsed

    def read_body(self, length: int) -> bytes:
        """Return the *length* bytes of the body; a client too slow for that gets 408."""
        self._guarded_in.arm(body_seconds(length))
        try:
            return bytes(self.rfile.read(length))
        except TimeoutError as exc:
            self._guarded_in.disarm()
            self._reply(408, {"error": "the request body did not arrive in time"})  # type: ignore[attr-defined]
            raise ConnectionAbortedError("the request body did not arrive in time") from exc
        finally:
            self._guarded_in.disarm()


class CorsAnswer:
    """Handler mixin: the CORS answer for an origin listed in core.ipc.cors_origins.

    The handler sets ``_cors`` once a request passed the Host and Origin checks; every
    response then carries that origin, a preflight (OPTIONS) the allowed methods too.
    """

    _cors = ""

    def end_headers(self) -> None:
        preflight = getattr(self, "command", "") == "OPTIONS"
        for key, value in cors_headers(self._cors, preflight=preflight).items():
            self.send_header(key, value)  # type: ignore[attr-defined]
        super().end_headers()  # type: ignore[misc]

    def do_OPTIONS(self) -> None:
        """Answer a CORS preflight: 204 for an origin in core.ipc.cors_origins, else 403."""
        self._dispatch("OPTIONS")  # type: ignore[attr-defined]


def turn_away(request: Any) -> None:
    """Answer one connection over the cap with 503 (plain HTTP) and close it."""
    try:
        if not isinstance(request, ssl.SSLSocket):
            # a TLS socket would need a handshake first; it is only closed
            request.settimeout(0.5)
            request.sendall(BUSY_ANSWER)
    except OSError:
        pass  # the client left already; closing is all that is left to do
    finally:
        with contextlib.suppress(OSError):
            request.close()
