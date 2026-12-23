#!/usr/bin/env python3
"""Sort a table by its headers, read its small charts, and change settings, as a person would.

    uv run --no-project --with playwright python scripts/table_check.py [--out DIR] [--chromium PATH]

On a desk and a phone, light and dark, the script checks that:

  - a header sorts up, then down, then goes back to the declared order; a phone has a list for it;
  - rows without a value stay last, and the order survives a refresh;
  - a bar is as long as its number says and dots say in words how many runs they show;
  - a changed setting is listed with its old and new value before it is saved, "Discard changes"
    takes it back, and "Save changes" writes it;
  - nothing is wider than the window and no error is reported.

Screenshots go to --out [table-check-out]; look at them. Exit codes: 0 clean, 1 problems, 2 setup error.
"""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from frame_check import TOUR_DONE, run_daemon
from overview_check import fits
from ui_check import Report, kdx, link_code, wait_for

MANIFEST = """
[module]
name = "bench"
description = "Demo."
version = "0.1.0"
entrypoint = "module.MODULE"
enabled = true
requires_core = ">=0.1"
[ui]
title = "Bench"
icon = "chart"
[[ui.panels]]
id = "runs"
type = "table"
title = "Runs"
source = "/api/v1/bench/runs"
refresh = 1
[[ui.panels.columns]]
key = "name"
label = "Name"
[[ui.panels.columns]]
key = "speed"
label = "Speed"
kind = "bar"
[[ui.panels.columns]]
key = "seconds"
label = "Seconds"
kind = "dots"
[[ui.panels]]
id = "options"
type = "settings"
title = "Options"
module = "bench"
"""
MODULE = '''"""A demo module."""
from kdx_core.config.schema import ConfigField, ConfigKind
from kdx_core.kernel.contract import Module
from kdx_core.kernel.ipc import IpcRoute

ROWS = [
    {"name": "pump", "speed": 40, "seconds": [3.1, 3.4, 2.9, 5.2]},
    {"name": "valve", "speed": None, "seconds": []},
    {"name": "gear", "speed": 100, "seconds": [1.0, 1.2, 1.1]},
    {"name": "belt", "speed": 9, "seconds": [7.5, 8.0]},
]


class Demo(Module):
    name = "bench"
    version = "0.1.0"
    description = "Demo."

    def config_schema(self):
        return (
            ConfigField("limit", kind=ConfigKind.INT, default=3, description="How many run at once."),
            ConfigField("label", default="first", description="The name on a report."),
        )

    def ipc_routes(self):
        return (IpcRoute("/api/v1/bench/runs", lambda request: ROWS),)


MODULE = Demo()
'''


def names(page: Any) -> list[str]:
    return page.locator("table.rows tbody tr").evaluate_all(
        "rows => rows.map(row => row.dataset.rowKey)"
    )


def table(report: Report, page: Any, look_of: str) -> None:
    declared = ["pump", "valve", "gear", "belt"]
    up, down = ["belt", "pump", "gear", "valve"], ["gear", "pump", "belt", "valve"]
    if look_of.startswith("desk"):
        for wanted, word in ((up, "ascending"), (down, "descending"), (declared, "none")):
            page.locator("[data-sort=speed]").click()
            report.expect(names(page) == wanted, f"{look_of}: speed {word} is {names(page)}")
            said = page.locator("th", has=page.locator("[data-sort=speed]")).get_attribute(
                "aria-sort"
            )
            report.expect(said == word, f"{look_of}: the header says {word} ({said})")
        page.locator("[data-sort=speed]").click()
    else:
        page.locator(".sort-pick select").select_option("▴speed")
    page.wait_for_timeout(1500)  # a refresh
    report.expect(names(page) == up, f"{look_of}: the order survives a refresh ({names(page)})")
    wide = page.locator("tr[data-row-key=pump] .mini-bar i").evaluate("bar => bar.style.width")
    report.expect(wide == "40%", f"{look_of}: the bar of 40 out of 100 is {wide}")
    dots = page.locator("tr[data-row-key=pump] .mini-dots")
    said = dots.get_attribute("aria-label")
    report.expect(said == "4 runs, 2.9 to 5.2", f"{look_of}: the dots say {said!r}")


