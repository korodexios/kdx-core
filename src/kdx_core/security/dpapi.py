"""Windows DPAPI: seal bytes to the signed-in user (CryptProtectData); tested in CI on Windows."""

from __future__ import annotations

import ctypes
from ctypes import wintypes  # pragma: no cover - Windows


class _Blob(ctypes.Structure):  # pragma: no cover - Windows
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _call(name: str, data: bytes) -> bytes:  # pragma: no cover - Windows
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32  # type: ignore[attr-defined,unused-ignore]
    buffer = ctypes.create_string_buffer(data, len(data))
    source, target = _Blob(len(data), buffer), _Blob()
    function = getattr(crypt32, name)
    if not function(ctypes.byref(source), None, None, None, None, 0, ctypes.byref(target)):
        raise OSError(f"{name} failed")
    try:
        return ctypes.string_at(target.pbData, target.cbData)
    finally:
        kernel32.LocalFree(target.pbData)


def protect(data: bytes) -> bytes:  # pragma: no cover - Windows
    """Return *data* sealed to the current Windows user."""
    return _call("CryptProtectData", data)


def unprotect(data: bytes) -> bytes:  # pragma: no cover - Windows
    """Return the bytes :func:`protect` sealed."""
    return _call("CryptUnprotectData", data)
