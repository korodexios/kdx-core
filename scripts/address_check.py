#!/usr/bin/env python3
"""Look at how a person moves in the shell: Back, the side list of a small window, a lost request.

    uv run --no-project --with playwright python scripts/address_check.py [--out DIR]
        [--chromium PATH]

A temporary project (that of frame_check.py) runs on a free port and is stopped at the end.

It checks: a screen the person opened is one step for the browser's Back button, one click is one
step even when it passes through an area, and what the console does by itself is none; in a window of
720x450 (a 1440 px one at 200 % zoom) the side list is a drawer that closes on a pick, opens with the
hamburger and takes no room from the page; a job is followed on after a failed request, and given up
at once when the daemon does not know it. Exit codes: 0 clean, 1 problems found, 2 setup error.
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

from frame_check import TOUR_DONE, make_project, run_daemon
from ui_check import Report, kdx, link_code, wait_for

WIDTH = "document.querySelector('.center').getBoundingClientRect().width"
STEPS = "history.length"


def open_page(browser: Any, url: str, home: Path, width: int, height: int, at: str) -> Any:
    page = browser.new_context(viewport={"width": width, "height": height}).new_page()
    page.goto(f"{url}#login={link_code(home)}")
    page.wait_for_function("() => document.getElementById('token-gate').hidden")
    page.wait_for_selector("#ribbon .ribbon-item")
    page.goto(f"{url}{at}")
    page.wait_for_function(f"() => location.hash === '{at}'")
    page.wait_for_timeout(300)
    return page


def title(page: Any) -> str:
    return str(page.locator("#surface h1").first.inner_text())


def back(report: Report, browser: Any, url: str, home: Path) -> None:
    page = open_page(browser, url, home, 1440, 900, "#/orders/first")
    page.reload()
    page.wait_for_selector("#side .tree-node")
    steps = page.evaluate(STEPS)
    page.locator("#side .tree-node", has_text="Second").click()
    page.click("#ribbon [data-area=system]")
    page.wait_for_timeout(300)
    report.expect(page.evaluate(STEPS) == steps + 2, "two clicks are two steps")
    page.go_back()
    page.wait_for_timeout(300)
    report.expect(title(page) == "Second", f"Back returns to Second ({title(page)})")
    page.go_back()
    page.wait_for_timeout(300)
    report.expect(title(page) == "First", f"Back again returns to First ({title(page)})")
    page.go_forward()
    page.wait_for_timeout(300)
    report.expect(title(page) == "Second", f"Forward goes to Second ({title(page)})")
    report.expect(page.evaluate(STEPS) == steps + 2, "following the address adds no step")
    page.context.close()


def small(report: Report, browser: Any, url: str, home: Path, out: Path) -> None:
    page = open_page(browser, url, home, 720, 450, "#/orders/first")
    seen = page.evaluate(WIDTH)
    report.expect(not page.locator("#side").is_visible(), "720 px: the list is closed on a page")
    report.expect(seen >= 480, f"720 px: the page has {seen:.0f} px")
    page.screenshot(path=str(out / "small-page.png"))
    page.click("#btn-list")
    report.expect(page.locator("#side").is_visible(), "720 px: the hamburger opens the list")
    report.expect(page.evaluate(WIDTH) == seen, "720 px: the open list takes no room")
    page.screenshot(path=str(out / "small-list.png"))
    page.locator("#side .tree-node", has_text="Third").click()
    report.expect(title(page) == "Third", "720 px: a pick opens the page")
    report.expect(not page.locator("#side").is_visible(), "720 px: a pick closes the list")
    page.set_viewport_size({"width": 1200, "height": 800})
    report.expect(page.locator("#side").is_visible(), "1200 px: the list is back beside the page")
    page.context.close()


def lost(report: Report, browser: Any, url: str, home: Path) -> None:
    page = open_page(browser, url, home, 1280, 800, "#/commands/heartbeat.status")
    failures = [0]

    def twice(route: Any) -> None:
        failures[0] += 1
        route.abort() if failures[0] <= 2 else route.continue_()

    page.route("**/api/v1/jobs?id=*", twice)
    page.locator("#surface form button[type=submit]").click()
    meta = page.locator("#surface .run [role=status]").first
    meta.filter(has_text="trying again").wait_for(timeout=8000)
    meta.filter(has_text="exit 0").wait_for(timeout=15000)
    report.expect(failures[0] >= 3, "a job is followed on after two failed requests")
    page.unroute("**/api/v1/jobs?id=*")
    gone = {"status": 404, "content_type": "application/json", "body": '{"error": "unknown job"}'}
    page.route("**/api/v1/jobs?id=*", lambda route: route.fulfill(**gone))
    page.locator("#surface form button[type=submit]").click()
    page.locator("#surface .run.failed", has_text="unknown job").wait_for(timeout=3000)
    report.expect(True, "a job nobody knows is given up at once")
    page.context.close()


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("--out", type=Path, default=Path("address-check-out"))
    parser.add_argument("--chromium", default=os.environ.get("KDX_CHROMIUM", "/usr/bin/chromium"))
    args = parser.parse_args(argv)
    from playwright.sync_api import sync_playwright

    args.out.mkdir(parents=True, exist_ok=True)
    report = Report()
    home = Path(tempfile.mkdtemp(prefix="kdx-address-check-"))
    make_project(home)
    daemon, url = run_daemon(home)
    try:
        if not wait_for(url, 90):
            print(f"[!] the daemon did not start; see {home / 'daemon.log'}", file=sys.stderr)
            return 2
        kdx(home, "ui", "prefs", "patch", TOUR_DONE)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                executable_path=args.chromium, args=["--no-sandbox"]
            )
            back(report, browser, url, home)
            small(report, browser, url, home, args.out)
            lost(report, browser, url, home)
            browser.close()
    finally:
        os.killpg(daemon.pid, signal.SIGTERM)
        daemon.wait(timeout=30)
        shutil.rmtree(home, ignore_errors=True)
    problems = len(report.problems)
    print(f"[{'✓' if not problems else '✗'}] {problems} problem(s); screenshots in {args.out}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
