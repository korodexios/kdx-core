"""Small promises the documentation makes and nothing held: names, the reload switch, refusals."""

from __future__ import annotations

import os
import signal
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from kdx_core.kernel import caller_check
from kdx_core.kernel.ipc_hosts import origin_refusal
from kdx_core.kernel.project import project_identity
from kdx_core.security import age

from .test_console_token import TOKEN, TOKEN_HEADER, build, call


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        ({"core.name": "kdx"}, "shop"),
        ({}, "shop"),
        ({"core.name": "tills"}, "tills"),
        ({"core.name": "kdx", "core.project.name": "stock"}, "stock"),
    ],
)
def test_a_project_without_a_name_is_called_after_its_folder(
    tmp_path: Path, config: dict[str, Any], expected: str
) -> None:
    """Every seeded project was 'kdx', so all of them shared one folder of proposals."""
    assert project_identity(config, tmp_path / "shop").name == expected


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no SIGHUP")
@pytest.mark.parametrize("wanted", [True, False])
def test_the_sighup_switch_is_obeyed(project_root: Path, wanted: bool) -> None:
    chassis = build(project_root, **{"core.reload.sighup": wanted})
    before = signal.getsignal(signal.SIGHUP)
    try:
        chassis.signals.install()
        os.kill(os.getpid(), signal.SIGHUP)  # with the switch off the process must survive it too
        assert chassis.signals.reload_count == int(wanted)
        chassis.signals.request_reload()  # 'kdx reload' works either way
        assert chassis.signals.reload_count == int(wanted) + 1
    finally:
        chassis.signals.uninstall()
        signal.signal(signal.SIGHUP, before)
        chassis.shutdown()


def test_guessing_tokens_is_slowed_down(project_root: Path) -> None:
    chassis = build(project_root)
    try:
        seen = [
            call(chassis, "GET", "/api/v1/status", {TOKEN_HEADER: f"guess-{n}"})[0]
            for n in range(caller_check.GUESS_LIMIT + 1)
        ]
        assert seen[:-1] == [401] * caller_check.GUESS_LIMIT and seen[-1] == 429
        later = time.monotonic() + caller_check.GUESS_WINDOW + 1
        assert caller_check.throttled(chassis.ipc, "127.0.0.1") > 0
        assert caller_check.throttled(chassis.ipc, "127.0.0.1", now=later) == 0, "it ends"
    finally:
        chassis.shutdown()


def test_a_changed_header_of_an_encrypted_file_is_refused(tmp_path: Path) -> None:
    secret = age.new_identity()
    plain, sealed, opened = (tmp_path / name for name in ("plain", "sealed", "opened"))
    plain.write_bytes(b"rows")
    age.encrypt_file(plain, sealed, age.recipient_text(secret))
    head, mark, rest = sealed.read_bytes().partition(b"\n--- ")
    sealed.write_bytes(head + b"\n-> other stanza\n" + mark + rest)
    with pytest.raises(age.AgeError, match="header was changed"):
        age.decrypt_file(sealed, opened, secret)
    assert not opened.exists()


def test_the_doctor_reports_a_damaged_queue_file(project_root: Path, capsys: Any) -> None:
    from kdx_core.cli.entry import main

    store = project_root / "data" / "jobs" / "queue.sqlite3"
    command = ["--home", str(project_root), "--no-log-file", "doctor", "--json"]
    main(command)
    assert "cannot be read" not in capsys.readouterr().out
    assert not store.exists() or store.stat().st_size  # looking makes no empty file
    store.parent.mkdir(parents=True, exist_ok=True)
    for name in ("queue.sqlite3-wal", "queue.sqlite3-shm"):
        (store.parent / name).unlink(missing_ok=True)
    store.write_bytes(b"garbage" * 200)
    assert main(command) == 1
    assert "queue.sqlite3 cannot be read" in capsys.readouterr().out


def test_another_port_of_this_machine_is_another_origin() -> None:
    assert origin_refusal("http://127.0.0.1:8000", "127.0.0.1:8000") is None
    assert origin_refusal("http://127.0.0.1:9000", "127.0.0.1:8000") is not None
    assert origin_refusal("http://127.0.0.1", "127.0.0.1:8000") is not None


def test_a_listed_origin_never_acts_with_the_session_cookie(project_root: Path) -> None:
    app = "https://app.example.test"
    chassis = build(project_root, **{"core.ipc.cors_origins": [app]})
    try:
        _, body, _ = call(chassis, "POST", "/api/v1/ui/login-code", {TOKEN_HEADER: TOKEN}, {})
        _, _, answer = call(chassis, "POST", "/api/v1/ui/login", {}, {"code": body["code"]})
        cookie = {"Cookie": answer.headers["Set-Cookie"].split(";")[0]}
        assert call(chassis, "GET", "/api/v1/jobs", cookie)[0] == 200
        assert call(chassis, "GET", "/api/v1/jobs", {**cookie, "Origin": app})[0] == 401
    finally:
        chassis.shutdown()
