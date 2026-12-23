#!/usr/bin/env python3
"""Watch a job on the run screen, cancel it, and try a failed step again, as a person would.

    uv run --no-project --with playwright python scripts/run_check.py [--out DIR] [--chromium PATH]

The script makes a temporary project whose module works through three steps, and checks on a desk
and a phone, light and dark, that:

  - the sentence, the bar and every step say in words how far the work is, by themselves;
  - the log is folded, and stays open once opened;
  - Cancel asks first and says what stays; "Keep it running" changes nothing, "Yes, cancel" runs the
    command; the question is not taken away by a redraw;
  - a failed step shows its reason, and "Try again from here" runs the command with that step;
  - nothing is wider than the window, buttons are high enough, no error is reported.

Screenshots go to --out [run-check-out]; look at them. Exit codes: 0 clean, 1 problems, 2 setup error.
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
name = "scans"
description = "Demo."
version = "0.1.0"
entrypoint = "module.MODULE"
enabled = true
requires_core = ">=0.1"
[ui]
title = "Scans"
icon = "document"
[[ui.panels]]
id = "work"
type = "run"
title = "Pump manual"
source = "/api/v1/scans/run"
refresh = 1
cancel = { command = "scans cancel", args = { job = "{id}" } }
retry = { command = "scans retry", args = { job = "{id}", step = "{step}" } }
"""
MODULE = '''"""A demo module."""
from pathlib import Path

from kdx_core.cli.render import write_line
from kdx_core.kernel.cli_contract import CliArgument, CliCommand
from kdx_core.kernel.contract import Module
from kdx_core.kernel.ipc import IpcRoute
from kdx_core.kernel.ui_run import progress, run, step

JOB = CliArgument(("--job",), dest="job", help="The job.")
STEP = CliArgument(("--step",), dest="step", help="The step.")
MODE = Path(__file__).parent / "mode"


class Demo(Module):
    name = "scans"
    version = "0.1.0"
    description = "Demo."

    def register_cli(self, surface):
        parts = (("cancel", self._cancel, (JOB,)), ("retry", self._retry, (JOB, STEP)))
        subs = tuple(CliCommand(name, help=name, module_name="scans", handler=handler, args=args)
                     for name, handler, args in parts)
        surface.add_command(CliCommand("scans", help="Scans.", module_name="scans", subcommands=subs))

    def _cancel(self, request):
        MODE.write_text("cancelled")
        write_line(f"cancelled {request.option('job')}")
        return 0

    def _retry(self, request):
        MODE.write_text("running")
        write_line(f"again {request.option('job')} from {request.option('step')}")
        return 0

    def ipc_routes(self):
        return (IpcRoute("/api/v1/scans/run", self._run),)

    def _run(self, request):
        load = step("load", "Load 12 pages", state="done")
        later = step("build", "Build the document")
        log = "\\n".join(f"14:0{n % 10}:11 page {n} done" for n in range(1, 40))
        mode = MODE.read_text()
        if mode == "failed":
            bad = step("ocr", "Read the text", state="error", reason="No memory.\\nFree: 2.4 GB.")
            return run("Reading stopped on page 7", [load, bad, later], state="error", job="job-12",
                       bar=progress(6, 12, log=log))
        if mode == "cancelled":
            stop = step("ocr", "Read the text", state="warning", note="stopped on page 7")
            return run("Cancelled, six pages are done", [load, stop, later], state="warning")
        now = step("ocr", "Read the text", state="running", note="page 7 of 12")
        return run("Reading page 7 of 12", [load, now, later], job="job-12",
                   bar=progress(6, 12, left=300, keeps="Six finished pages stay.", log=log))


MODULE = Demo()
'''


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
    mode_file = home / "extra/scans/mode"
    mode_file.write_text("running")
    page.goto(f"{url}#login={link_code(home)}")
    page.wait_for_selector("#ribbon [data-area=scans]")
    page.goto(f"{url}#/scans/work")
    page.wait_for_selector(".run-steps")
    shown = page.locator(".run-panel").inner_text()
    for words in ("Reading page 7 of 12", "Done", "Running", "Not yet", "About 5 min left"):
        report.expect(words in shown, f"{look_of}: the screen says {words!r}")
    bar = page.locator(".run-bar")
    report.expect(bar.get_attribute("aria-valuenow") == "50", f"{look_of}: the bar is at half")
    log = page.locator("[data-fold=log]")
    report.expect(log.get_attribute("open") is None, f"{look_of}: the log is folded")
    log.locator("summary").click()
    cancel = page.locator(".run-ask button")
    cancel.click()
    page.wait_for_timeout(2500)  # two redraws
    asked = page.locator(".run-ask").inner_text()
    report.expect("Six finished pages stay." in asked, f"{look_of}: the question stays ({asked!r})")
    report.expect(log.get_attribute("open") is not None, f"{look_of}: the log stays open")
    page.screenshot(path=str(out / f"{look_of}-asks.png"), full_page=True)
    fits(report, page, f"{look_of} asks")
    page.get_by_role("button", name="Keep it running").click()
    report.expect(cancel.count() == 1, f"{look_of}: Keep it running asks no more")
    cancel.click()
    page.get_by_role("button", name="Yes, cancel").click()
    page.wait_for_selector("text=Cancelled, six pages are done")
    page.wait_for_selector(".runs :text('cancelled job-12')")
    report.expect(cancel.count() == 0, f"{look_of}: nothing is left to cancel")
    mode_file.write_text("failed")
    page.wait_for_selector("text=Reading stopped on page 7")
    failed = page.locator("[data-step=ocr]").inner_text()
    report.expect("Free: 2.4 GB." in failed, f"{look_of}: the failed step says why ({failed!r})")
    page.screenshot(path=str(out / f"{look_of}-failed.png"), full_page=True)
    fits(report, page, f"{look_of} failed")
    page.get_by_role("button", name="Try again from here").click()
    page.wait_for_selector(".runs :text('again job-12 from ocr')")
    page.wait_for_selector("text=Reading page 7 of 12")
    context.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Check the run screen in a browser.")
    parser.add_argument("--out", type=Path, default=Path("run-check-out"))
    parser.add_argument("--chromium", default=os.environ.get("KDX_CHROMIUM", "/usr/bin/chromium"))
    args = parser.parse_args()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("[!] playwright is missing: uv run --no-project --with playwright ...")
        return 2
    args.out.mkdir(parents=True, exist_ok=True)
    home = Path(tempfile.mkdtemp(prefix="kdx-run-check-"))
    folder = home / "extra/scans"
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
