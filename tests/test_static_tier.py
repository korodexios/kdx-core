"""The static GUI tier works as seeded: the daemon serves web/ and the page calls its own origin.

Before, 'kdx init --ui static' told people to open web/ with 'npm --prefix web run dev' (port
5173) and pass '?port=&token=' in the address. The page then called the daemon on another
origin, which the control plane rightly refuses (403), and the token stayed in the history.
"""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path

from korodexios_core.cli.entry import main
from korodexios_core.cli.init_project import build_files, project_from_inputs
from korodexios_core.kernel.chassis import Chassis, ChassisOptions


def _get(url: str) -> tuple[int, str]:
    with urllib.request.urlopen(url, timeout=5) as response:  # 127.0.0.1 only
        return response.status, response.read().decode("utf-8")


def test_the_seeded_static_page_is_served_by_the_daemon_on_its_own_origin(
    tmp_path: Path, capsys
) -> None:
    root = tmp_path / "static_demo"
    assert (
        main(
            [
                "--home",
                str(tmp_path),
                "--no-log-file",
                "--yes",
                "init",
                "static_demo",
                "--path",
                str(root),
                "--ui",
                "static",
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert not (root / "web" / "package.json").exists(), "no dev server on another port"

    chassis = Chassis.create(
        ChassisOptions(
            home=root,
            environ={},
            install_signals=False,
            cli_overrides={"core.log.file_enabled": False, "core.ipc.port": 0},
        )
    )
    chassis.initialize()
    chassis.start(ipc=True)
    try:
        port = json.loads((root / "var" / "chassis.ipc").read_text(encoding="utf-8"))["port"]
        base = f"http://127.0.0.1:{port}"
        status, page = _get(base + "/app/")
        assert status == 200 and "src/main.js" in page
        status, script = _get(base + "/app/src/main.js")
        assert status == 200
    finally:
        chassis.shutdown()
    assert 'ask("/api/v1/status")' in script  # the page's own origin, no host or port
    assert "http://" not in script and "?token" not in page


def test_no_seeded_text_sends_people_to_a_dev_server_on_another_port() -> None:
    files = build_files(project_from_inputs("static_docs", ui="static", container=True))
    assert "COPY web ./web" in files["Dockerfile"]  # the image serves the page too
    for path, text in files.items():
        assert "npm --prefix web run dev" not in text, path
        assert "5173" not in text, path
        assert "?port=" not in text, path
