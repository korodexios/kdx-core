"""Optional CORS: a web app on another origin may call the API only when its origin is listed.

core.ipc.cors_origins is empty by default, and then nothing changes: a foreign Origin is
refused (403). A listed origin gets a preflight answer and Access-Control-Allow-Origin on
each response, but never the session cookie: it must present its token in a header.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from kdx_core.kernel.ipc_hosts import clean_origins

from .test_ipc_routes import make_server

APP = "https://app.example.test"


def _call(port: int, path: str, method: str = "GET", **headers: str) -> tuple[int, dict[str, str]]:
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}", method=method, headers=headers
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, dict(response.headers)
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers)


def test_without_a_list_a_foreign_origin_is_refused_as_before(tmp_path: Path) -> None:
    server = make_server(tmp_path)
    try:
        port = server.discovery.port  # type: ignore[union-attr]
        status, headers = _call(port, "/api/v1/status", Origin=APP, **{"X-Kdx-Token": "sekret"})
        assert status == 403 and "Access-Control-Allow-Origin" not in headers
        status, _ = _call(port, "/api/v1/status", "OPTIONS", Origin=APP)
        assert status == 403
    finally:
        server.stop()


def test_a_listed_origin_gets_preflight_and_answers_but_needs_its_token(tmp_path: Path) -> None:
    server = make_server(tmp_path)
    server.set_cors_origins([APP + "/", "*", "null", "ftp://x", "https://a.test/path"])
    try:
        port = server.discovery.port  # type: ignore[union-attr]
        status, headers = _call(
            port,
            "/api/v1/status",
            "OPTIONS",
            Origin=APP,
            **{"Access-Control-Request-Method": "GET"},
        )
        assert status == 204 and headers["Access-Control-Allow-Origin"] == APP
        assert "X-Kdx-Token" in headers["Access-Control-Allow-Headers"]
        assert "Access-Control-Allow-Credentials" not in headers  # no cookies cross-origin

        status, headers = _call(port, "/api/v1/status", Origin=APP, **{"X-Kdx-Token": "sekret"})
        assert status == 200 and headers["Access-Control-Allow-Origin"] == APP
        assert headers["Vary"] == "Origin"
        status, _ = _call(port, "/api/v1/status", Origin=APP)
        assert status == 401  # the origin is trusted, the caller still is not

        other: dict[str, Any] = {"Origin": "https://evil.test", "X-Kdx-Token": "sekret"}
        status, headers = _call(port, "/api/v1/status", **other)
        assert status == 403 and "Access-Control-Allow-Origin" not in headers
        status, headers = _call(port, "/api/v1/status", "OPTIONS", Origin="https://evil.test")
        assert status == 403 and "Access-Control-Allow-Origin" not in headers
    finally:
        server.stop()


def test_only_exact_web_origins_are_kept() -> None:
    kept = clean_origins(
        [
            " HTTPS://App.Example.test/ ",
            "*",
            "null",
            "ftp://x",
            "http://a:8080",
            "https://a.test/path",
            "https://u:p@a.test",
            "",
            "http://a:8080",
        ]
    )
    assert kept == ("https://app.example.test", "http://a:8080")
    assert json.dumps(kept)  # plain strings, shown as they are
