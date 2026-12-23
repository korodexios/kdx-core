#!/usr/bin/env python3
"""Read a handbook in a "pages" panel: the console and, when built, a page of the project.

    uv run --no-project --with playwright python scripts/pages_check.py [--out DIR]
        [--app DIST] [--chromium PATH]

A temporary project has a module with seven pages under pages. The script goes through the screen
on a desk (1440 px, dark), and on a phone (390 px, light). It checks that:

  - the list shows pages under pages, a branch closes and stays closed when the list is read again;
  - the path above the text names the pages above and opens them;
  - Previous and Next go through the reading order, also into a closed branch, which then opens;
  - a link opens its page and Back returns; the filter finds a page in a closed branch;
  - nothing is wider than the window, on a phone every button is at least 44 px high.

--app checks the screen as a page of the project draws it: DIST is the folder a vue or react
template was built into. Screenshots go to --out [pages-check-out]; look at them.
Exit codes: 0 clean, 1 problems, 2 setup error.
"""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from frame_check import TOUR_DONE, run_daemon
from reader_check import Screen
from ui_check import Report, kdx, link_code, wait_for

TOML = """
[module]
name = "desk"
description = "The handbook of the greenhouse."
version = "0.1.0"
entrypoint = "module.MODULE"
enabled = true
requires_core = ">=0.1"

[ui]
title = "Desk"
icon = "document"
order = 10
"""
PANEL = """
[[ui.panels]]
id = "handbook"
type = "pages"
title = "Handbook"
source = "/api/v1/desk/pages"
detail = { source = "/api/v1/desk/page?id={id}" }
empty = "Nothing is written yet"
refresh = 1
"""
MODULE = '''"""A handbook."""
from pathlib import Path

from kdx_core.kernel.contract import Module
from kdx_core.kernel.ipc import IpcRoute, IpcStaticMount
from kdx_core.kernel.ui_pages import document, page, pages_payload

PAGES = [
    page("start", "Start here"),
    page("pumps", "Pumps", note="Three of them, in the cellar."),
    page("seal", "Change the seal", parent="pumps"),
    page("ring", "The ring that fits", parent="seal"),
    page("winter", "Before the winter", parent="pumps"),
    page("beds", "Beds"),
    page("skl", "Skleník", parent="beds"),
]
TEXT = "# {title}\\n\\nWhat to do, **step by step**.\\n\\n1. Close the valve.\\n2. Wait.\\n\\n" + (
    "Water stays in the pipe for a while, so keep a bucket near.\\n\\n" * 9
)


class Desk(Module):
    name = "desk"
    description = "The handbook of the greenhouse."
    version = "0.1.0"

    def static_dirs(self):
        dist = Path(__file__).parent / "dist"
        return (IpcStaticMount("/app", directory=dist),) if dist.is_dir() else ()

    def ipc_routes(self):
        return tuple(
            IpcRoute(path=f"/api/v1/desk/{name}", handler=call, module="desk")
            for name, call in (("pages", self.pages), ("page", self.page))
        )

    def pages(self, _request):
        return pages_payload(PAGES)

    def page(self, request):
        names = {row["id"]: row["title"] for row in PAGES}
        return document(TEXT.format(title=names[str(request.argument("id"))]))


MODULE = Desk()
'''
SEEN = "(title) => document.querySelector('.reader-page h2')?.textContent === title"
Parts = tuple[Callable[["Handbook"], None], ...]
SCREENS = (("desk", 1440, 900, "dark"), ("phone", 390, 780, "light"))


class Handbook(Screen):
    """The pages on one page of the browser, at one size."""

    def reads(self, title: str) -> bool:
        try:
            self.page.wait_for_function(SEEN, arg=title, timeout=8000)
            self.page.wait_for_selector(".reader-page .reader-steps", timeout=8000)
        except Exception:
            return False
        return True

    def path(self) -> list[str]:
        return [str(text) for text in self.page.locator(".reader-link").all_inner_texts()]

    def to_list(self) -> None:
        if self.phone:
            self.page.click(".reader-back")


def structure(screen: Handbook) -> None:
    page = screen.page
    page.goto(f"{screen.base}#/desk/handbook")
    page.wait_for_selector(".reader-row")
    every = ["Start here", "Pumps", "Change the seal", "The ring that fits", "Before the winter"]
    every += ["Beds", "Skleník"]
    screen.expect(screen.rows() == every, f"every page in reading order {screen.rows()}")
    if screen.phone:
        screen.shape("list")
    at = page.evaluate(
        "() => [...document.querySelectorAll('.reader-row b')]"
        ".map((e) => e.getBoundingClientRect().left)"
    )
    screen.expect(at[0] == at[1] < at[2] < at[3] and at[4] == at[2], f"pages under pages {at}")
    page.locator(".reader-page-row", has_text="Pumps").locator("button.reader-branch").click()
    closed = ["Start here", "Pumps", "Beds", "Skleník"]
    screen.expect(screen.rows() == closed, f"a closed branch hides its pages {screen.rows()}")
    page.wait_for_timeout(1600)  # the list is read again every second
    screen.expect(screen.rows() == closed, "it stays closed when the list is read again")


