from __future__ import annotations

import time

import pytest

from kdx_core.kernel.passwords import (
    PasswordError,
    check_strength,
    dummy_hash,
    hash_password,
    verify_password,
)


def test_a_hash_verifies_its_password_and_no_other():
    stored = hash_password("correct horse")
    assert stored.startswith("scrypt$")
    assert verify_password("correct horse", stored)
    assert not verify_password("correct hors", stored)


def test_two_hashes_of_one_password_differ():
    assert hash_password("same-password") != hash_password("same-password")


@pytest.mark.parametrize("password", ["žltý kôň úpel", " spaces kept ", "x" * 1024])
def test_unusual_passwords_round_trip(password):
    assert verify_password(password, hash_password(password))
    if password != password.strip():
        assert not verify_password(password.strip(), hash_password(password))


@pytest.mark.parametrize("password,needle", [("short77", "8"), ("x" * 1025, "1024")])
def test_strength_names_the_limit(password, needle):
    with pytest.raises(PasswordError, match=needle):
        check_strength(password)


def test_strength_returns_an_allowed_password():
    assert check_strength("long enough") == "long enough"


def test_a_malformed_stored_value_never_verifies():
    for stored in [
        "",
        "scrypt$",
        "plain",
        "scrypt$1$1$1$AA$AA",
        "scrypt$x$8$1$AA==$AA==",
        "scrypt$32768$8$1$!!$!!",
        "scrypt$32768$8$1$$",
        "scrypt$3$8$1$AAAA$AAAA",
    ]:
        assert verify_password("anything", stored) is False


def test_the_dummy_hash_is_valid_cached_and_rejects_guesses():
    assert dummy_hash().startswith("scrypt$")
    assert dummy_hash() is dummy_hash()
    assert verify_password("anything", dummy_hash()) is False


_SALT = "AAAAAAAAAAAAAAAAAAAAAA=="
_HASH32 = "A" * 43 + "="


@pytest.mark.parametrize(
    "stored",
    [
        f"scrypt${2**20}$8$1${_SALT}${_HASH32}",
        f"scrypt$32768$1024$1${_SALT}${_HASH32}",
        f"scrypt$32768$8$1000${_SALT}${_HASH32}",
        f"scrypt$32768$8$1${_SALT}$" + "A" * 120,
        f"scrypt$32768$8$1${_SALT}$AAAA",
    ],
)
def test_out_of_bounds_stored_values_fail_fast(stored):
    start = time.perf_counter()
    assert verify_password("anything", stored) is False
    assert time.perf_counter() - start < 0.5


def test_a_decomposed_password_matches_its_composed_hash():
    assert verify_password("e\u0301" * 5, hash_password("\u00e9" * 5))


def test_one_verify_is_slow_enough_but_not_too_slow():
    stored = hash_password("timing-check")
    start = time.perf_counter()
    verify_password("timing-check", stored)
    assert 0.02 < time.perf_counter() - start < 2.0
