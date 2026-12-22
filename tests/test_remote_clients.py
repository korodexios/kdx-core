"""whoami, api schema and publish: the terminal twins of three HTTP routes (review T2)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from kdx_core.cli.entry import main
from kdx_core.kernel.chassis import Chassis
from tests.conftest import PROJECT_CONFIG
from tests.test_ipc import base_args, ipc_chassis


@pytest.fixture
def daemon(tmp_path: Path) -> Iterator[tuple[Chassis, list[str]]]:
    (tmp_path / "kdx.yml").write_text(PROJECT_CONFIG, encoding="utf-8")
    chassis = ipc_chassis(tmp_path)
    chassis.initialize()
    chassis.start()
    try:
        yield chassis, base_args(tmp_path)
    finally:
        chassis.shutdown()


Daemon = tuple[Chassis, list[str]]


def run(daemon: Daemon, capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str]:
    code = main([*daemon[1], *argv])
    return code, capsys.readouterr().out


def test_whoami_names_the_caller(daemon: Daemon, capsys: pytest.CaptureFixture[str]) -> None:
    code, out = run(daemon, capsys, "whoami", "--json")
    payload = json.loads(out)
    assert code == 0 and payload["role"] == "admin" and payload["can"]
    code, out = run(daemon, capsys, "whoami")
    assert code == 0 and "admin" in out


def test_api_schema_lists_the_routes(daemon: Daemon, capsys: pytest.CaptureFixture[str]) -> None:
    code, out = run(daemon, capsys, "api", "schema", "--json")
    payload = json.loads(out)
    assert code == 0 and {"routes", "module_routes", "core_api"} <= set(payload)
    code, out = run(daemon, capsys, "api", "schema")
    assert code == 0 and "/api/v1/events" in out and "/api/v1/whoami" in out


def test_publish_puts_an_inbound_event_on_the_bus(
    daemon: Daemon, capsys: pytest.CaptureFixture[str]
) -> None:
    seen: list[Any] = []
    daemon[0].bus.subscribe("inbound.**", seen.append, name="test")
    code, out = run(daemon, capsys, "publish", "order.paid", "--payload", '{"id": 7}')
    assert code == 0 and "inbound.order.paid" in out
    assert [event.name for event in seen] == ["inbound.order.paid"]
    assert seen[0].payload["payload"] == {"id": 7}
    assert run(daemon, capsys, "publish", "order.paid", "--payload", "{nope")[0] == 2
    assert run(daemon, capsys, "publish", "BAD NAME")[0] == 1
    before = len(seen)
    assert run(daemon, capsys, "publish", "order&event=smuggled")[0] == 1
    assert len(seen) == before, "an '&' in the name must not become a second parameter"


def test_publish_puts_the_event_name_into_the_query_url_encoded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from kdx_core.cli import remote as remote_module
    from kdx_core.kernel.cli_contract import CliRequest

    captured: list[str] = []

    class FakeDiscovery:
        def base_url(self) -> str:
            return "http://127.0.0.1:1/"

    def fake_connect(request: Any) -> Any:
        return FakeDiscovery()

    def fake_call(discovery: Any, route: str, **kwargs: Any) -> tuple[int, Any]:
        captured.append(route)
        return 202, {"accepted": True, "event": "inbound.order.paid", "handlers": 0}

    monkeypatch.setattr(remote_module, "connect", fake_connect)
    monkeypatch.setattr(remote_module, "_call", fake_call)
    # A name with a space, an ampersand or an equals sign must not split the query
    # string or inject a second parameter: it travels as one encoded value.
    request = CliRequest(  # type: ignore[arg-type]
        context=None, command="publish", options={"name": "order paid&x=1"}
    )
    assert remote_module._publish(request) == 0
    assert captured == ["/api/v1/webhooks/inbound?event=order%20paid%26x%3D1"]


def test_the_clients_say_when_no_daemon_runs(
    project_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base = ["--home", str(project_root), "--no-log-file", "--no-color"]
    for argv in (["whoami", "--json"], ["api", "schema", "--json"], ["publish", "x", "--json"]):
        assert main([*base, *argv]) == 1
        assert json.loads(capsys.readouterr().out)["error"] == "no daemon is answering"


def test_the_daemon_group_reads_logs_config_and_audit(
    daemon: Daemon, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = run(daemon, capsys, "daemon", "config", "show", "core.lifecycle", "--json")
    keys = json.loads(out)
    assert code == 0 and "core.lifecycle.tick_interval" in keys
    assert run(daemon, capsys, "daemon", "audit", "--json")[0] == 0
    code, out = run(daemon, capsys, "daemon", "logs", "-n", "5", "--json")
    assert code == 0 and "lines" in json.loads(out)


def test_the_daemon_group_edits_the_configuration(
    daemon: Daemon, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    key = "core.lifecycle.tick_interval"
    code, out = run(daemon, capsys, "daemon", "config", "set", key, "0.2")
    assert code == 0, out
    assert "tick_interval: 0.2" in (tmp_path / "kdx.local.yml").read_text(encoding="utf-8")
    assert run(daemon, capsys, "daemon", "config", "set", key)[0] == 2
    assert run(daemon, capsys, "daemon", "config", "unset", key)[0] == 0
    assert "tick_interval" not in (tmp_path / "kdx.local.yml").read_text(encoding="utf-8")