def going(screen: Handbook) -> None:
    page = screen.page
    page.locator(".reader-row", has_text="Pumps").click()
    screen.expect(screen.reads("Pumps"), "a page opens")
    screen.expect(screen.path() == [], "a page at the top has no path")
    page.click(".rd-after")
    screen.expect(screen.reads("Change the seal"), "Next goes on into the closed branch")
    page.click(".rd-after")
    screen.expect(screen.reads("The ring that fits"), "and to the page under it")
    screen.expect(screen.path() == ["Pumps", "Change the seal"], f"the path {screen.path()}")
    screen.expect(screen.hash() == "#/desk/handbook/ring", f"its address ({screen.hash()})")
    screen.shape("page")
    page.locator(".reader-steps").scroll_into_view_if_needed()
    screen.picture("steps")
    page.click(".rd-before")
    screen.expect(screen.reads("Change the seal"), "Previous goes back in the order")
    page.go_back()
    screen.expect(screen.reads("The ring that fits"), "Back returns to the page before")
    page.locator(".reader-link", has_text="Pumps").click()
    screen.expect(screen.reads("Pumps"), "the path opens the page above")
    page.goto(f"{screen.base}#/desk/handbook/ring")
    page.reload()
    screen.expect(screen.reads("The ring that fits"), "a link opens its page")
    screen.to_list()
    screen.expect("The ring that fits" in screen.rows(), "and the branches above it")
    page.locator(".reader-page-row", has_text="Beds").locator("button.reader-branch").click()
    page.fill(".reader-find input", "SKLENIK")
    screen.expect(screen.rows() == ["Skleník"], f"the filter looks everywhere {screen.rows()}")


def look(report: Report, browser: Any, where: tuple[str, str, Path, Path], parts: Parts) -> None:
    url, base, home, out = where
    for mode, width, height, scheme in SCREENS:
        context = browser.new_context(
            viewport={"width": width, "height": height}, color_scheme=scheme
        )
        page = context.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda error, found=errors: found.append(str(error)))
        page.goto(f"{url}#login={link_code(home)}")
        page.wait_for_function("() => document.getElementById('token-gate').hidden")
        name = "app" if base != url else "console"
        screen = Handbook(report, page, base, f"{name} {mode} {scheme}", out)
        for part in parts:
            part(screen)
        report.expect(not errors, f"{screen.where}: no error in the page {errors[:2]}")
        context.close()


def check(argv: list[str], doc: str, name: str, panel: str, module: str, parts: Parts) -> int:
    """Start a project with *module* and go through *parts* on every screen."""
    parser = argparse.ArgumentParser(description=doc.split("\n", 1)[0])
    parser.add_argument("--out", type=Path, default=Path(f"{name}-check-out"))
    parser.add_argument("--app", type=Path, help="a built page (its dist folder) to check as well")
    parser.add_argument("--chromium", default=os.environ.get("KDX_CHROMIUM", "/usr/bin/chromium"))
    args = parser.parse_args(argv)
    from playwright.sync_api import sync_playwright

    args.out.mkdir(parents=True, exist_ok=True)
    report = Report()
    home = Path(tempfile.mkdtemp(prefix=f"kdx-{name}-check-"))
    folder = home / "extra/desk"
    folder.mkdir(parents=True)
    if args.app:
        shutil.copytree(args.app, folder / "dist")
    (folder / "__init__.py").write_text("")
    (folder / "module.py").write_text(module, encoding="utf-8")
    (folder / "kdx_module.toml").write_text(TOML + panel, encoding="utf-8")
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
            base = url.replace("/ui/", "/app/") if args.app else url
            look(report, browser, (url, base, home, args.out), parts)
            browser.close()
    finally:
        os.killpg(daemon.pid, signal.SIGTERM)
        daemon.wait(timeout=30)
        shutil.rmtree(home, ignore_errors=True)
    problems = len(report.problems)
    print(f"[{'✓' if not problems else '✗'}] {problems} problem(s); screenshots in {args.out}")
    return 1 if problems else 0


def main(argv: list[str]) -> int:
    return check(argv, __doc__ or "", "pages", PANEL, MODULE, (structure, going))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
