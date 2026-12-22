"""Opening the console to the network is a choice: the warning, and the first account at init."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from kdx_core.cli import first_account_prompt as prompt
from kdx_core.cli.entry import main
from kdx_core.constants import ExitCode
from kdx_core.kernel.user_passwords import has_admin
from kdx_core.kernel.users import USERS_FILE_NAME, UserStore

PASSWORD = "correct horse battery"
WARNING = "Everyone on your network can open this console."
HINT = "kdx users add NAME --role admin --password"


def init_args(tmp_path: Path, *extra: str) -> list[str]:
    return [
        "--home", str(tmp_path), "--no-log-file", "--no-color", "--yes",
        "init", "lan_app", "--path", str(tmp_path / "lan_app"), *extra,
    ]  # fmt: skip


def users_of(tmp_path: Path) -> UserStore:
    return UserStore(tmp_path / "lan_app" / "data" / USERS_FILE_NAME)


def test_lan_init_with_flags_creates_the_admin(capsys, monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(PASSWORD + "\n"))
    args = init_args(tmp_path, "--ipc-host", "0.0.0.0", "--admin", "alice", "--password-stdin")
    assert main(args) == int(ExitCode.SUCCESS)
    out = capsys.readouterr().out
    assert WARNING in out
    assert PASSWORD not in out
    user = users_of(tmp_path).get("alice")
    assert user is not None and user.role == "admin" and user.password_hash
    assert "host: 0.0.0.0" in (tmp_path / "lan_app" / "kdx.yml").read_text(encoding="utf-8")
    assert "token" in out


def test_lan_init_without_flags_prints_the_hint_and_creates_nobody(capsys, tmp_path: Path) -> None:
    assert main(init_args(tmp_path, "--ipc-host", "0.0.0.0")) == int(ExitCode.SUCCESS)
    out = capsys.readouterr().out
    assert WARNING in out and HINT in out
    assert not has_admin(users_of(tmp_path))


def test_loopback_init_says_nothing_about_the_network(capsys, tmp_path: Path) -> None:
    assert main(init_args(tmp_path)) == int(ExitCode.SUCCESS)
    out = capsys.readouterr().out
    assert WARNING not in out and HINT not in out
    assert "host: 127.0.0.1" in (tmp_path / "lan_app" / "kdx.yml").read_text(encoding="utf-8")


def test_a_weak_password_fails_but_keeps_the_project(capsys, monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO("short\n"))
    args = init_args(tmp_path, "--ipc-host", "0.0.0.0", "--admin", "alice", "--password-stdin")
    assert main(args) == int(ExitCode.ERROR)
    assert HINT in capsys.readouterr().out
    assert (tmp_path / "lan_app" / "kdx.yml").is_file()
    assert not has_admin(users_of(tmp_path))


def config_set(tmp_path: Path, value: str) -> list[str]:
    return ["--home", str(tmp_path), "--no-log-file", "--no-color", "--yes",
            "config", "set", "core.ipc.host", value]  # fmt: skip


def test_config_set_warns_for_a_network_host_only(capsys, tmp_path: Path) -> None:
    assert main(config_set(tmp_path, "0.0.0.0")) == int(ExitCode.SUCCESS)
    assert WARNING in capsys.readouterr().out
    assert main(config_set(tmp_path, "127.0.0.1")) == int(ExitCode.SUCCESS)
    assert WARNING not in capsys.readouterr().out


@pytest.mark.parametrize(
    ("host", "loopback"),
    [("127.0.0.1", True), ("::1", True), ("localhost", True), ("0.0.0.0", False), ("::", False),
     ("192.168.1.5", False), ("example.org", False)],
)  # fmt: skip
def test_loopback_hosts(host: str, loopback: bool, capsys) -> None:
    assert prompt.is_loopback(host) is loopback
    prompt.announce_lan(host)
    assert (WARNING in capsys.readouterr().out) is (not loopback)


def test_interactive_first_account_asks_name_and_password_twice(
    capsys, monkeypatch, tmp_path: Path
) -> None:
    store = UserStore(tmp_path / USERS_FILE_NAME)
    answers = iter(["Bad Name", "bob"])
    monkeypatch.setattr("builtins.input", lambda *_: next(answers))
    monkeypatch.setattr("sys.stdin", type("T", (io.StringIO,), {"isatty": lambda self: True})())
    passwords = iter([PASSWORD, PASSWORD])
    monkeypatch.setattr("getpass.getpass", lambda *_: next(passwords))
    assert prompt.prompt_first_account(store, True, "", False) == 0
    assert store.get("bob") is not None and has_admin(store)
    assert json.dumps(capsys.readouterr().out).count(PASSWORD) == 0


def test_interactive_default_name_is_the_os_user(monkeypatch, tmp_path: Path) -> None:
    store = UserStore(tmp_path / USERS_FILE_NAME)
    monkeypatch.setattr("getpass.getuser", lambda: "carol")
    monkeypatch.setattr("builtins.input", lambda *_: "")
    monkeypatch.setattr("sys.stdin", type("T", (io.StringIO,), {"isatty": lambda self: True})())
    passwords = iter([PASSWORD, PASSWORD])
    monkeypatch.setattr("getpass.getpass", lambda *_: next(passwords))
    assert prompt.prompt_first_account(store, True, "", False) == 0
    assert store.get("carol") is not None


def test_existing_admin_is_left_alone(capsys, tmp_path: Path) -> None:
    store = UserStore(tmp_path / USERS_FILE_NAME)
    store.add("dana", "admin", PASSWORD)
    assert prompt.prompt_first_account(store, False, "erin", True) == 0
    assert store.get("erin") is None


def test_console_choice_only_asked_when_interactive(monkeypatch) -> None:
    class Ux:
        def __init__(self, on: bool, pick: int) -> None:
            self.on, self.pick = on, pick

        def is_interactive(self) -> bool:
            return self.on

        def ask_choice(self, label, options, *, default=""):
            return options[self.pick]

    assert prompt.choose_console_host(Ux(False, 1), "") == "127.0.0.1"
    assert prompt.choose_console_host(Ux(True, 0), "") == "127.0.0.1"
    assert prompt.choose_console_host(Ux(True, 1), "") == "0.0.0.0"
    assert prompt.choose_console_host(Ux(True, 1), "10.0.0.5") == "10.0.0.5"


@pytest.mark.parametrize(
    "host",
    [
        "0.0.0.0\nauth: false",
        "host # x",
        "fe80::1%a\nauth: false",
        "fe80::1%x y",
        "fe80::1%a#b",
        "fe80::1%",
        "fe80::1%" + "z" * 65,
        "1.2.3.4%eth0",
        "a\tb",
        "a\x00b",
        "a b",
        "x-.org",
        "x" * 254,
    ],
)
def test_a_bad_host_is_refused_and_nothing_is_written(host: str, capsys, tmp_path: Path) -> None:
    assert main(init_args(tmp_path, "--ipc-host", host)) == int(ExitCode.ERROR)
    out = capsys.readouterr().out
    assert "not a usable address" in out
    assert "\nauth: false" not in out
    assert not (tmp_path / "lan_app").exists()


@pytest.mark.parametrize(
    "host", ["0.0.0.0", "::", "fe80::1%eth0", "192.168.1.5", "my-host.example.org", "box"]
)
def test_usable_hosts_pass(host: str) -> None:
    assert prompt.valid_host(host)


def test_interactive_init_end_to_end(capsys, monkeypatch, tmp_path: Path) -> None:
    answers = iter(["2", "frank"])
    monkeypatch.setattr("builtins.input", lambda *_: next(answers))
    monkeypatch.setattr("sys.stdin", type("T", (io.StringIO,), {"isatty": lambda self: True})())
    passwords = iter([PASSWORD, PASSWORD])
    monkeypatch.setattr("getpass.getpass", lambda *_: next(passwords))
    args = ["--home", str(tmp_path), "--no-log-file", "--no-color", "init", "lan_app",
            "--path", str(tmp_path / "lan_app"), "--author", "Zed", "--ecosystem", "python",
            "--minimal"]  # fmt: skip
    assert main(args) == int(ExitCode.SUCCESS)
    out = capsys.readouterr().out
    assert "devices on my network" in out and WARNING in out and PASSWORD not in out
    user = users_of(tmp_path).get("frank")
    assert user is not None and user.role == "admin" and user.password_hash
    assert "host: 0.0.0.0" in (tmp_path / "lan_app" / "kdx.yml").read_text(encoding="utf-8")
