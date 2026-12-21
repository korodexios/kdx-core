"""Attacks against a real daemon: one 'kdx run' process on 127.0.0.1, hit from outside.

Each test is an attack a stranger, a browser page or a low-role token could try. The daemon
runs as a subprocess of a project 'kdx init --ui static' made, with named users (viewer,
operator, admin), so nothing here is mocked: the answers are what a client on the wire gets.
"""

from __future__ import annotations

import http.client
import json
import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

KDX = str(Path(sys.executable).parent / "kdx")
EVIL = "http://evil.example"
CANARY = b"kdx-canary-outside-the-mount"


@dataclass
class Daemon:
    root: Path
    port: int
    tokens: dict[str, str]
    env: dict[str, str]

    def request(
        self,
        method: str,
        path: str,
        body: bytes | str | None = None,
        headers: dict[str, str] | None = None,
        source: str = "",
    ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection(
            "127.0.0.1", self.port, timeout=10, source_address=(source, 0) if source else None
        )
        try:
            data = body.encode() if isinstance(body, str) else body
            conn.request(method, path, body=data, headers=headers or {})
            answer = conn.getresponse()
            return answer.status, {k.lower(): v for k, v in answer.getheaders()}, answer.read()
        finally:
            conn.close()

    def auth(self, role: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.tokens[role]}"}

    def kdx(self, *argv: str) -> str:
        done = subprocess.run(
            [KDX, "--home", str(self.root), "--no-log-file", *argv],
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
            timeout=60,
        )
        return done.stdout + done.stderr

    def cookie(self, role: str) -> str:
        code, _, body = self.request(
            "POST",
            "/api/v1/ui/login-code",
            "{}",
            {**self.auth(role), "Content-Type": "application/json"},
        )
        assert code == 200, body
        login = json.loads(body)["code"]
        code, headers, body = self.request(
            "POST",
            "/api/v1/ui/login",
            json.dumps({"code": login}),
            {"Content-Type": "application/json"},
        )
        assert code == 200, body
        return headers["set-cookie"].split(";")[0]


@pytest.fixture(scope="module")
def daemon(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Daemon]:
    base = tmp_path_factory.mktemp("attack")
    root = base / "target"
    env = {**os.environ, "XDG_CONFIG_HOME": str(base / "xdg"), "BROWSER": "true"}
    subprocess.run(
        [
            KDX,
            "--home",
            str(base),
            "--no-log-file",
            "--yes",
            "init",
            "target",
            "--path",
            str(root),
            "--ui",
            "static",
        ],
        check=True,
        env=env,
        capture_output=True,
        timeout=120,
    )
    (root / "kdx.local.yml").write_text(
        "core:\n  ipc:\n    host: 127.0.0.1\n    port: 0\n", encoding="utf-8"
    )
    (base / "outside.txt").write_bytes(CANARY)  # a file next to the project, never served
    (root / "web" / "leak.txt").symlink_to(base / "outside.txt")
    (root / "web" / "root").symlink_to("/")
    tokens = {}
    for role in ("viewer", "contributor", "operator", "admin"):
        out = subprocess.run(
            [
                KDX,
                "--home",
                str(root),
                "--no-log-file",
                "users",
                "add",
                role,
                "--role",
                role,
                "--json",
            ],
            capture_output=True,
            text=True,
            env=env,
            check=True,
            timeout=60,
        ).stdout
        tokens[role] = json.loads(out)["token"]
    process = subprocess.Popen(
        [KDX, "--home", str(root), "--no-log-file", "run"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    discovery = root / "var" / "chassis.ipc"
    for _ in range(150):
        if discovery.exists():
            try:
                port = int(json.loads(discovery.read_text(encoding="utf-8"))["port"])
                with socket.create_connection(("127.0.0.1", port), timeout=1):
                    break
            except (OSError, ValueError, KeyError):
                pass
        time.sleep(0.2)
    else:
        process.kill()
        pytest.fail("the daemon did not start")
    try:
        yield Daemon(root, port, tokens, env)
    finally:
        process.terminate()
        process.wait(timeout=30)


# -- browser: Host, Origin, DNS rebinding, CORS, CSRF ------------------------------------


def test_dns_rebinding_host_is_refused(daemon: Daemon) -> None:
    for host in ("evil.example", f"evil.example:{daemon.port}", "127.0.0.1.nip.io"):
        code, _, _ = daemon.request(
            "GET", "/api/v1/status", headers={**daemon.auth("admin"), "Host": host}
        )
        assert code in (400, 403, 421), host


def test_a_foreign_origin_cannot_post_with_the_cookie(daemon: Daemon) -> None:
    cookie = daemon.cookie("admin")
    body = json.dumps({"command": "users list", "args": {}})
    for kind in ("text/plain", "application/json", "application/x-www-form-urlencoded"):
        code, _, _ = daemon.request(
            "POST", "/api/v1/rpc", body, {"Cookie": cookie, "Origin": EVIL, "Content-Type": kind}
        )
        assert code == 403, kind


def test_cors_preflight_from_a_foreign_origin_is_not_granted(daemon: Daemon) -> None:
    code, headers, _ = daemon.request(
        "OPTIONS", "/api/v1/rpc", headers={"Origin": EVIL, "Access-Control-Request-Method": "POST"}
    )
    assert code in (403, 404, 405) or "access-control-allow-origin" not in headers
    code, headers, _ = daemon.request(
        "GET", "/api/v1/status", headers={**daemon.auth("viewer"), "Origin": EVIL}
    )
    assert headers.get("access-control-allow-origin") in (None, "")


def test_csrf_text_plain_without_origin_still_needs_a_token_or_same_site(daemon: Daemon) -> None:
    code, _, _ = daemon.request(
        "POST", "/api/v1/rpc", json.dumps({"command": "users list"}), {"Content-Type": "text/plain"}
    )
    assert code == 401


# -- roles and guessing -------------------------------------------------------------------

CLIMB_REFUSED = (403, 404)  # 404: the command is not offered over the wire at all


@pytest.mark.parametrize(
    ("role", "method", "path", "body"),
    [
        ("viewer", "POST", "/api/v1/rpc", {"command": "users add", "args": {"argv": ["x"]}}),
        ("viewer", "POST", "/api/v1/shutdown", {}),
        ("contributor", "POST", "/api/v1/rpc", {"command": "heartbeat status"}),
        ("operator", "POST", "/api/v1/ui/config/edit", {"set": {"core.log.level": "DEBUG"}}),
        (
            "viewer",
            "POST",
            "/api/v1/ui/config/edit",
            {"set": {"core.ui.show_fields": ["tickets/queue:id"]}},
        ),
        (
            "operator",
            "POST",
            "/api/v1/ui/config/edit",
            {"set": {"core.ui.show_fields": ["tickets/queue:id"]}},
        ),
        ("operator", "POST", "/api/v1/rpc", {"command": "users add", "args": {"argv": ["x"]}}),
        ("operator", "POST", "/api/v1/ui/login-code", {"user": "admin"}),
    ],
)
def test_a_low_role_cannot_climb(
    daemon: Daemon, role: str, method: str, path: str, body: dict[str, Any]
) -> None:
    code, _, answer = daemon.request(
        method, path, json.dumps(body), {**daemon.auth(role), "Content-Type": "application/json"}
    )
    assert code in CLIMB_REFUSED or (
        code == 200 and json.loads(answer).get("ok") is False and "role" in answer.decode()
    ), (code, answer[:200])


def _can_bind(address: str) -> bool:
    with socket.socket() as probe:
        try:
            probe.bind((address, 0))
        except OSError:
            return False
    return True


def test_guessing_tokens_is_slowed_down(daemon: Daemon) -> None:
    guesser = "127.0.0.9"  # its own loopback address, so the other tests are not blocked
    if not _can_bind(guesser):  # macOS lo0 holds 127.0.0.1 alone until CI adds the alias
        pytest.skip(
            f"needs loopback alias {guesser}; on macOS: sudo ifconfig lo0 alias {guesser} up"
        )
    codes = [
        daemon.request(
            "GET", "/api/v1/status", source=guesser, headers={"Authorization": f"Bearer guess-{n}"}
        )[0]
        for n in range(40)
    ]
    assert 429 in codes, codes
    assert codes[-1] == 429, "blocked to the end of the window"
    blocked = daemon.request(
        "GET", "/api/v1/status", headers=daemon.auth("viewer"), source=guesser
    )[0]
    assert blocked == 429, "a right guess must not stand out while blocked"
    code, _, _ = daemon.request("GET", "/api/v1/status", headers=daemon.auth("viewer"))
    assert code == 200, "another address is not punished"


# -- sessions -------------------------------------------------------------------------------


def test_a_tampered_or_forged_session_is_refused(daemon: Daemon) -> None:
    name, value = daemon.cookie("viewer").split("=", 1)
    parts = value.split(".")
    longer = parts.copy()
    longer[3] = str(int(longer[3]) + 10 * 365 * 86_400)
    other = parts.copy()
    other[1] = "admin"
    forged = parts.copy()
    forged[-1] = "A" * len(parts[-1])
    for bad in (longer, other, forged):
        code, _, _ = daemon.request(
            "GET", "/api/v1/status", headers={"Cookie": f"{name}={'.'.join(bad)}"}
        )
        assert code == 401, bad


def test_a_session_dies_with_its_token(daemon: Daemon) -> None:
    cookie = daemon.cookie("contributor")
    assert daemon.request("GET", "/api/v1/status", headers={"Cookie": cookie})[0] == 200
    out = daemon.kdx("users", "rotate", "contributor", "--now", "--json")
    daemon.tokens["contributor"] = json.loads(out[out.index("{") :])["token"]
    assert daemon.request("GET", "/api/v1/status", headers={"Cookie": cookie})[0] == 401


def test_a_backup_does_not_carry_the_session_key(daemon: Daemon, tmp_path: Path) -> None:
    out = daemon.kdx("backup", "run", "--dest", str(tmp_path / "copies"), "--yes")
    copies = list((tmp_path / "copies").rglob("session.key*"))
    assert not copies, (copies, out[-300:])
    owner = list((tmp_path / "copies").rglob("owner.key*"))
    assert not owner, (owner, out[-300:])


# -- WebSocket --------------------------------------------------------------------------------


def _upgrade(daemon: Daemon, headers: dict[str, str]) -> int:
    base = {
        "Upgrade": "websocket",
        "Connection": "Upgrade",
        "Sec-WebSocket-Version": "13",
        "Sec-WebSocket-Key": "dGhlIHNhbXBsZSBub25jZQ==",
    }
    return daemon.request("GET", "/api/v1/ws", headers={**base, **headers})[0]


def test_websocket_cross_origin_hijack_is_refused(daemon: Daemon) -> None:
    cookie = daemon.cookie("viewer")
    assert _upgrade(daemon, {"Cookie": cookie, "Origin": EVIL}) == 403
    assert _upgrade(daemon, {"Sec-WebSocket-Protocol": "kdx.token.wrong"}) == 401
    good = _upgrade(daemon, {"Sec-WebSocket-Protocol": f"kdx.token.{daemon.tokens['viewer']}"})
    assert good == 101


# -- MCP --------------------------------------------------------------------------------------


def test_mcp_lists_and_runs_only_up_to_the_role(daemon: Daemon) -> None:
    headers = {
        **daemon.auth("viewer"),
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }

    def rpc(method: str, params: dict[str, Any]) -> dict[str, Any]:
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
        code, _, answer = daemon.request("POST", "/api/v1/mcp", body, headers)
        assert code == 200, answer
        return dict(json.loads(answer))

    rpc(
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "attack", "version": "0"},
        },
    )
    tools = rpc("tools/list", {})["result"]["tools"]
    names = {tool["name"] for tool in tools}
    assert names and not any("users" in name or "shutdown" in name for name in names), names
    answer = rpc("tools/call", {"name": "kdx_users_add", "arguments": {"name": "x"}})
    assert "error" in answer or answer["result"].get("isError"), answer


# -- webhooks -------------------------------------------------------------------------------


def test_inbound_webhooks_need_a_contributor_and_a_clean_name(daemon: Daemon) -> None:
    path = "/api/v1/webhooks/inbound?event=n8n.ok"
    assert daemon.request("POST", path, "{}", {"Content-Type": "application/json"})[0] == 401
    assert (
        daemon.request(
            "POST", path, "{}", {**daemon.auth("viewer"), "Content-Type": "application/json"}
        )[0]
        == 403
    )
    bad = "/api/v1/webhooks/inbound?event=../../core.shutdown"
    assert (
        daemon.request(
            "POST", bad, "{}", {**daemon.auth("contributor"), "Content-Type": "application/json"}
        )[0]
        == 400
    )


def test_a_webhook_signature_is_bound_to_body_and_time() -> None:
    from korodexios_core.modules.webhooks.module import sign, verify

    now = time.time()
    stamp = str(int(now))
    signature = sign("s3", stamp, b'{"a":1}')
    assert verify("s3", stamp, b'{"a":1}', signature, now=now)
    assert not verify("s3", stamp, b'{"a":2}', signature, now=now)
    assert not verify("s3", stamp, b'{"a":1}', signature, now=now + 3600), "replayed later"
    assert not verify("other", stamp, b'{"a":1}', signature, now=now)


# -- static files ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    [
        "/../../../../etc/passwd",
        "/%2e%2e/%2e%2e/%2e%2e/etc/passwd",
        "/..%2f..%2f..%2fetc/passwd",
        "/leak.txt",
        "/root/etc/passwd",
        "/ui/../../../etc/passwd",
        "/%00",
        "//etc/passwd",
    ],
)
def test_static_files_stay_inside_their_folder(daemon: Daemon, path: str) -> None:
    code, _, body = daemon.request("GET", path)
    assert b"root:x:0:0" not in body and CANARY not in body, (path, code)


