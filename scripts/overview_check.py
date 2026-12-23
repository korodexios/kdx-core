#!/usr/bin/env python3
"""Open Home and an overview screen as a person sees them, on a desk and a phone, light and dark.

    uv run --no-project --with playwright python scripts/overview_check.py [--out DIR]
        [--chromium PATH]

The script makes a temporary project with one module (four cards and an overview) and checks that:

  - Home starts with one sentence and one line for each thing that waits; the line opens its screen;
  - cards with nothing in them and the program's own numbers are folded, and a fold a person opened
    stays open when Home reads its numbers again;
  - when nothing waits, Home says so; a card whose route fails is a thing that waits;
  - the bars of an overview are as long as their sizes, and every state is also a word;
  - core.ui.console_home puts the project's screen first, without a restart;
  - nothing is wider than the window, every button is at least 40 px high, no error is reported.

Screenshots go to --out [overview-check-out]; look at them. Exit codes: 0 clean, 1 problems,
2 setup error.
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
from frame_check import SEEN, TOUR_DONE, run_daemon
from ui_check import Report, kdx, link_code, wait_for

MANIFEST = """
[module]
name = "desk"
description = "Demo."
version = "0.1.0"
entrypoint = "module.MODULE"
enabled = true
requires_core = ">=0.1"
[ui]
title = "Desk"
icon = "document"
[[ui.cards]]
id = "late"
label = "Late loans"
source = "/api/v1/desk/numbers"
path = "late"
opens = "loans"
states = { ">0" = "waiting" }
[[ui.cards]]
id = "books"
label = "Books"
source = "/api/v1/desk/numbers"
path = "books"
[[ui.cards]]
id = "lost"
label = "Lost books"
source = "/api/v1/desk/numbers"
path = "lost"
[[ui.cards]]
id = "fines"
label = "Open fines"
source = "/api/v1/desk/numbers"
path = "fines"
[[ui.panels]]
id = "now"
type = "overview"
title = "Memory"
source = "/api/v1/desk/overview"
refresh = 5
[[ui.panels]]
id = "loans"
type = "text"
title = "Loans"
text = "The loans."
"""
MODULE = '''"""A demo module."""
from pathlib import Path

from kdx_core.kernel.contract import Module
from kdx_core.kernel.ipc import IpcRoute
from kdx_core.kernel.ui_overview import bar, event, overview, part

GIB = 1024**3
CALM = Path(__file__).parent / "calm"
BROKEN = Path(__file__).parent / "broken"


class Demo(Module):
    name = "desk"
    version = "0.1.0"
    description = "Demo."

    def ipc_routes(self):
        return (
            IpcRoute("/api/v1/desk/numbers", self._numbers),
            IpcRoute("/api/v1/desk/overview", self._overview),
        )

    def _numbers(self, request):
        if BROKEN.exists():
            return 500, {"error": "the store is closed"}
        return {"late": 0 if CALM.exists() else 2, "books": 1240, "lost": 0, "fines": 0}

    def _overview(self, request):
        first = [part("Language model", 18 * GIB, state="running"), part("Scans", 4 * GIB)]
        return overview(
            "Card A is nearly full",
            state="warning",
            bars=[
                bar("Card A", 24 * GIB, first, kind="bytes", note="Free: 2 GB."),
                bar("Card B", 12 * GIB, [part("Pictures", 3 * GIB)], kind="bytes"),
            ],
            events=[
                event("Scans waited for memory", at=1766480400.0, state="waiting"),
                event("Pictures finished", at=1766476800.0, state="done"),
            ],
        )


MODULE = Demo()
'''
WIDTHS = """() => [...document.querySelectorAll('.ov-track')].map((e) => e.getBoundingClientRect().width)"""


def make_project(root: Path) -> None:
    folder = root / "extra/desk"
    folder.mkdir(parents=True)
    (folder / "__init__.py").write_text("")
    (folder / "module.py").write_text(MODULE)
    (folder / "kdx_module.toml").write_text(MANIFEST)


def card(page: Any, name: str) -> Any:
    return page.locator(f"[data-card='desk.{name}']")


def fits(report: Report, page: Any, where: str) -> None:
    seen = page.evaluate(SEEN)
    report.expect(not seen["wide"], f"{where}: nothing is wider than the window {seen['wide']}")
    phone = page.viewport_size["width"] < 700
    report.expect(not (phone and seen["low"]), f"{where}: buttons are 40 px high {seen['low']}")
    report.expect(not page.problems, f"{where}: no console or script error {page.problems}")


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
    page.on(
        "console",
        lambda m: (
            page.problems.append(f"{m.text} {m.location}")
            if m.type == "error" and "favicon.ico" not in str(m.location)
            else None
        ),
    )
    page.on("response", lambda r: page.problems.append(r.url) if r.status >= 400 else None)
    page.goto(f"{url}#login={link_code(home)}")
    now = page.locator("[data-home=now]")
    page.wait_for_selector(".big-sentence")
    text = now.locator(".big-sentence").inner_text()
    report.expect("Needs you: 1" in text, f"{look_of}: Home says what waits ({text!r})")
    line = now.locator(".need").inner_text()
    report.expect(
        "Waiting" in line and "Desk · Late loans: 2" in line, f"{look_of}: the line says {line!r}"
    )
    shown = [name for name in ("late", "books", "lost", "fines") if card(page, name).is_visible()]
    report.expect(shown == ["late", "books"], f"{look_of}: cards with something show ({shown})")
    quiet = page.locator("[data-fold=quiet]")
    program = page.locator("[data-fold=program]")
    folded = quiet.locator("[data-card]").count()
    words = quiet.locator("summary").inner_text()
    report.expect(words == f"Empty: {folded}", f"{look_of}: the fold counts ({words!r})")
    report.expect(program.get_attribute("open") is None, f"{look_of}: the program is folded")
    page.screenshot(path=str(out / f"{look_of}-home.png"), full_page=True)
    fits(report, page, f"{look_of} home")
    if look_of == "desk-light":  # the wait is long, once is enough
        quiet.locator("summary").click()
        with page.expect_response("**/api/v1/desk/numbers*", timeout=40000):
            pass  # Home reads its numbers again by itself
        page.wait_for_timeout(300)
        report.expect(
            quiet.get_attribute("open") is not None, f"{look_of}: an opened fold stays open"
        )
    now.locator(".need").click()
    page.wait_for_selector("text=The loans.")
    page.goto(f"{url}#/desk/now")
    page.wait_for_selector(".ov-track")
    long, short = page.evaluate(WIDTHS)
    report.expect(abs(long / short - 2) < 0.05, f"{look_of}: 24 GB is twice 12 GB ({long}/{short})")
    shown = page.locator(".overview").inner_text()
    for words in ("Card A is nearly full", "22 GB of 24 GB", "Running", "Waiting", "As of"):
        report.expect(words in shown, f"{look_of}: the overview says {words!r}")
    page.screenshot(path=str(out / f"{look_of}-overview.png"), full_page=True)
    fits(report, page, f"{look_of} overview")
    context.close()


def calm_and_own(report: Report, browser: Any, url: str, home: Path, out: Path) -> None:
    (home / "extra/desk/calm").write_text("")
    kdx(home, "config", "set", "core.ui.console_home", "desk/now")
    page = browser.new_page()
    page.goto(f"{url}#login={link_code(home)}")
    page.wait_for_selector("h1:has-text('Memory')")
    page.wait_for_selector(".ov-track")
    report.expect("#/home" in page.url or "#" not in page.url, f"own home: {page.url} is Home")
    page.screenshot(path=str(out / "own-home.png"), full_page=True)
    page.goto(f"{url}#/home/overview")
    page.wait_for_selector("[data-home=now] .big-sentence")
    text = page.locator("[data-home=now]").inner_text()
    report.expect(text.strip() == "Nothing needs you", f"a calm Home says so ({text!r})")
    page.screenshot(path=str(out / "calm-home.png"), full_page=True)
    (home / "extra/desk/broken").write_text("")
    page.reload()
    page.wait_for_selector(".need")
    text = page.locator("[data-home=now]").inner_text()
    report.expect("Late loans: could not be read" in text, f"a broken card is said ({text!r})")
    page.context.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Check Home and the overview in a browser.")
    parser.add_argument("--out", type=Path, default=Path("overview-check-out"))
    parser.add_argument("--chromium", default=os.environ.get("KDX_CHROMIUM", "/usr/bin/chromium"))
    args = parser.parse_args()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("[!] playwright is missing: uv run --no-project --with playwright ...")
        return 2
    args.out.mkdir(parents=True, exist_ok=True)
    home = Path(tempfile.mkdtemp(prefix="kdx-overview-check-"))
    make_project(home)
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
            calm_and_own(report, browser, url, home, args.out)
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
