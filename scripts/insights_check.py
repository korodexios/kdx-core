#!/usr/bin/env python3
"""See the statistics and the feedback as a person does: off, on, what is counted, what would leave.

    uv run --no-project --with playwright python scripts/insights_check.py [--out DIR] [--chromium PATH]

On a desk and a phone the script checks that:

  - while it is off the page reports nothing, and nothing asks a person to turn it on;
  - Help has one line, and once it is put away it stays away after a reload;
  - after turning it on, a screen, a command and a form left half written are counted by name only;
  - what a person typed is in no request to the statistics;
  - a place appears only with an address, unticked, and the preview is folded there;
  - a message shows its exact text first, with the link to GitHub;
  - turning off asks once and deletes the numbers;
  - the page does not scroll sideways and the browser reports no error.

Screenshots go to --out [insights-check-out]; look at them. Exit codes: 0 clean, 1 problems, 2 setup.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from frame_check import TOUR_DONE, run_daemon
from ui_check import Report, kdx, link_code, wait_for

SIZES = {"desk": (1280, 800), "phone": (390, 780)}
TYPED = "my-private-words"
WIDE = "document.documentElement.scrollWidth > window.innerWidth + 1"
SCREEN = "#/settings/insights"


def told(home: Path) -> dict[str, Any]:
    return dict(json.loads(kdx(home, "insights", "show", "--json").stdout))


def help_line(report: Report, page: Any, url: str, size: str) -> None:
    line = page.locator(".insights-line")
    page.goto(f"{url}#/help/start")
    line.wait_for()
    line.get_by_role("button", name="Do not show again").click()
    page.wait_for_timeout(500)
    page.reload()
    page.wait_for_selector(".area-list")
    report.expect(line.count() == 0, f"{size}: the line in Help is back after it was put away")


def look(report: Report, browser: Any, url: str, home: Path, size: str, out: Path) -> None:
    width, height = SIZES[size]
    page = browser.new_page(viewport={"width": width, "height": height}, locale="en-GB")
    page.set_default_timeout(8000)
    errors: list[str] = []
    sent: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda said: said.type == "error" and errors.append(said.text))
    page.on(
        "request",
        lambda asked: "/insights/page" in asked.url and sent.append(asked.post_data or ""),
    )
    page.goto(f"{url}#login={link_code(home)}")
    page.wait_for_selector("#ribbon [data-area]")
    if size == "desk":
        help_line(report, page, url, size)
    page.goto(f"{url}{SCREEN}")
    level = page.locator("#insights-level")
    level.wait_for()
    report.expect(level.input_value() == "off", f"{size}: it is off at first")
    report.expect(page.locator(".insights-told").count() == 0, f"{size}: off shows no numbers")
    page.wait_for_timeout(300)
    report.expect(not sent, f"{size}: the page reported while it was off")
    page.screenshot(path=str(out / f"{size}-off.png"), full_page=True)

    level.select_option("full")
    page.wait_for_selector("text=Nothing was counted yet.")
    page.evaluate("location.hash = '#/home'")
    page.wait_for_timeout(500)
    form = page.locator("form:has(.preview)")
    page.evaluate("location.hash = '#/commands/updates.show'")
    page.wait_for_timeout(300)
    form.first.get_by_role("button", name="Run").click()
    page.wait_for_selector(".run [role=status]:not([aria-busy])")
    page.evaluate("location.hash = '#/commands/insights.send'")
    form.first.wait_for()
    field = form.locator("input[type=text], input[type=number]").first
    if field.count():
        field.fill("7" if field.get_attribute("type") == "number" else TYPED)
    page.evaluate("location.hash = '#/settings/insights'")
    page.wait_for_timeout(300)
    page.evaluate("window.dispatchEvent(new Event('pagehide'))")
    page.wait_for_timeout(800)
    report.expect(bool(sent), f"{size}: nothing was reported while it was on")
    report.expect(TYPED not in "".join(sent), f"{size}: typed words were reported")
    names = {(row["module"], row["event"]) for row in told(home)["rows"]}
    report.expect(
        ("screens", "home") in names, f"{size}: the screen Home was not counted: {names} {sent}"
    )
    report.expect(
        any(kind == "forms" for kind, _ in names) or not field.count(),
        f"{size}: the form left half written was not counted: {names}",
    )
    page.goto(f"{url}{SCREEN}")
    page.reload()
    page.wait_for_selector(".insights-told")
    own = page.locator("#insights-own")
    report.expect(own.count() == 1 and not own.is_checked(), f"{size}: my address is offered, off")
    page.locator("details[data-fold=preview] summary").click()
    page.locator("details[data-fold=numbers] summary").click()
    page.locator("#insights-text").fill("Bigger letters, please")
    page.get_by_role("button", name="Show what will be sent").click()
    link = page.get_by_role("link", name="Open GitHub")
    link.wait_for()
    report.expect(
        str(link.get_attribute("href")).startswith("https://github.com/korodexios/kdx-core/issues"),
        f"{size}: the message leads to GitHub",
    )
    report.expect(not page.evaluate(WIDE), f"{size}: the page scrolls sideways")
    page.screenshot(path=str(out / f"{size}-on.png"), full_page=True)
    level.select_option("off")
    page.get_by_role("button", name="Turn off and delete").click()
    page.locator(".insights-told").wait_for(state="detached")
    report.expect(told(home)["rows"] == [], f"{size}: the numbers are still there after off")
    report.expect(
        page.locator("#insights-text").input_value() == "Bigger letters, please",
        f"{size}: a half written message was lost",
    )
    for error in errors:
        report.expect(False, f"{size}: browser error: {error}")
    page.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Check statistics and feedback in a browser.")
    parser.add_argument("--out", type=Path, default=Path("insights-check-out"))
    parser.add_argument("--chromium", default=os.environ.get("KDX_CHROMIUM", "/usr/bin/chromium"))
    args = parser.parse_args()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("[!] playwright is missing: uv run --no-project --with playwright ...")
        return 2
    args.out.mkdir(parents=True, exist_ok=True)
    home = Path(tempfile.mkdtemp(prefix="kdx-insights-check-"))
    daemon, url = run_daemon(home)
    report = Report()
    try:
        if not wait_for(url, 90):
            print(f"[!] the daemon did not start; see {home / 'daemon.log'}", file=sys.stderr)
            return 2
        kdx(home, "ui", "prefs", "patch", TOUR_DONE)
        kdx(home, "config", "set", "modules.insights.own_address", "https://in.example.org/x")
        with sync_playwright() as play:
            browser = play.chromium.launch(executable_path=args.chromium, args=["--no-sandbox"])
            for size in SIZES:
                look(report, browser, url, home, size, args.out)
            browser.close()
    finally:
        os.killpg(daemon.pid, signal.SIGTERM)
        daemon.wait(timeout=30)
        shutil.rmtree(home, ignore_errors=True)
    for problem in report.problems:
        print(f"[x] {problem}")
    print(f"{len(report.problems)} problem(s)")
    return 1 if report.problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