# -- the wire: fuzzing, size, slowloris, connection cap -------------------------------------


def _raw(daemon: Daemon, data: bytes, wait: float = 3.0) -> bytes:
    with socket.create_connection(("127.0.0.1", daemon.port), timeout=wait) as sock:
        sock.sendall(data)
        try:
            return sock.recv(4096)
        except TimeoutError:
            return b""


def test_garbage_and_oversized_requests_are_answered_and_survived(daemon: Daemon) -> None:
    import random

    rng = random.Random(7)
    samples = [
        b"\x00\xff" * 50 + b"\r\n\r\n",
        b"GET / HTTP/9.9\r\n\r\n",
        b"GET /\r\n\r\n",
        b"BREW /pot\r\n\r\n",
        b"GET /" + b"a" * 70_000 + b" HTTP/1.1\r\n\r\n",
        b"GET / HTTP/1.1\r\nX: " + b"b" * 70_000 + b"\r\n\r\n",
        b"GET / HTTP/1.1\r\n" + b"H: v\r\n" * 500 + b"\r\n",
        b"POST /api/v1/rpc HTTP/1.1\r\nContent-Length: -5\r\n\r\n",
        b"POST /api/v1/rpc HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\nzz\r\n",
    ]
    samples += [bytes(rng.randrange(256) for _ in range(rng.randrange(1, 400))) for _ in range(40)]
    for sample in samples:
        answer = _raw(daemon, sample, wait=2.0)
        assert not answer or answer.startswith(b"HTTP/1."), answer[:80]
        if answer:
            assert b"x-content-type-options: nosniff" in answer.lower(), answer[:300]
    assert daemon.request("GET", "/api/v1/status", headers=daemon.auth("viewer"))[0] == 200