def settings(report: Report, page: Any, look_of: str, value: str, out: Path) -> None:
    bar = page.locator(".settings-bar")
    field = page.locator("[id='s-modules.bench.limit']")
    field.wait_for()
    report.expect(not bar.is_visible(), f"{look_of}: nothing changed, no list of changes")
    old = field.input_value()
    field.fill(value)
    line = page.locator("[data-change='modules.bench.limit']").inner_text()
    report.expect(
        old in line and value in line, f"{look_of}: {old} to {value} is listed ({line!r})"
    )
    page.screenshot(path=str(out / f"{look_of}-settings.png"))
    fits(report, page, f"{look_of} settings")
    page.get_by_role("button", name="Discard changes").click()
    bar.wait_for(state="hidden")
    report.expect(field.input_value() == old, f"{look_of}: Discard changes takes it back")
    field.fill(value)
    page.get_by_role("button", name="Save changes").click()
    page.wait_for_selector("#toast:has-text('Settings saved')")
    bar.wait_for(state="hidden")
    report.expect(field.input_value() == value, f"{look_of}: Save changes writes it")


def look(report: Report, browser: Any, url: str, home: Path, look_of: str, out: Path) -> None:
    mode, scheme = look_of.split("-")
    width, height = (1280, 860) if mode == "desk" else (390, 844)
    context = browser.new_context(
        viewport={"width": width, "height": height}, color_scheme=scheme, has_touch=mode != "desk"
    )
    page = context.new_page()
    page.set_default_timeout(10000)
    page.problems = []
    page.on("pageerror", lambda error: page.problems.append(str(error)))
    page.goto(f"{url}#login={link_code(home)}")
    page.wait_for_selector("#ribbon [data-area=bench]")
    page.goto(f"{url}#/bench/runs")
    page.wait_for_selector("table.rows .mini-bar")
    table(report, page, look_of)
    page.screenshot(path=str(out / f"{look_of}-table.png"))
    fits(report, page, f"{look_of} table")
    page.goto(f"{url}#/bench/options")
    value = str(5 + ["desk-light", "desk-dark", "phone-light", "phone-dark"].index(look_of))
    settings(report, page, look_of, value, out)
    context.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Check tables and settings in a browser.")
    parser.add_argument("--out", type=Path, default=Path("table-check-out"))
    parser.add_argument("--chromium", default=os.environ.get("KDX_CHROMIUM", "/usr/bin/chromium"))
    args = parser.parse_args()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("[!] playwright is missing: uv run --no-project --with playwright ...")
        return 2
    args.out.mkdir(parents=True, exist_ok=True)
    home = Path(tempfile.mkdtemp(prefix="kdx-table-check-"))
    folder = home / "extra/bench"
    folder.mkdir(parents=True)
    for name, text in (("__init__.py", ""), ("module.py", MODULE), ("kdx_module.toml", MANIFEST)):
        (folder / name).write_text(text)
    daemon, url = run_daemon(home)
    report = Report()
    try:
        if not wait_for(url, 90):
            print(f"[!] the daemon did not start; see {home / 'daemon.log'}", file=sys.stderr)
            return 2
        kdx(home, "ui", "prefs", "patch", TOUR_DONE)
        with sync_playwright() as play:
            browser = play.chromium.launch(executable_path=args.chromium, args=["--no-sandbox"])
            for look_of in ("desk-light", "desk-dark", "phone-light", "phone-dark"):
                look(report, browser, url, home, look_of, args.out)
            browser.close()
    finally:
        daemon.send_signal(signal.SIGTERM)
        daemon.wait(timeout=20)
        shutil.rmtree(home, ignore_errors=True)
    for problem in report.problems:
        print(f"[x] {problem}")
    print(f"{len(report.problems)} problem(s)")
    return 1 if report.problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
