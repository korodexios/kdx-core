"""Encrypt files in the age v1 format (https://age-encryption.org/v1), X25519 recipients only.

A file written here opens with the stock tool: ``age -d -i backup.key file.age``. Only the
public key (``age1...``) is needed to encrypt, so a machine that makes backups cannot read
them back without the identity (``AGE-SECRET-KEY-1...``) or the recovery phrase it came
from. The recovery phrase is the identity's 32 bytes in Crockford base32, in groups of
four, with a checksum group: writing it down on paper is enough to restore.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from ..exceptions import KdxError

INTRO = b"age-encryption.org/v1\n"
CHUNK = 64 * 1024
TAG = 16
SUFFIX = ".age"
_CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


class AgeError(KdxError):
    """A file, key or phrase is not what age expects."""


def _hkdf(secret: bytes, salt: bytes, info: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=info).derive(secret)


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.b64decode(text + "=" * (-len(text) % 4), validate=True)


def _polymod(values: list[int]) -> int:
    check = 1
    for value in values:
        top = check >> 25
        check = (check & 0x1FFFFFF) << 5 ^ value
        for bit, gen in enumerate((0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)):
            check ^= gen if (top >> bit) & 1 else 0
    return check


def _expand(hrp: str) -> list[int]:
    return [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]


def _convert(data: bytes | list[int], src: int, dst: int, pad: bool) -> list[int]:
    acc = bits = 0
    out: list[int] = []
    for value in data:
        acc, bits = (acc << src) | value, bits + src
        while bits >= dst:
            bits -= dst
            out.append((acc >> bits) & ((1 << dst) - 1))
    if pad and bits:
        out.append((acc << (dst - bits)) & ((1 << dst) - 1))
    elif not pad and (bits >= src or (acc << (dst - bits)) & ((1 << dst) - 1)):
        raise AgeError("bad bech32 padding")
    return out


def bech32_encode(hrp: str, data: bytes) -> str:
    """Return *data* as bech32 (BIP 173) with the lowercase prefix *hrp*."""
    words = _convert(data, 8, 5, True)
    mod = _polymod([*_expand(hrp), *words, 0, 0, 0, 0, 0, 0]) ^ 1
    checksum = [(mod >> 5 * (5 - i)) & 31 for i in range(6)]
    return hrp + "1" + "".join(_CHARSET[w] for w in words + checksum)


def bech32_decode(text: str, hrp: str) -> bytes:
    """Return the bytes of a bech32 string whose prefix is *hrp* (any case)."""
    lowered = text.strip().lower()
    if not lowered.startswith(hrp + "1") or any(c not in _CHARSET for c in lowered[len(hrp) + 1 :]):
        raise AgeError(f"not an {hrp} key")
    words = [_CHARSET.index(c) for c in lowered[len(hrp) + 1 :]]
    if _polymod([*_expand(hrp), *words]) != 1:
        raise AgeError(f"the {hrp} key has a typo (checksum)")
    return bytes(_convert(words[:-6], 5, 8, False))


def _public(private: X25519PrivateKey) -> bytes:
    return private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)


def new_identity() -> bytes:
    """Return 32 fresh secret bytes: the identity, the phrase and the recipient derive from it."""
    return secrets.token_bytes(32)


def identity_text(secret: bytes) -> str:
    """Return the identity as age writes it: AGE-SECRET-KEY-1..."""
    return bech32_encode("age-secret-key-", secret).upper()


def recipient_text(secret: bytes) -> str:
    """Return the public recipient age1... of the identity *secret*."""
    return bech32_encode("age", _public(X25519PrivateKey.from_private_bytes(secret)))


def read_identity(text: str) -> bytes:
    """Return the secret of an identity file's text (comments and blank lines ignored)."""
    for line in text.splitlines():
        if line.strip().upper().startswith("AGE-SECRET-KEY-1"):
            return bech32_decode(line.strip(), "age-secret-key-")
    raise AgeError("no AGE-SECRET-KEY-1 line in the key file")


def phrase_of(secret: bytes) -> str:
    """Return the recovery phrase: 13 groups of 4 base32 characters and 1 checksum group."""
    number = int.from_bytes(secret, "big") << 4  # 256 bits + 4 zero bits = 52 x 5 bits
    chars = "".join(_CROCKFORD[(number >> 5 * (51 - i)) & 31] for i in range(52))
    check = hashlib.sha256(secret).digest()
    chars += "".join(_CROCKFORD[b & 31] for b in check[:4])
    return "-".join(chars[i : i + 4] for i in range(0, 56, 4))


def secret_from_phrase(phrase: str) -> bytes:
    """Return the identity secret a recovery phrase stands for; AgeError on a typo."""
    cleaned = "".join(phrase.upper().split()).replace("-", "")
    cleaned = cleaned.replace("O", "0").replace("I", "1").replace("L", "1")
    if len(cleaned) != 56 or any(c not in _CROCKFORD for c in cleaned):
        raise AgeError("a recovery phrase has 14 groups of 4 characters")
    number = 0
    for c in cleaned[:52]:
        number = number << 5 | _CROCKFORD.index(c)
    secret = (number >> 4).to_bytes(32, "big")
    if phrase_of(secret).replace("-", "") != cleaned:
        raise AgeError("the recovery phrase has a typo (checksum)")
    return secret


