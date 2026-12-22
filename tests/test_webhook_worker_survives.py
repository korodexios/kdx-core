"""A receiver that answers no HTTP fails its own delivery, not every later one."""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from kdx_core.kernel.chassis import Chassis
from kdx_core.modules.webhooks.target import Target, parse_target

from .test_console_role import until
from .test_console_token import build


@pytest.fixture
def receiver() -> Iterator[tuple[int, list[bytes]]]:
    """A server that takes a request and answers bytes that are no HTTP."""
    seen: list[bytes] = []
    server = socket.create_server(("127.0.0.1", 0))

    def serve() -> None:
        while True:
            try:
                link, _ = server.accept()
            except OSError:
                return
            with link:
                with link.makefile("rb") as asked:  # all of it: closing on unread data resets
                    size = 0
                    while (line := asked.readline()).strip():
                        if line.lower().startswith(b"content-length:"):
                            size = int(line.split(b":")[1])
                    seen.append(asked.read(size))
                link.sendall(b"this is no http\r\n\r\n")

    threading.Thread(target=serve, daemon=True).start()
    yield server.getsockname()[1], seen
    server.close()


@pytest.mark.parametrize("port", ["99999", "abc", "-1"])
def test_a_port_that_does_not_exist_is_refused_by_name(project_root: Path, port: str) -> None:
    odd, good = f"shop.** http://127.0.0.1:{port}/secret", "shop.** http://127.0.0.1:9/hook"
    chassis: Chassis = build(project_root, **{"modules.webhooks.targets": [odd, good]})
    try:
        module = chassis.registry.get("webhooks").module  # type: ignore[union-attr]
        assert [target.url for target in module.targets()] == ["http://127.0.0.1:9/hook"]
        assert Target("*", odd.split()[1]).masked() == "http://127.0.0.1:?/..."
        with pytest.raises(ValueError, match="port that does not exist") as caught:
            parse_target(odd)
        assert "secret" not in str(caught.value)
    finally:
        chassis.shutdown()


def test_the_worker_outlives_a_garbled_answer(
    project_root: Path, receiver: tuple[int, list[bytes]]
) -> None:
    port, seen = receiver
    target = f"shop.** http://127.0.0.1:{port}/hook"
    chassis: Chassis = build(
        project_root, **{"modules.webhooks.targets": [target], "modules.webhooks.retries": 1}
    )
    try:
        module = chassis.registry.get("webhooks").module  # type: ignore[union-attr]
        for number in range(1, 4):
            chassis.bus.publish("shop.sold", {"number": number}, source="shop")
            assert until(lambda number=number: module.failed == number, 20)  # type: ignore[misc]
        assert len(seen) == 3 and module.workers()
        assert "BadStatusLine" in module.last_error or "no http" in module.last_error
    finally:
        started = time.monotonic()
        chassis.shutdown()
        assert time.monotonic() - started < 10
