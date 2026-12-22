"""Secrets in a query string never reach the request log."""

from __future__ import annotations

import logging
from pathlib import Path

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
