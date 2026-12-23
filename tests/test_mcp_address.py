"""The address an agent is told to post to is the one the control plane answers at."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from kdx_core.cli.entry import main
from kdx_core.kernel.ipc_client import IpcDiscovery
from kdx_core.modules.mcp_server.address import MCP_PATH, configured_endpoint, endpoint
from kdx_core.modules.mcp_server.module import client_configs

from .test_cli_v2 import base_args, write_root


def discovery(**fields: Any) -> IpcDiscovery:
    values: dict[str, Any] = {"pid": 1, "host": "127.0.0.1", "port": 8765, "token": "t"}
    return IpcDiscovery(**{**values, "started_at": 0.0, **fields})


@pytest.mark.parametrize(
    ("fields", "port", "url"),
    [
        ({}, 8765, "http://127.0.0.1:8765"),
        ({"scheme": "https"}, 8765, "https://127.0.0.1:8765"),
        ({"host": "10.1.2.3"}, 9000, "http://10.1.2.3:9000"),
        ({"host": "[::1]", "scheme": "https"}, 8765, "https://[::1]:8765"),
        ({"host": "::1"}, 8765, "http://[::1]:8765"),
    ],
)
def test_the_address_follows_the_control_plane(fields: dict[str, Any], port: int, url: str) -> None:
    assert endpoint(discovery(**fields), port) == url + MCP_PATH


@pytest.mark.parametrize(
    ("settings", "url"),
    [
        ({}, "http://127.0.0.1:8765"),
        ({"core.ipc.tls": True}, "https://127.0.0.1:8765"),
        ({"core.ipc.host": "10.1.2.3"}, "http://10.1.2.3:8765"),
        ({"core.ipc.host": "0.0.0.0"}, "http://127.0.0.1:8765"),
        ({"core.ipc.host": "::"}, "http://[::1]:8765"),
    ],
)
def test_without_a_daemon_the_settings_say_it(settings: dict[str, Any], url: str) -> None:
    config = SimpleNamespace(
        get_str=lambda key, default="": settings.get(key, default),
        get_bool=lambda key, default=False: settings.get(key, default),
    )
    assert configured_endpoint(config, 8765) == url + MCP_PATH


def test_the_snippet_names_the_address_and_the_certificate(tmp_path: Path) -> None:
    text = client_configs(tmp_path, "https://10.1.2.3:8765" + MCP_PATH, "/srv/tls/cert.pem")["n8n"]
    assert "https://10.1.2.3:8765" + MCP_PATH in text and "/srv/tls/cert.pem" in text
    assert "127.0.0.1" not in text and "http://" not in text
    assert "certificate" not in client_configs(tmp_path, "http://127.0.0.1:1" + MCP_PATH)["n8n"]


def test_the_terminal_twin_says_https_too(project_root: Path, capsys, monkeypatch) -> None:
    write_root(project_root)
    monkeypatch.setenv("KDX_CORE__IPC__TLS", "true")
    monkeypatch.setenv("KDX_CORE__IPC__HOST", "10.1.2.3")
    assert main([*base_args(project_root), "mcp", "config", "--client", "n8n"]) == 0
    assert "https://10.1.2.3:" in capsys.readouterr().out
