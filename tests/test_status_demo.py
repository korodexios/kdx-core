"""The invented "tickets" area serves counts per state; the shell draws them as bubbles."""

from __future__ import annotations

import re
from pathlib import Path

from kdx_core.kernel.chassis import Chassis, ChassisOptions
from kdx_core.kernel.ui_states import STATES
from kdx_core.modules.web_console.front import STATIC_DIR
from kdx_core.paths import AppPaths

from .test_ipc import http_call

FIXTURES = Path(__file__).parent / "fixtures"


def demo_chassis(root: Path) -> Chassis:
    (root / "kdx.yml").write_text(
        f"core:\n  log:\n    file_enabled: false\n  modules:\n    extra_paths: ['{FIXTURES}']\n",
        encoding="utf-8",
    )
    paths = AppPaths.discover(root=str(root), environ={}, extra_module_dirs=[str(FIXTURES)])
    return Chassis.create(
        ChassisOptions(
            home=paths.root,
            environ={},
            cli_overrides={"core.ipc.enabled": True, "core.ipc.port": 0},
            install_signals=False,
        )
    )


def test_the_tickets_area_serves_counts_and_declares_them(tmp_path: Path) -> None:
    chassis = demo_chassis(tmp_path)
    chassis.initialize()
    chassis.start()
    try:
        base = chassis.ipc.discovery.base_url()  # type: ignore[union-attr]
        token = chassis.ipc.discovery.token  # type: ignore[union-attr]
        code, counts = http_call(base, "/api/v1/tickets/counts", token=token)
        assert code == 200 and counts == {"waiting": 3, "error": 1, "done": 9}
        _, manifest = http_call(base, "/api/v1/ui/manifest", token=token)
        entry = next(item for item in manifest["modules"] if item["module"] == "tickets")  # type: ignore[index]
        assert entry["counts"] == "/api/v1/tickets/counts"
        assert [p.get("counts") for p in entry["panels"]][:2] == [
            "/api/v1/tickets/open/counts",
            "/api/v1/tickets/archive/counts",
        ]
        assert not manifest["issues"]  # type: ignore[index]
    finally:
        chassis.shutdown()
        chassis.signals.uninstall()


def test_the_shell_draws_bubbles_by_severity_and_never_for_ok_or_done() -> None:
    page = (STATIC_DIR / "shell.html").read_text(encoding="utf-8")
    assert page.index('src="shell-status.js"') < page.index('src="shell.js"')
    script = (STATIC_DIR / "shell-status.js").read_text(encoding="utf-8")
    assert "innerHTML" not in script and "eval(" not in script
    shown = re.search(r"const SHOWN = \[(.*?)\]", script)
    assert shown is not None
    names = re.findall(r'"(\w+)"', shown.group(1))
    assert names == [name for name in STATES if name not in ("ok", "done")]  # severity order
    shell = (STATIC_DIR / "shell.js").read_text(encoding="utf-8")
    assert "refreshCounts" in shell
    assert "document.hidden" in shell and '"visibilitychange"' in shell  # asleep when unseen
    assert "K.status.forget()" in shell  # sign-out forgets the last person's counts
    assert "refreshBadges" not in shell and "state.badges" not in shell and '"badge"' not in shell


def test_every_state_has_a_colour_variable_and_a_chip() -> None:
    css = (STATIC_DIR / "shell.css").read_text(encoding="utf-8")
    for name in STATES:
        assert re.search(rf"--state-{name}:", css), name
        assert f".chip.state-{name} " in css, name
        assert f"var(--state-{name})" in css, name
    assert ".badge" not in css


def test_the_bubble_words_are_in_every_catalogue() -> None:
    locales = STATIC_DIR.parent / "locales"
    for path in [locales / "kdx-web.pot", *sorted(locales.glob("*/kdx-web.po"))]:
        text = path.read_text(encoding="utf-8")
        for word in ("Errors: {n}", "Waiting for you: {n}", "Warnings: {n}", "Running: {n}"):
            assert f'msgid "{word}"' in text, (path.name, word)
    slovak = (locales / "sk" / "kdx-web.po").read_text(encoding="utf-8")
    assert 'msgstr "Čaká na vás: {n}"' in slovak


def test_a_hung_counts_request_ends_so_the_next_round_can_ask_again() -> None:
    script = (STATIC_DIR / "shell-status.js").read_text(encoding="utf-8")
    timeout = re.search(r"const ASK_TIMEOUT_MS = (\d+);", script)
    assert timeout is not None and 1000 <= int(timeout.group(1)) <= 30000
    assert "api(route, { signal: AbortSignal.timeout(ASK_TIMEOUT_MS) })" in script
    shell = (STATIC_DIR / "shell.js").read_text(encoding="utf-8")
    assert "signal: opts.signal" in shell  # call() hands the signal to fetch


def test_home_tiles_name_a_count_without_a_plural_of_their_own() -> None:
    # "1 tasks" is wrong in English and "{n} úlohy" in Slovak: a label before the number reads right
    overview = (STATIC_DIR / "shell-overview.js").read_text(encoding="utf-8")
    for word in (
        "Errors: {errors} · warnings: {warnings}",
        "Tasks: {count} · failed: {failures}",
        "Served: {served} · errors: {errors}",
    ):
        assert f'"{word}"' in overview, word
    for old in ("{count} tasks", "{errors} errors", "{served} served"):
        assert old not in overview, old
