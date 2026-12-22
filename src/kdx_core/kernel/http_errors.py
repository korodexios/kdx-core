"""Answers for requests the control plane never routed: bad syntax, unknown methods.

``BaseHTTPRequestHandler`` answers those itself, with an HTML page and none of the
security headers, as HTTP/0.9 (no status line, no headers at all) when the request line
has no version, and with 501 for a method it has no ``do_<METHOD>`` for (TRACE, CONNECT,
a made-up verb), and it sends a header with a line break in it as is. Here every such
answer gets a status line, the security headers, a small JSON body that echoes nothing of
the request, and 405 with ``Allow`` instead of 501. The
``Server`` header names the product only, never the Python version behind it, and no header
carries a line break.
"""

from __future__ import annotations

import json
from http import HTTPStatus
from typing import Any

from .http_files import SECURITY_HEADERS

ALLOWED_METHODS = "GET, HEAD, POST, PUT, PATCH, DELETE, OPTIONS"


class PlainErrors:
    """Handler mixin: :meth:`send_error` with headers, JSON and 405 for unknown methods."""

    default_request_version = "HTTP/1.0"  # a line without a version is not HTTP/0.9 here
    command: Any
    wfile: Any
    close_connection: bool

    def send_header(self, keyword: str, value: str) -> None:
        """Send one header; refuse a line break, which would start a header of its own."""
        if any(mark in f"{keyword}{value}" for mark in ("\r", "\n")):
            raise ValueError(f"header {keyword!r} holds a line break")
        super().send_header(keyword, value)  # type: ignore[misc]

    def version_string(self) -> str:
        """Return the Server header: the product name, no Python version (nuclei tech-detect)."""
        return str(getattr(self, "server_version", "kdx"))

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        if code == HTTPStatus.NOT_IMPLEMENTED:  # no do_<METHOD>
            code = HTTPStatus.METHOD_NOT_ALLOWED
        status = HTTPStatus(code)
        body = json.dumps({"error": status.phrase.lower(), "status": int(status)}).encode()
        self.close_connection = True
        handler: Any = self
        try:
            handler.send_response(int(status), status.phrase)
            for key, value in (
                *SECURITY_HEADERS,
                ("Connection", "close"),
                ("Content-Type", "application/json"),
                ("Content-Length", str(len(body))),
            ):
                handler.send_header(key, value)
            if status == HTTPStatus.METHOD_NOT_ALLOWED:
                handler.send_header("Allow", ALLOWED_METHODS)
            handler.end_headers()
            if self.command != "HEAD" and status >= 200 and status not in (204, 304):
                self.wfile.write(body)
        except OSError:
            pass  # the client is gone; nothing to tell


class FaultAnswer:
    """Mixin: an error no route caught becomes one log line and a 500, once per request."""

    _begun = False

    def send_response(self, code: int, message: str | None = None) -> None:
        """Begin an answer, and remember that there is one."""
        self._begun = True
        super().send_response(code, message)  # type: ignore[misc]

    def answer_fault(self, exc: Exception, path: str) -> None:
        """Say 500 without the reason: exception text can carry paths and values."""
        handler: Any = self
        ipc, name = handler.server.kdx_ipc, type(exc).__name__
        ipc.count_error()
        if ipc.logger is not None:
            ipc.logger.error(f"{handler.command} {path} failed: {name}: {exc}")
        if not self._begun:
            hint = "the daemon's log has the details; 'kdx doctor' checks its files"
            handler._reply(500, {"error": f"{path} failed ({name})", "hint": hint})