def _chunks(source: BinaryIO) -> Iterator[tuple[bytes, bool]]:
    current = source.read(CHUNK)
    while True:
        following = source.read(CHUNK) if len(current) == CHUNK else b""
        yield current, not following
        if not following:
            return
        current = following


def _nonce(counter: int, last: bool) -> bytes:
    return counter.to_bytes(11, "big") + (b"\x01" if last else b"\x00")


def encrypt_file(source: Path, target: Path, recipient: str) -> None:
    """Write *source* encrypted to the age recipient *recipient* (age1...) as *target*."""
    their = X25519PublicKey.from_public_bytes(bech32_decode(recipient, "age"))
    file_key, ephemeral = secrets.token_bytes(16), X25519PrivateKey.generate()
    share = _public(ephemeral)
    salt = share + bech32_decode(recipient, "age")
    wrap = _hkdf(ephemeral.exchange(their), salt, b"age-encryption.org/v1/X25519")
    body = ChaCha20Poly1305(wrap).encrypt(b"\0" * 12, file_key, None)
    header = INTRO + f"-> X25519 {_b64(share)}\n{_b64(body)}\n---".encode()
    mac = hmac.new(_hkdf(file_key, b"", b"header"), header, "sha256").digest()
    nonce = secrets.token_bytes(16)
    cipher = ChaCha20Poly1305(_hkdf(file_key, nonce, b"payload"))
    temporary = target.with_name(f".kdx-{os.getpid()}-{secrets.token_hex(4)}.tmp")
    try:
        with source.open("rb") as reading, temporary.open("wb") as writing:
            writing.write(header + b" " + _b64(mac).encode() + b"\n" + nonce)
            for counter, (chunk, last) in enumerate(_chunks(reading)):
                writing.write(cipher.encrypt(_nonce(counter, last), chunk, None))
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def _header(reading: BinaryIO) -> tuple[bytes, list[tuple[list[str], bytes]], bytes]:
    if reading.readline() != INTRO:
        raise AgeError("not an age v1 file")
    stanzas: list[tuple[list[str], bytes]] = []
    raw = bytearray(INTRO)
    while True:
        line = reading.readline()
        if line.startswith(b"--- "):
            raw += line[:3]
            return bytes(raw), stanzas, _unb64(line[4:].strip().decode())
        if not line.startswith(b"-> "):
            raise AgeError("a damaged age header")
        raw += line
        body = b""
        while True:
            piece = reading.readline()
            raw += piece
            body += _unb64(piece.strip().decode())
            if len(piece.strip()) < 64:
                break
        stanzas.append((line[3:].decode().split(), body))


def decrypt_file(source: Path, target: Path, secret: bytes) -> None:
    """Write the age file *source* decrypted with the identity *secret* as *target*."""
    mine = X25519PrivateKey.from_private_bytes(secret)
    with source.open("rb") as reading:
        try:
            header, stanzas, mac = _header(reading)
        except (ValueError, UnicodeDecodeError) as exc:
            raise AgeError(f"{source.name}: a damaged age header") from exc
        file_key = b""
        for args, body in stanzas:
            if args[:1] == ["X25519"] and len(args) == 2:
                share = _unb64(args[1])
                wrap = _hkdf(
                    mine.exchange(X25519PublicKey.from_public_bytes(share)),
                    share + _public(mine),
                    b"age-encryption.org/v1/X25519",
                )
                try:
                    file_key = ChaCha20Poly1305(wrap).decrypt(b"\0" * 12, body, None)
                    break
                except Exception:
                    continue
        if not file_key:
            raise AgeError(f"{source.name} was not encrypted to this key")
        expected = hmac.new(_hkdf(file_key, b"", b"header"), header, "sha256").digest()
        if not hmac.compare_digest(mac, expected):
            raise AgeError(f"{source.name}: the header was changed")
        cipher = ChaCha20Poly1305(_hkdf(file_key, reading.read(16), b"payload"))
        temporary = target.with_name(f".kdx-{os.getpid()}-{secrets.token_hex(4)}.tmp")
        try:
            with temporary.open("wb") as writing:
                for counter, (chunk, last) in enumerate(_chunks_sealed(reading)):
                    if counter and len(chunk) == TAG:
                        raise AgeError("an empty chunk at the end")  # only an empty file has one
                    writing.write(cipher.decrypt(_nonce(counter, last), chunk, None))
        except Exception as exc:
            temporary.unlink(missing_ok=True)
            raise AgeError(f"{source.name}: damaged or cut short") from exc
    os.replace(temporary, target)


def _chunks_sealed(reading: BinaryIO) -> Iterator[tuple[bytes, bool]]:
    current = reading.read(CHUNK + TAG)
    while True:
        following = reading.read(CHUNK + TAG) if len(current) == CHUNK + TAG else b""
        yield current, not following
        if not following:
            return
        current = following
