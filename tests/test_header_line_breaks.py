"""No response header may carry a line break: it would end the header and start a new one."""

from __future__ import annotations

import pytest

from kdx_core.kernel.ipc_handler import _ControlHandler


def handler() -> _ControlHandler:
    made = _ControlHandler.__new__(_ControlHandler)
    made.request_version = "HTTP/1.1"
    return made


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("Location", "/app/\r\nSet-Cookie: kdx=evil"),
        ("Location", "/app/\nX-Evil: 1"),
        ("X-Evil\r\nSet-Cookie", "x"),
    ],
)
def test_a_line_break_in_a_header_is_refused(key: str, value: str) -> None:
    sent = handler()
    with pytest.raises(ValueError, match="line break"):
        sent.send_header(key, value)
    assert b"evil" not in b"".join(getattr(sent, "_headers_buffer", []))


def test_an_ordinary_header_is_sent() -> None:
    sent = handler()
    sent.send_header("Location", "/app/?x=1")
    assert sent._headers_buffer == [b"Location: /app/?x=1\r\n"]
