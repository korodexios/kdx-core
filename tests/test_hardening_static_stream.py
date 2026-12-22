"""Hardening phase 2: a static file is sent in chunks, never read whole into memory."""

from __future__ import annotations

import hashlib
import io
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from kdx_core.kernel import http_files
from kdx_core.kernel.ipc import IpcRoute, IpcStaticMount

from .test_ipc import make_server

SIZE = 3 * 1024 * 1024 + 17


@pytest.fixture
def big(tmp_path: Path) -> Path:
    folder = tmp_path / "media"
    folder.mkdir()
    target = folder / "clip.bin"
    target.write_bytes(bytes(range(256)) * (SIZE // 256) + b"x" * (SIZE % 256))
    return target


@pytest.fixture
def largest_read(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Record every read on a file opened for the answer, and refuse a whole-file read."""
    sizes: list[int] = []
    real_open = Path.open

    def refuse(self: Path) -> bytes:
        raise AssertionError(f"{self} was read whole into memory")

    def tracked(self: Path, *args: Any, **kwargs: Any) -> Any:
        handle = real_open(self, *args, **kwargs)
        if not isinstance(handle, io.BufferedReader):
            return handle

        class Reader(io.BufferedReader):
            def read(self, size: int | None = -1) -> bytes:  # type: ignore[override]
                data = super().read(size)
                sizes.append(len(data))
                return data

        handle.close()
        return Reader(io.FileIO(str(self), "rb"))

    monkeypatch.setattr(Path, "read_bytes", refuse)
    monkeypatch.setattr(Path, "open", tracked)
    return sizes


def _fetch(url: str, *, method: str = "GET", headers: dict[str, str] | None = None) -> Any:
    request = urllib.request.Request(url, method=method, headers=headers or {})
    with urllib.request.urlopen(request, timeout=10) as response:
        return response.status, dict(response.headers), response.read()


def test_a_static_file_streams_in_chunks(
    tmp_path: Path, big: Path, largest_read: list[int]
) -> None:
    mount = IpcStaticMount.create("/media", big.parent)
    server, _ = make_server(tmp_path, static_dirs=(mount,))
    try:
        base = server.discovery.base_url()  # type: ignore[union-attr]
        status, headers, body = _fetch(f"{base}/media/clip.bin")
        assert status == 200 and int(headers["Content-Length"]) == SIZE
        assert hashlib.sha256(body).digest() == hashlib.sha256(_raw(big)).digest()
        status, headers, body = _fetch(f"{base}/media/clip.bin", headers={"Range": "bytes=100-"})
        assert status == 206 and len(body) == SIZE - 100
        assert headers["Content-Range"] == f"bytes 100-{SIZE - 1}/{SIZE}"
        status, headers, body = _fetch(f"{base}/media/clip.bin", method="HEAD")
        assert status == 200 and int(headers["Content-Length"]) == SIZE and body == b""
        assert largest_read and max(largest_read) <= http_files.CHUNK_BYTES
    finally:
        server.stop()


def _raw(path: Path) -> bytes:
    with io.FileIO(str(path), "rb") as handle:
        return handle.readall()


def test_a_route_can_answer_a_large_file_without_loading_it(
    tmp_path: Path, big: Path, largest_read: list[int]
) -> None:
    route = IpcRoute(
        path="/api/v1/clip", handler=lambda request: http_files.IpcFile(big), auth=False
    )
    server, _ = make_server(tmp_path, routes=(route,))
    try:
        base = server.discovery.base_url()  # type: ignore[union-attr]
        status, headers, body = _fetch(f"{base}/api/v1/clip", headers={"Range": "bytes=-10"})
        assert status == 206 and body == _raw(big)[-10:]
        status, headers, body = _fetch(f"{base}/api/v1/clip")
        assert status == 200 and len(body) == SIZE
        assert headers["Accept-Ranges"] == "bytes"
        assert max(largest_read) <= http_files.CHUNK_BYTES
    finally:
        server.stop()
