"""Secrets in a query string never reach the request log."""

from __future__ import annotations

import logging
import time
from pathlib import Path

import pytest

from kdx_core.kernel.http_files import with_security_headers
from kdx_core.kernel.log_redact import redacted

from .test_console_token import build, call
from .test_password_login import Tap, attach


def test_sensitive_values_are_masked_and_the_rest_kept() -> None:
    line = "GET /x?Password=hunter2-xyz&x=1&api_key=k1&code=c2;secret=s3 HTTP/1.1"
    out = redacted(line)
    assert redacted("GET /x?pass%77ord=s&y=2 HTTP/1.1") == "GET /x?pass%77ord=***&y=2 HTTP/1.1"
    assert out == "GET /x?Password=***&x=1&api_key=***&code=***;secret=*** HTTP/1.1"


def test_a_debug_request_with_a_password_in_the_query_is_not_logged_in_clear(
    project_root: Path,
) -> None:
    built = build(project_root, **{"core.log.level": "DEBUG"})
    tap = Tap()
    try:
        attach(tap)
        call(built, "GET", "/api/v1/health?password=hunter2-xyz&x=1")
        text = "\n".join(tap.lines)
        assert "x=1" in text and "hunter2-xyz" not in text
    finally:
        for name in ("kdx", "kdx.audit"):
            logging.getLogger(name).removeHandler(tap)
        built.shutdown()


@pytest.mark.parametrize("piece", ["?!", "?", "&a", ";", "?a?b", "%3F", "=?"])
def test_a_long_address_costs_no_time(piece: str) -> None:
    """A stranger's address of 64 KiB held the daemon for half a minute, before any sign-in."""
    address = "/x&" + piece * (64_000 // len(piece))
    started = time.perf_counter()
    redacted(address)
    assert time.perf_counter() - started < 1.0


@pytest.mark.parametrize(
    ("said", "kept"),
    [
        ("/x?a?password=one", "/x?a?password=***"),
        ("/x?password?x=one", "/x?password?x=***"),
        ("/x?token=a=b&n=1", "/x?token=***&n=1"),
        ("/x?!?token&code=one", "/x?!?token&code=***"),
    ],
)
def test_a_name_with_a_question_mark_is_masked_as_before(said: str, kept: str) -> None:
    assert redacted(said) == kept


def test_a_header_value_never_starts_another_header() -> None:
    """A module may hand on what a stranger sent; a line break in it must not end the header."""
    sent = dict(with_security_headers([("X-Name", "a\r\nSet-Cookie: b=1")], None))
    assert sent["X-Name"] == "aSet-Cookie: b=1"
