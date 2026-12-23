"""'kdx ui pair': a phone signs in by its camera, with the one-time link as a QR code."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest

from kdx_core.cli import qr
from kdx_core.modules.web_console import pair_cli

from .test_login_link import _kdx, _redeem
from .test_login_link import chassis as chassis  # the fixture

LINK = "http://192.168.1.20:18123/ui/#login=0123456789abcdefghijklmnopqrstuv"


def seen(code: list[list[bool]]) -> str:
    rows = "\n".join("".join("1" if dark else "0" for dark in row) for row in code)
    return hashlib.sha256(rows.encode()).hexdigest()[:16]


@pytest.mark.parametrize(
    ("text", "size", "print_"),
    [
        ("k", 21, "12eefff1c5d2fb23"),
        (LINK, 33, "a79dd040b600c18c"),
        ("k" * 135, 45, "6f531fee00359d22"),
        ("k" * 250, 57, "f3c898a9c084711c"),
    ],
)
def test_the_codes_are_those_two_other_encoders_draw(text: str, size: int, print_: str) -> None:
    """Every version was read back by a decoder and compared with two encoders, module by module."""
    code = qr.matrix(text)
    assert len(code) == size
    assert seen(code) == print_


def test_a_text_too_long_is_refused() -> None:
    assert len(qr.matrix("k" * 271)) == 57
    with pytest.raises(ValueError, match="272 bytes"):
        qr.matrix("k" * 272)


def test_both_drawings_show_the_same_code_with_a_border() -> None:
    code, plain = qr.matrix(LINK), qr.lines(LINK, blocks=False)
    inner = [line[8:-8] for line in plain[4:-4]]
    assert [[line[at] == " " for at in range(0, len(line), 2)] for line in inner] == code
    assert set(plain[0]) == {"#"} and all(line.startswith("########") for line in plain)
    halves = {" ": (True, True), "\u2584": (True, False), "\u2580": (False, True)}
    rows: list[list[bool]] = []
    for line in qr.lines(LINK, blocks=True):
        pairs = [halves.get(mark, (False, False)) for mark in line]
        rows += [[pair[0] for pair in pairs], [pair[1] for pair in pairs]]
    assert [row[4:-4] for row in rows[4 : 4 + len(code)]] == code


def test_the_phone_gets_a_link_that_works_once(
    chassis: Any, project_root: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    drawn: list[str] = []
    monkeypatch.setattr(pair_cli.qr, "matrix", lambda text: drawn.append(text) or [[True]])
    from kdx_core.cli.entry import main

    from .test_ipc import base_args

    argv = [*base_args(project_root), "ui", "pair", "--host", "192.168.1.20"]
    assert main(argv) == 0
    out = capsys.readouterr().out
    (link,) = set(drawn)
    assert link.startswith("http://192.168.1.20:") and "#login=" in link
    assert link not in out, "the code is on the screen, not the link too"
    code = link.split("#login=")[1]
    assert _redeem(chassis, code)[0] == 200
    assert _redeem(chassis, code)[0] == 401


def test_a_daemon_only_this_machine_reaches_says_so(chassis: Any, project_root: Path) -> None:
    done = _kdx(project_root, "ui", "pair")
    assert done.returncode != 0
    assert "core.ipc.host" in done.stdout + done.stderr


def test_a_name_nobody_has_shows_no_code(chassis: Any, project_root: Path) -> None:
    done = _kdx(project_root, "ui", "pair", "--host", "192.168.1.20", "--user", "nobody")
    assert done.returncode != 0
    assert "no user named" in done.stdout + done.stderr
    assert "\u2588" not in done.stdout


def test_without_a_daemon(project_root: Path) -> None:
    done = _kdx(project_root, "ui", "pair")
    assert done.returncode != 0
