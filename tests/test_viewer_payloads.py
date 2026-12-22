"""A viewer reads the queue and the live events with secret values masked; an operator in full.

Before, a viewer read every queue task's payload (GET /api/v1/queue) and every bus event's
payload (/api/v1/events, the console's /api/v1/ui/events and the WebSocket) as they were, so
'{"password": ...}' in a task or an inbound webhook reached the lowest role. The audit and
the arguments of RPC and background jobs already mask the same keys.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.request
from typing import Any

from kdx_core.kernel.chassis import Chassis

from .test_realtime_webhooks import Client, live, upgrade_headers

__all__ = ["live"]  # the fixture, imported for pytest

SECRET = "PW-SECRET-7"


def _call(port: int, path: str, token: str, body: Any = None) -> Any:
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(  # 127.0.0.1 only
        f"http://127.0.0.1:{port}{path}",
        data=data,
        method="POST" if data else "GET",
        headers={"X-Kdx-Token": token, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.loads(response.read())


def _first_event(live: Chassis, port: int, path: str, token: str) -> dict[str, Any]:
    """Open the SSE feed, publish one event with a secret, and return the frame read back."""
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}", headers={"X-Kdx-Token": token}
    )
    with urllib.request.urlopen(request, timeout=5) as response:
        assert response.readline().startswith(b"retry")
        stop = threading.Event()

        def publish() -> None:
            while not stop.is_set():
                live.bus.publish("lab.secret", {"password": SECRET, "id": 7}, source="test")
                time.sleep(0.1)

        threading.Thread(target=publish, daemon=True).start()
        try:
            for _ in range(100):
                line = response.readline()
                if line.startswith(b"data: "):
                    frame: dict[str, Any] = json.loads(line[6:])
                    if frame["name"] == "lab.secret":
                        return frame
        finally:
            stop.set()
    raise AssertionError("no event arrived")


def test_queue_payloads_are_masked_for_a_viewer_only(live: Chassis) -> None:
    port = live.ipc.discovery.port  # type: ignore[union-attr]
    viewer = live.users.add("eyes", "viewer")  # type: ignore[union-attr]
    operator = live.users.add("hands", "operator")  # type: ignore[union-attr]
    task = _call(
        port, "/api/v1/queue", operator, {"kind": "lab", "payload": {"password": SECRET, "id": 7}}
    )
    seen = _call(port, "/api/v1/queue", viewer)
    one = _call(port, f"/api/v1/queue?id={task['id']}", viewer)
    assert SECRET not in json.dumps(seen) and SECRET not in json.dumps(one)
    assert seen["tasks"][0]["payload"]["id"] == 7 and one["payload"]["id"] == 7
    assert SECRET in json.dumps(_call(port, "/api/v1/queue", operator))


def test_event_payloads_are_masked_for_a_viewer_on_every_feed(live: Chassis) -> None:
    port = live.ipc.discovery.port  # type: ignore[union-attr]
    viewer = live.users.add("eyes", "viewer")  # type: ignore[union-attr]
    operator = live.users.add("hands", "operator")  # type: ignore[union-attr]
    for path in ("/api/v1/events", "/api/v1/ui/events"):
        masked = _first_event(live, port, path, viewer)["payload"]
        assert masked["password"] != SECRET and masked["id"] == 7, path
        assert _first_event(live, port, path, operator)["payload"]["password"] == SECRET, path

    for token, shown in ((viewer, False), (operator, True)):
        client = Client(
            port, upgrade_headers(None, **{"Sec-WebSocket-Protocol": f"kdx, kdx.token.{token}"})
        )
        try:
            client.until("hello")
            client.send({"type": "subscribe", "pattern": "lab.**"})
            client.until("subscribed")
            live.bus.publish("lab.secret", {"password": SECRET, "id": 7}, source="test")
            payload = client.until("event")["payload"]
            assert (payload["password"] == SECRET) is shown and payload["id"] == 7
        finally:
            client.close()