def test_unknown_methods_get_405_and_reflect_nothing(daemon: Daemon) -> None:
    for method in ("TRACE", "CONNECT", "PROPFIND", "BREW"):
        code, headers, body = daemon.request(
            method, "/api/v1/status", headers={**daemon.auth("viewer"), "X-Probe": "reflect-me"}
        )
        assert code == 405, (method, code)
        assert "allow" in headers and b"reflect-me" not in body
        assert headers.get("x-content-type-options") == "nosniff"


def test_the_server_header_names_no_python_version(daemon: Daemon) -> None:
    for path in ("/api/v1/status", "/no-such-page"):
        _, headers, _ = daemon.request("GET", path, headers=daemon.auth("viewer"))
        assert "python" not in headers.get("server", "").lower(), headers.get("server")
    answer = _raw(daemon, b"BREW /pot\r\n\r\n")
    assert b"python" not in answer.lower()


def test_pages_and_answers_carry_the_browser_safety_headers(daemon: Daemon) -> None:
    for path in ("/ui/", "/api/v1/status", "/app/"):
        _, headers, _ = daemon.request("GET", path, headers=daemon.auth("viewer"))
        policy = headers.get("content-security-policy", "")
        for rule in (
            "default-src 'self'",
            "script-src 'self'",
            "object-src 'none'",
            "base-uri 'self'",
            "form-action 'self'",
            # the console frames the application's page; no other site frames anything
            "frame-ancestors 'self'" if path == "/app/" else "frame-ancestors 'none'",
        ):
            assert rule in policy, (path, policy)
        assert (
            "unsafe-eval" not in policy
            and "'unsafe-inline'" not in policy.split("script-src")[1].split(";")[0]
        )
        assert headers.get("cross-origin-opener-policy") == "same-origin", path
        assert headers.get("cross-origin-resource-policy") == "same-site", path
        assert "camera=()" in headers.get("permissions-policy", ""), path


