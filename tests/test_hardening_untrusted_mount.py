"""Hardening phase 13: a mount of user content can be marked untrusted, so it runs no script."""

from __future__ import annotations

from pathlib import Path

import pytest

from kdx_core.kernel.http_files import PAGE_POLICY
from kdx_core.kernel.ipc import IpcStaticMount

from .test_hardening_static_stream import _fetch
from .test_ipc import make_server

PAGE = "<html><script>fetch('/api/v1/status')</script></html>"


@pytest.fixture()
def uploads(tmp_path: Path) -> Path:
    folder = tmp_path / "uploads"
    folder.mkdir()
    (folder / "page.html").write_text(PAGE, encoding="utf-8")
    (folder / "logo.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", "utf-8")
    (folder / "photo.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    return folder


def _headers(tmp_path: Path, mount: IpcStaticMount, name: str) -> dict[str, str]:
    server, _ = make_server(tmp_path, static_dirs=(mount,))
    try:
        base = server.discovery.base_url()  # type: ignore[union-attr]
        status, headers, _body = _fetch(f"{base}/files/{name}")
        assert status == 200
        return {key.lower(): value for key, value in headers.items()}
    finally:
        server.stop()


@pytest.mark.parametrize("name", ["page.html", "logo.svg"])
def test_an_untrusted_mount_sandboxes_and_downloads_active_files(
    tmp_path: Path, uploads: Path, name: str
) -> None:
    mount = IpcStaticMount.create("/files", uploads, untrusted=True)
    headers = _headers(tmp_path, mount, name)
    policy = headers["content-security-policy"]
    assert "sandbox" in policy and "frame-ancestors 'none'" in policy
    assert headers["content-disposition"] == "attachment"


def test_an_untrusted_mount_still_shows_media_inline(tmp_path: Path, uploads: Path) -> None:
    mount = IpcStaticMount.create("/files", uploads, untrusted=True)
    headers = _headers(tmp_path, mount, "photo.png")
    assert "sandbox" in headers["content-security-policy"]
    assert "content-disposition" not in headers


def test_an_embeddable_untrusted_mount_keeps_its_frame_rule(tmp_path: Path, uploads: Path) -> None:
    mount = IpcStaticMount.create("/files", uploads, untrusted=True, embeddable=True)
    headers = _headers(tmp_path, mount, "photo.png")
    assert headers["content-security-policy"] == "sandbox; frame-ancestors 'self'"
    assert headers["x-frame-options"] == "SAMEORIGIN"


def test_a_plain_mount_is_unchanged(tmp_path: Path, uploads: Path) -> None:
    headers = _headers(tmp_path, IpcStaticMount.create("/files", uploads), "page.html")
    assert headers["content-security-policy"] == PAGE_POLICY.format(ancestors="'none'")
    assert "content-disposition" not in headers
