"""Attacks on password sign-in and the first account, against one real 'kdx run' daemon.

The daemon listens on every address so a request can come from afar (this machine's own LAN
address, which is no loopback) as well as from loopback. Nobody can administer at start: the
first tests try to take the first account, then one local setup makes the admin and the rest
attack passwords, sessions and what the daemon writes down. Every secret below is invented.
"""

from __future__ import annotations

import http.client
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pytest

KDX = str(Path(sys.executable).parent / "kdx")
EVIL = "http://evil.example"
JSON = {"Content-Type": "application/json"}
SETUP = "/api/v1/ui/setup"
LOGIN = "/api/v1/ui/password-login"
CHANGE = "/api/v1/ui/password"
ADMIN, ADMIN_PASSWORD = "keeper", f"Lantern-{secrets.token_hex(8)}"  # new on every run
READER = "reader"
CURRENT = {READER: f"Copper-{secrets.token_hex(8)}"}  # the reader's password as tests change it
SECRETS = {ADMIN_PASSWORD, *CURRENT.values()}
"""Every password this file sends; none may be found in anything the daemon writes or sends."""


def _secret(text: str) -> str:
    SECRETS.add(text)
    return text


def _lan_address() -> str:
    """Return this machine's own non-loopback IPv4 address, '' when it has none."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # TEST-NET-1: nothing is sent, a route is chosen
            address = str(probe.getsockname()[0])
        except OSError:
            return ""
    return "" if address.startswith("127.") or address == "0.0.0.0" else address


def _from(n: int) -> str:
    """Return 127.0.0.n to send from, so one test's limiter waits stay its own.

    The test skips when this machine lacks the address: sending from 127.0.0.1 instead would
    carry one test's wrong tries into the next through the per-address limiter.
    """
    address = f"127.0.0.{n}"
    if not _can_bind(address):
        pytest.skip(
            f"needs loopback alias {address}; on macOS: sudo ifconfig lo0 alias {address} up"
        )
    return address


def _can_bind(address: str) -> bool:
    with socket.socket() as probe:
        try:
            probe.bind((address, 0))
        except OSError:
            return False
    return True


@dataclass
class Daemon:
    base: Path
    root: Path
    port: int
    env: dict[str, str]
    lan: str
    token: str = ""
    events: list[bytes] = field(default_factory=list)

    def request(
        self,
        method: str,
        path: str,
        body: object = None,
        headers: dict[str, str] | None = None,
        *,
        host: str = "127.0.0.1",
        source: str = "",
    ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection(
            host, self.port, timeout=30, source_address=(source, 0) if source else None
        )
        try:
            data = None if body is None else json.dumps(body).encode()
            conn.request(method, path, body=data, headers={**JSON, **(headers or {})})
            answer = conn.getresponse()
            return answer.status, {k.lower(): v for k, v in answer.getheaders()}, answer.read()
        finally:
            conn.close()

    def kdx(self, *argv: str, stdin: str = "") -> str:
        done = subprocess.run(
            [KDX, "--home", str(self.root), "--no-log-file", *argv],
            capture_output=True,
            text=True,
            input=stdin,
            env=self.env,
            check=False,
            timeout=60,
        )
        return done.stdout + done.stderr

    def sign_in(self, name: str, password: str, source: str = "") -> tuple[int, str]:
        code, headers, _ = self.request(
            "POST", LOGIN, {"name": name, "password": password}, source=source
        )
        return code, headers.get("set-cookie", "").split(";")[0]

    def status(self, cookie: str) -> int:
        return self.request("GET", "/api/v1/status", headers={"Cookie": cookie})[0]


def _no_start(process: subprocess.Popen[bytes], output: Path) -> str:
    """Stop a daemon that never came up; say how it ended and what it printed."""
    code = process.poll()
    if code is None:
        process.kill()
        process.wait(timeout=30)
        ending = "still running after 30 s, killed"
    else:
        ending = f"exited with code {code}"
    printed = output.read_text(encoding="utf-8", errors="replace").strip() or "(nothing)"
    return f"the daemon did not start ({ending}); it printed:\n{printed}"


@pytest.fixture(scope="module")
def daemon(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Daemon]:
    lan = _lan_address()
    if not lan:
        pytest.skip("no non-loopback address to come from afar")
    base = tmp_path_factory.mktemp("attack-signin")
    root = base / "target"
    env = {**os.environ, "XDG_CONFIG_HOME": str(base / "xdg"), "BROWSER": "true"}
    init = ("init", "target", "--path", str(root), "--ui", "static")
    subprocess.run(
        [KDX, "--home", str(base), "--no-log-file", "--yes", *init],
        check=True,
        env=env,
        capture_output=True,
        timeout=120,
    )
    (root / "kdx.local.yml").write_text(
        "core:\n  ipc:\n    host: 0.0.0.0\n    port: 0\n", encoding="utf-8"
    )
    with (base / "daemon.out").open("wb") as out:
        process = subprocess.Popen(  # the log file stays on: it is searched for secrets
            [KDX, "--home", str(root), "run"], env=env, stdout=out, stderr=subprocess.STDOUT
        )
    discovery = root / "var" / "chassis.ipc"
    for _ in range(150):
        if process.poll() is not None:
            break
        if discovery.exists():
            try:
                port = int(json.loads(discovery.read_text(encoding="utf-8"))["port"])
                with socket.create_connection(("127.0.0.1", port), timeout=1):
                    break
            except (OSError, ValueError, KeyError):
                pass
        time.sleep(0.2)
    else:
        pytest.fail(_no_start(process, base / "daemon.out"))
    if process.poll() is not None:
        pytest.fail(_no_start(process, base / "daemon.out"))
    try:
        yield Daemon(base, root, port, env, lan)
    finally:
        process.terminate()
        process.wait(timeout=30)


@pytest.fixture(scope="module")
def admin(daemon: Daemon) -> Daemon:
    """Make the first admin locally (no code), then a viewer with a password."""
    code, _, body = daemon.request("POST", SETUP, {"name": ADMIN, "password": ADMIN_PASSWORD})
    assert code == 201, body
    daemon.token = json.loads(body)["token"]
    daemon.kdx("users", "add", READER, "--role", "viewer", "--json")
    out = daemon.kdx("users", "passwd", READER, "--password-stdin", stdin=CURRENT[READER] + "\n")
    assert "password of" in out, out
    return daemon


def _reader() -> dict[str, str]:
    return {"name": READER, "password": CURRENT[READER]}


def _no_admin_yet(daemon: Daemon) -> None:
    users = daemon.root / "data" / "users.json"
    assert not users.exists() or '"admin"' not in users.read_text(encoding="utf-8")


# -- the first account ------------------------------------------------------------------


def test_setup_from_afar_without_the_code_is_refused(daemon: Daemon) -> None:
    password = _secret("Granite-Willow-3306")
    for extra in ({}, {"code": "000000"}):
        code, _, body = daemon.request(
            "POST",
            SETUP,
            {"name": "intruder", "password": password, **extra},
            headers={"Host": f"{daemon.lan}:{daemon.port}"},
            host=daemon.lan,
        )
        assert code == 403, (extra, body)
    _no_admin_yet(daemon)


def test_setup_through_a_same_host_proxy_without_the_code_is_refused(daemon: Daemon) -> None:
    # Wrong codes share one limiter key: these and the tries from afar stay within the free 5.
    password = _secret("Harbor-Thistle-5150")
    for headers in (
        {"X-Forwarded-For": "203.0.113.7"},
        {"Forwarded": "for=203.0.113.7"},
        {"Host": f"{daemon.lan}:{daemon.port}"},  # a proxy that forwards only the Host
    ):
        code, _, body = daemon.request(
            "POST",
            SETUP,
            {"name": "intruder", "password": password},
            headers=headers,
            source=_from(14),
        )
        assert code == 403, (headers, body)
    _no_admin_yet(daemon)


SIMPLE_POSTS = ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data; b=x", "")
"""Body types a browser sends cross-site without asking first (no CORS preflight)."""


def test_a_foreign_origin_or_a_simple_post_cannot_make_the_admin(daemon: Daemon) -> None:
    password = _secret("Saffron-Glacier-7781")
    tries = [({"Origin": EVIL}, 403)] + [({"Content-Type": kind}, 415) for kind in SIMPLE_POSTS]
    for headers, refused in tries:
        code, _, body = daemon.request(
            "POST", SETUP, {"name": "intruder", "password": password}, headers=headers
        )
        assert code == refused, (headers, body)
    _no_admin_yet(daemon)


def test_setup_after_the_first_admin_is_409(admin: Daemon) -> None:
    password = _secret("Juniper-Canyon-6402")
    for headers, host in (({}, "127.0.0.1"), ({"Host": f"{admin.lan}:{admin.port}"}, admin.lan)):
        code, _, body = admin.request(
            "POST", SETUP, {"name": "second", "password": password}, headers=headers, host=host
        )
        assert code == 409, body
    assert admin.sign_in(ADMIN, ADMIN_PASSWORD)[0] == 200


# -- passwords ----------------------------------------------------------------------------


def test_password_guessing_hits_429(admin: Daemon) -> None:
    guesser = _from(12)  # its own address, so the other tests are not held back
    admin.kdx("users", "add", "target", "--role", "viewer", "--json")
    right = _secret("Walnut-Ember-2290")
    admin.kdx("users", "passwd", "target", "--password-stdin", stdin=right + "\n")
    codes = [admin.sign_in("target", _secret(f"guess-{n:04d}-x"), guesser)[0] for n in range(8)]
    assert codes[:5] == [401] * 5, codes
    assert codes[-1] == 429, codes
    code, headers, _ = admin.request(
        "POST", LOGIN, {"name": "target", "password": right}, source=guesser
    )
    assert code == 429 and int(headers["retry-after"]) > 0, "a right guess must not stand out"


def test_unknown_and_known_names_get_the_same_401(admin: Daemon) -> None:
    wrong = _secret("Velvet-Comet-1188")
    answers = [
        admin.request("POST", LOGIN, {"name": name, "password": wrong}, source=_from(13))
        for name in (READER, "nobody-here", ADMIN)
    ]
    assert {(code, body) for code, _, body in answers} == {(401, answers[0][2])}, answers
    assert len({tuple(sorted(set(h) - {"date"})) for _, h, _ in answers}) == 1


def test_a_foreign_origin_or_a_simple_post_cannot_sign_in_or_change(admin: Daemon) -> None:
    _, cookie = admin.sign_in(READER, CURRENT[READER])
    new = _secret("Mosaic-Prairie-3370")
    tries = [({"Origin": EVIL}, 403)] + [({"Content-Type": kind}, 415) for kind in SIMPLE_POSTS]
    for headers, refused in tries:
        code, answer, _ = admin.request("POST", LOGIN, _reader(), headers=headers)
        assert (code, "set-cookie" in answer) == (refused, False), headers
        code, _, _ = admin.request(
            "POST",
            CHANGE,
            {"old": CURRENT[READER], "new": new},
            headers={"Cookie": cookie, **headers},
        )
        assert code == refused, headers
    assert admin.sign_in(READER, CURRENT[READER])[0] == 200, "the password is unchanged"
    utf8 = {"Content-Type": "application/json; charset=utf-8"}
    assert admin.request("POST", LOGIN, _reader(), headers=utf8)[0] == 200, "a charset is fine"


def test_a_password_change_needs_the_right_old_one(admin: Daemon) -> None:
    source = _from(15)
    code, cookie = admin.sign_in(READER, CURRENT[READER], source)
    assert code == 200 and admin.status(cookie) == 200, "the session works: a 401 is the route's"
    for old in (_secret("Bramble-Quartz-8804"), "", CURRENT[READER] + "x"):
        code, _, body = admin.request(
            "POST",
            CHANGE,
            {"old": old, "new": _secret("Tundra-Saddle-4471")},
            headers={"Cookie": cookie},
            source=source,
        )
        assert (code, json.loads(body)) == (401, {"error": "wrong password"}), old
    assert admin.sign_in(READER, CURRENT[READER], source)[0] == 200, "the password is unchanged"


def test_a_session_ends_when_the_password_changes(admin: Daemon) -> None:
    source = _from(16)
    _, kept = admin.sign_in(READER, CURRENT[READER], source)
    _, asking = admin.sign_in(READER, CURRENT[READER], source)
    assert admin.status(kept) == 200 and admin.status(asking) == 200, "both work before"
    new = _secret("Orchid-Basalt-6625")
    code, headers, body = admin.request(
        "POST",
        CHANGE,
        {"old": CURRENT[READER], "new": new},
        headers={"Cookie": asking},
        source=source,
    )
    assert code == 200, body
    fresh = headers["set-cookie"].split(";")[0]
    assert admin.status(kept) == 401 and admin.status(asking) == 401
    assert admin.status(fresh) == 200
    CURRENT[READER] = new
    assert admin.sign_in(READER, CURRENT[READER], source)[0] == 200
    terminal = _secret("Cobalt-Fennel-5093")
    admin.kdx("users", "passwd", READER, "--password-stdin", stdin=terminal + "\n")
    assert admin.status(fresh) == 401, "'kdx users passwd' ends the sessions too"
    CURRENT[READER] = terminal


def test_a_password_typed_into_the_argument_list_is_refused(admin: Daemon) -> None:
    typed = _secret(f"Typed-{secrets.token_hex(8)}")
    bearer = {"Authorization": f"Bearer {admin.token}"}
    for argv in (["typed-user", "--password", typed], [READER, f"--password={typed}"]):
        command = "ui users add" if argv[0] == "typed-user" else "ui users passwd"
        body = {"command": command, "args": {"argv": argv}}
        code, _, answer = admin.request("POST", "/api/v1/rpc", body, headers=bearer)
        assert code >= 400 or json.loads(answer)["result"]["exit_code"] != 0, answer
        assert typed.encode() not in answer
    assert "typed-user" not in (admin.root / "data" / "users.json").read_text(encoding="utf-8")
    assert admin.sign_in(READER, typed)[0] == 401
    assert admin.sign_in(READER, CURRENT[READER])[0] == 200, "the password is unchanged"


# -- what the daemon writes and sends -------------------------------------------------------


def _feed(admin: Daemon, stop: threading.Event) -> None:
    conn = http.client.HTTPConnection("127.0.0.1", admin.port, timeout=2)
    conn.request("GET", "/api/v1/events", headers={"Authorization": f"Bearer {admin.token}"})
    answer = conn.getresponse()
    while not stop.is_set():
        try:
            line = answer.fp.readline()
        except TimeoutError:
            continue
        if line:
            admin.events.append(line)
    conn.close()


def _unpacked(folder: Path, into: Path) -> Iterator[Path]:
    """Yield every file under *folder*, archives unpacked into *into* first."""
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        if path.name.endswith((".tar", ".tar.gz", ".tgz", ".zip")):
            target = into / path.name
            shutil.unpack_archive(path, target)
            yield from _unpacked(target, into / f"{path.name}.in")
        else:
            yield path


def _found(paths: Iterator[Path]) -> list[tuple[str, str]]:
    hits = []
    for path in paths:
        if path.is_file() and not path.is_symlink():
            data = path.read_bytes()
            hits += [(str(path), s) for s in SECRETS if s.encode() in data]
    return hits


def test_no_password_reaches_logs_events_users_or_a_backup(admin: Daemon, tmp_path: Path) -> None:
    stop = threading.Event()
    reader = threading.Thread(target=_feed, args=(admin, stop), daemon=True)
    reader.start()
    time.sleep(0.5)
    source = _from(17)
    assert admin.sign_in(READER, CURRENT[READER], source)[0] == 200
    assert admin.sign_in(READER, _secret("Ripple-Cedar-2741"), source)[0] == 401
    for _ in range(50):
        if b"ui.sign_in" in b"".join(admin.events):
            break
        time.sleep(0.1)
    stop.set()
    reader.join(timeout=5)
    events = b"".join(admin.events)
    assert b"ui.sign_in" in events, "the feed carried the sign-ins"
    assert not [s for s in SECRETS if s.encode() in events]
    users = (admin.root / "data" / "users.json").read_text(encoding="utf-8")
    assert "scrypt" in users or "password_hash" in users
    assert list((admin.root / "var" / "log").rglob("*")), "the daemon writes a log file"
    assert _found(admin.base.rglob("*")) == []  # the project, its logs and the terminal output
    out = admin.kdx("backup", "run", "--dest", str(tmp_path / "copies"), "--yes")
    copied = list(_unpacked(tmp_path / "copies", tmp_path / "unpacked"))
    assert any(p.name == "users.json" for p in copied), out[-300:]
    assert _found(iter(copied)) == []
    assert (admin.root / "data" / "owner.key").is_file(), "the daemon made the owner key"
    assert not [p for p in copied if p.name.startswith(("owner.key", "session.key"))], copied