def test_a_huge_body_is_refused_before_it_is_read(daemon: Daemon) -> None:
    head = (
        b"POST /api/v1/rpc HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\n"
        b"Authorization: Bearer "
        + daemon.tokens["admin"].encode()
        + b"\r\nContent-Length: 2000000000\r\n\r\n"
    )
    answer = _raw(daemon, head)
    assert answer.split(b" ")[1] in (b"413", b"400"), answer[:80]


def test_slowloris_does_not_starve_real_clients(daemon: Daemon) -> None:
    held = []
    try:
        for _ in range(60):
            sock = socket.create_connection(("127.0.0.1", daemon.port), timeout=5)
            sock.sendall(b"GET /api/v1/status HTTP/1.1\r\nHost: 127.0.0.1\r\nX-a: ")
            held.append(sock)
        started = time.monotonic()
        code, _, _ = daemon.request("GET", "/api/v1/status", headers=daemon.auth("viewer"))
        assert code == 200 and time.monotonic() - started < 5
    finally:
        for sock in held:
            sock.close()


def test_the_connection_cap_turns_away_and_recovers(daemon: Daemon) -> None:
    held = []
    try:
        for _ in range(300):
            try:
                held.append(socket.create_connection(("127.0.0.1", daemon.port), timeout=2))
            except OSError:
                break
        time.sleep(0.5)
    finally:
        for sock in held:
            sock.close()
    time.sleep(1.0)
    assert daemon.request("GET", "/api/v1/status", headers=daemon.auth("viewer"))[0] == 200
