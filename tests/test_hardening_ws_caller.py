"""Hardening phase 7: an open WebSocket follows the user store; a nested message is an error."""

from __future__ import annotations

import pytest

from kdx_core.kernel.chassis import Chassis
from kdx_core.kernel.websocket import WebSocketClosed

from .test_realtime_webhooks import Client, client_frame, live, upgrade_headers

__all__ = ["live"]  # the fixture, imported for pytest


def connect(live: Chassis, role: str) -> tuple[Client, str]:
    port = live.ipc.discovery.port  # type: ignore[union-attr]
    token = live.users.add("alice", role)  # type: ignore[union-attr]
    client = Client(port, upgrade_headers(token))
    assert client.status == 101
    assert client.until("hello")["role"] == role
    return client, token


def closed_code(client: Client) -> int:
    with pytest.raises(WebSocketClosed) as closed:
        for _ in range(20):
            client.receive()
    return int(closed.value.code)


def test_a_removed_user_is_disconnected_at_the_next_message(live: Chassis) -> None:
    client, _ = connect(live, "operator")
    try:
        live.users.remove("alice")  # type: ignore[union-attr]
        client.send({"type": "rpc", "id": 1, "command": "heartbeat status"})
        assert closed_code(client) == 1008
    finally:
        client.close()


def test_a_rotated_token_ends_the_socket_it_opened(live: Chassis) -> None:
    client, _ = connect(live, "operator")
    try:
        live.users.rotate("alice")  # type: ignore[union-attr]
        client.send({"type": "ping", "id": 1})
        assert closed_code(client) == 1008
    finally:
        client.close()


def test_a_lowered_role_applies_at_once(live: Chassis) -> None:
    client, _ = connect(live, "operator")
    try:
        client.send({"type": "rpc", "id": 1, "command": "heartbeat status"})
        assert client.until("result")["ok"]
        live.users.set_role("alice", "viewer")  # type: ignore[union-attr]
        client.send({"type": "rpc", "id": 2, "command": "heartbeat status"})
        assert "operator" in client.until("error")["error"]
    finally:
        client.close()


def test_a_removed_user_stops_receiving_events(live: Chassis) -> None:
    client, _ = connect(live, "viewer")
    try:
        client.send({"type": "subscribe", "pattern": "probe.**", "id": 1})
        client.until("subscribed")
        live.users.remove("alice")  # type: ignore[union-attr]
        live.bus.publish("probe.one", {"secret": 1}, source="test")
        assert closed_code(client) == 1008
    finally:
        client.close()


def test_a_deeply_nested_message_is_an_error_not_a_dead_thread(live: Chassis) -> None:
    port = live.ipc.discovery.port  # type: ignore[union-attr]
    client = Client(port, upgrade_headers(live.ipc.discovery_token))  # type: ignore[union-attr]
    try:
        client.until("hello")
        client.sock.sendall(client_frame(0x1, b"[" * 50_000 + b"]" * 50_000))
        assert "JSON objects" in client.until("error")["error"]
        client.send({"type": "ping", "id": 2})
        assert client.until("pong")["id"] == 2
    finally:
        client.close()
