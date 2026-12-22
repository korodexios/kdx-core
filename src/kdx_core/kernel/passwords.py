"""Password hashing for console sign-in: scrypt with a random salt, stored as one string.

A stored value reads ``scrypt$<n>$<r>$<p>$<salt b64>$<hash b64>``. The password is
normalised to Unicode NFC and encoded as UTF-8; it is never stripped, so spaces count.
Verification compares in constant time and treats any malformed stored value as a
mismatch, never as an error.
"""

from __future__ import annotations

import base64
import binascii
import functools
import hashlib
import hmac
import secrets
import unicodedata
from typing import Final

MIN_LENGTH: Final = 8
MAX_LENGTH: Final = 1024

_N: Final = 2**15
_R: Final = 8
_P: Final = 1
_SALT_BYTES: Final = 16
_DKLEN: Final = 32
_MAX_BLOCK_BYTES: Final = 64 * 2**20
_MAX_WORK: Final = 4 * _N * _R * _P
_MIN_DKLEN: Final = 16
_MAX_DKLEN: Final = 64


class PasswordError(ValueError):
    """A password does not meet the length rules."""


def _derive(password: str, salt: bytes, cost: tuple[int, int, int], dklen: int) -> bytes:
    n, r, p = cost
    data = unicodedata.normalize("NFC", password).encode("utf-8")
    maxmem = 128 * r * (n + p + 2) + 2**20
    return hashlib.scrypt(data, salt=salt, n=n, r=r, p=p, dklen=dklen, maxmem=maxmem)


def _cost_allowed(n: int, r: int, p: int) -> bool:
    """Power-of-two n and costs a tampered store cannot use to stall or exhaust memory."""
    if n < 2 or n & (n - 1) or r < 1 or p < 1:
        return False
    return 128 * r * n <= _MAX_BLOCK_BYTES and n * r * p <= _MAX_WORK


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def hash_password(password: str) -> str:
    """Return the stored form of ``password`` with a fresh random salt."""
    salt = secrets.token_bytes(_SALT_BYTES)
    digest = _derive(password, salt, (_N, _R, _P), _DKLEN)
    return f"scrypt${_N}${_R}${_P}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    """True when ``password`` matches ``stored``; False for any mismatch or malformed value."""
    parts = stored.split("$") if isinstance(stored, str) else []
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    try:
        n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        salt = base64.b64decode(parts[4], validate=True)
        expected = base64.b64decode(parts[5], validate=True)
        if not _cost_allowed(n, r, p) or not salt:
            return False
        if not _MIN_DKLEN <= len(expected) <= _MAX_DKLEN:
            return False
        actual = _derive(password, salt, (n, r, p), len(expected))
    except (ValueError, binascii.Error, MemoryError):
        return False
    return hmac.compare_digest(actual, expected)


def check_strength(password: str) -> str:
    """Return ``password`` when its length is allowed, otherwise raise PasswordError."""
    if len(password) < MIN_LENGTH:
        raise PasswordError(f"The password must be at least {MIN_LENGTH} characters long.")
    if len(password) > MAX_LENGTH:
        raise PasswordError(f"The password must be at most {MAX_LENGTH} characters long.")
    return password


@functools.cache
def dummy_hash() -> str:
    """A valid hash of a random value, built on first use, for equal timing on unknown names."""
    return hash_password(secrets.token_urlsafe(24))
