#!/usr/bin/env python3
"""Use the console as people do and look for lost work, lost focus and leftovers of the last person.

    uv run --no-project --with playwright python scripts/console_state_check.py [--out DIR]
        [--chromium PATH]

The script makes a temporary project with one small module and two accounts, starts its daemon
(as signin_check.py does) and checks in a headless browser that:

  - signing out, and a session that ended elsewhere, leave nothing of that person in the page;
  - a table that refreshes keeps a half-filled row form and the result of a row's command;
  - the keyboard focus survives a redraw and stays inside an open dialog;
  - a double click runs a command once, a mistyped address opens a page, a dead daemon is said;
  - a picture from a blob is allowed, and the browser's own parts follow the theme.

Screenshots go to --out [console-state-out]. Exit codes: 0 clean, 1 problems, 2 setup error.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from signin_check import REPO, Report, kdx, start_daemon, wait_for

SECRET = "tangerine-mountain-91"
MANIFEST = """[ui]
title = "Stock"
[[ui.panels]]
id = "shelf"
type = "table"
title = "Shelf"
source = "/api/v1/stock"
path = "rows"
refresh = 1
columns = [{ key = "name", label = "Name" }, { key = "read", label = "Read" }]
[[ui.panels.actions]]
id = "take"
label = "Take"
command = "stock take"
args = { name = "{name}" }
form = true
[[ui.panels]]
id = "form"
type = "form"
title = "Take one"
command = "stock take"
"""
MODULE = '''"""Demo rows that change at every read."""
from kdx_core.kernel.cli_contract import CliArgument, CliCommand
from kdx_core.kernel.contract import Module
from kdx_core.kernel.ipc import IpcRoute

SEEN = {"reads": 0, "taken": 0}


def take(request):
    SEEN["taken"] += 1
    print("taken", request.option("name"), request.option("note"))
    return 0


def rows(_request):
    SEEN["reads"] += 1
    return {"rows": [{"name": n, "read": SEEN["reads"]} for n in ("nut", "bolt")], **SEEN}


class StockModule(Module):
    name = "stock"
    description = "Demo rows."
    version = "0.1.0"

    def register_cli(self, surface):
        args = tuple(CliArgument((f"--{n}",), dest=n, help=f"The {n}.") for n in ("name", "note"))
        one = CliCommand("take", help="Take one.", module_name="stock", handler=take, args=args)
        surface.add_command(
            CliCommand("stock", help="Stock.", module_name="stock", subcommands=(one,))
        )

    def ipc_routes(self):
        return (IpcRoute(path="/api/v1/stock", handler=rows, module="stock"),)


MODULE = StockModule()
'''
BLOB = """new Promise((done) => {
  const drawing = '<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>';
  const url = URL.createObjectURL(new Blob([drawing], { type: "image/svg+xml" }));
  const image = new Image();
  image.onload = () => done(true);
  image.onerror = () => done(false);
  image.src = url;
})"""
FOCUS_IN = "(id) => document.getElementById(id).contains(document.activeElement)"


class Walk:
    """One browser and the checks in it; every check starts from its own page."""

    def __init__(self, base: str, home: Path, out: Path, browser: Any) -> None:
        self.base, self.home, self.out, self.browser = base, home, out, browser
        self.report = Report()

    def person(self, name: str) -> Any:
        page = self.browser.new_context(color_scheme="light").new_page()
        page.set_default_timeout(10000)
        page.on("pageerror", lambda e: self.report.expect(False, f"script error: {e}"))
        page.goto(self.base)
        self.sign_in(page, name)
        return page

    def sign_in(self, page: Any, name: str) -> None:
        page.wait_for_selector("#signin-form:not([hidden])")
        page.fill("#signin-name", name)
        page.fill("#signin-password", SECRET)
        page.click('#signin-form button[type="submit"]')
        page.wait_for_selector("#token-gate", state="hidden")
        page.wait_for_selector("#ribbon .ribbon-item")
        page.wait_for_timeout(500)
        if page.locator('button:text-is("Skip")').count():
            page.click('button:text-is("Skip")')  # the first-run tour

    def open(self, page: Any, route: str) -> None:
        page.evaluate("(to) => { location.hash = to; }", f"#/{route}")
        page.wait_for_timeout(900)

    def shot(self, page: Any, name: str) -> None:
        page.screenshot(path=str(self.out / f"{name}.png"))

    def next_person(self) -> None:
        page = self.person("alma")
        self.open(page, "activity/audit")
        rows = page.locator("#surface tbody tr").count()
        self.report.expect(rows > 0, f"the admin sees the audit log ({rows} rows)")
        page.click("#state-pill")
        page.click('#conn button:has-text("Sign out")')
        page.wait_for_selector("#signin-form:not([hidden])")
        page.wait_for_timeout(800)
        left = page.evaluate("document.querySelectorAll('#surface tbody tr').length")
        self.report.expect(left == 0, "signing out empties the page")
        said = page.locator("#token-gate").inner_text()
        self.report.expect("Signed out." in said, "and the page says so")
        self.shot(page, "signed-out")
        self.sign_in(page, "vera")
        self.open(page, "activity/audit")
        rows = page.locator("#surface tbody tr").count()
        self.report.expect(rows <= 1, f"the next person sees no audit rows of the admin ({rows})")

    def ended_elsewhere(self) -> None:
        page = self.person("tom")
        kdx(self.home, "users", "remove", "tom", "--yes")
        try:
            page.wait_for_selector("#token-gate", state="visible", timeout=25000)
            ended = True
        except Exception:  # playwright's own timeout error
            ended = False
        self.report.expect(ended, "a removed user's open page asks to sign in by itself")

    def refreshing_table(self) -> None:
        page = self.person("alma")
        self.open(page, "stock/shelf")
        page.locator('#surface button:has-text("Take")').first.click()
        note = page.locator('#surface .row-form input[id$="-note"]')
        note.fill("half a thought")
        before = page.locator("#surface tbody tr").first.inner_text()
        page.wait_for_timeout(2600)
        self.report.expect(
            before != page.locator("#surface tbody tr").first.inner_text(), "the table refreshed"
        )
        kept = note.count() == 1 and note.input_value() == "half a thought"
        self.report.expect(kept, "a half-filled row form survives the refresh")
        if kept:
            page.click('#surface .row-form button[type="submit"]')
            page.wait_for_timeout(3500)
            shown = page.locator("#surface .runs").all_inner_texts()
            self.report.expect("half a thought" in "".join(shown), "and so does its result")
        self.shot(page, "row-result")
        self.open(page, "stock/form")
        taken = "fetch('/api/v1/stock').then((r) => r.json()).then((v) => v.taken)"
        count = page.evaluate(taken)
        page.dblclick('#surface form button[type="submit"]')
        page.wait_for_timeout(1500)
        self.report.expect(page.evaluate(taken) == count + 1, "a double click runs it once")

    def keyboard(self) -> None:
        page = self.person("alma")
        page.focus('#ribbon [data-area="stock"]')
        page.keyboard.press("Enter")
        page.wait_for_timeout(900)
        held = page.evaluate("document.activeElement.dataset.area || ''")
        self.report.expect(held == "stock", f"the focus stays on the area just opened ({held!r})")
        self.open(page, "settings/appearance")
        page.focus("#look-technical")
        page.keyboard.press("Space")
        page.wait_for_timeout(900)
        held = page.evaluate("document.activeElement.id")
        self.report.expect(held == "look-technical", f"and on a setting just changed ({held!r})")
        for keys, dialog in (("Control+k", "palette"), ("?", "shortcuts")):
            page.evaluate("document.activeElement.blur()")
            page.keyboard.press(keys)
            page.wait_for_selector(f"#{dialog}", state="visible")
            inside = True
            for _ in range(8):
                page.keyboard.press("Tab")
                away = page.evaluate("document.activeElement !== document.body")
                inside = inside and (not away or page.evaluate(FOCUS_IN, dialog))
            self.report.expect(inside, f"Tab stays inside the open {dialog}")
            page.keyboard.press("Escape")
            page.wait_for_selector(f"#{dialog}", state="hidden")
        self.report.expect(
            not page.evaluate("document.querySelectorAll('[inert]').length"),
            "a closed dialog wakes the page again",
        )

    def two_windows(self) -> None:
        first = self.person("alma")
        second = first.context.new_page()
        second.goto(self.base)
        second.wait_for_selector("#ribbon .ribbon-item")
        for page, route in ((first, "stock/shelf"), (second, "stock/form")):
            self.open(page, route)
            page.click('#surface button[aria-pressed="false"]:has-text("Pin to Home")')
            page.wait_for_timeout(1500)
        stored = "fetch('/api/v1/ui/prefs').then((r) => r.json()).then((v) => v.layout.favorites)"
        both = {"stock/shelf", "stock/form"} <= set(second.evaluate(stored))
        self.report.expect(both, "two windows that each pin a screen keep both pins")
        for page, state in ((first, "error"), (second, "ok")):
            self.open(page, "settings/appearance")
            field = page.locator(f"#look-state-{state}")
            field.evaluate(
                "(e) => { e.value = '#c04a00'; e.dispatchEvent(new Event('change', {bubbles: true})) }"
            )
            page.wait_for_timeout(1500)
        kept = second.evaluate(stored.replace("layout.favorites", "settings.states.colors"))
        self.report.expect({"error", "ok"} <= set(kept), f"and both status colours ({kept})")

    def role_changed(self) -> None:
        page = self.person("tom")
        self.open(page, "stock/form")
        run = page.locator('#surface form button[type="submit"]')
        self.report.expect(run.is_enabled(), "an operator may run the form")
        kdx(self.home, "users", "role", "tom", "viewer")
        page.wait_for_timeout(22000)
        self.report.expect(not run.is_enabled(), "made a viewer meanwhile, the open page follows")

    def small_things(self) -> None:
        page = self.person("alma")
        self.report.expect(page.evaluate(BLOB), "a picture from a blob is allowed")
        self.open(page, "settings/appearance")
        page.select_option("#look-theme", "graphite")
        page.wait_for_timeout(700)
        scheme = page.evaluate("getComputedStyle(document.documentElement).colorScheme")
        self.report.expect(scheme == "dark", f"a dark theme on a light system is dark ({scheme})")
        page.goto(self.base + "#/%")
        page.reload()
        page.wait_for_timeout(1500)
        self.report.expect(
            page.locator("#surface").inner_text().strip() != "", "a mistyped address opens a page"
        )
        page.route("**/api/**", lambda route: route.abort())
        page.evaluate("document.getElementById('banner-retry').click()")
        page.wait_for_timeout(500)
        banner = page.locator("#banner")
        self.report.expect(
            banner.is_visible() and "15" in banner.inner_text(), "a daemon that is gone is said"
        )
        self.shot(page, "offline")


def run(base: str, home: Path, out: Path, chromium: str) -> list[str]:
    from playwright.sync_api import sync_playwright

    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chromium, args=["--no-sandbox"])
        walk = Walk(base, home, out, browser)
        for step in (
            walk.next_person,
            walk.refreshing_table,
            walk.keyboard,
            walk.two_windows,
            walk.role_changed,
            walk.small_things,
            walk.ended_elsewhere,
        ):
            try:
                step()
            except Exception as error:  # one broken walk must not hide the others
                walk.report.expect(False, f"{step.__name__}: {str(error).splitlines()[0]}")
        browser.close()
    return walk.report.problems


def seed(home: Path) -> None:
    module = home / "extra" / "stock"
    module.mkdir(parents=True)
    kdx(home, "config", "set", "core.modules.extra_paths", json.dumps([str(module.parent)]))
    (module / "__init__.py").write_text(MODULE, encoding="utf-8")
    (module / "kdx_module.toml").write_text(MANIFEST, encoding="utf-8")
    for name, role in (("alma", "admin"), ("vera", "viewer"), ("tom", "operator")):
        command = ["uv", "run", "--project", str(REPO), "kdx", "--home", str(home), "-y"]
        added = subprocess.run(
            [*command, "users", "add", name, "--role", role, "--password-stdin"],
            input=SECRET + "\n",
            capture_output=True,
            text=True,
            timeout=180,
        )
        if added.returncode:
            raise SystemExit(f"[!] could not add {name}: {added.stderr or added.stdout}")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--out", type=Path, default=Path("console-state-out"))
    parser.add_argument("--chromium", default=os.environ.get("KDX_CHROMIUM", "/usr/bin/chromium"))
    args = parser.parse_args(argv)
    if not Path(args.chromium).exists():
        print(f"[!] no browser at {args.chromium}", file=sys.stderr)
        return 2
    temp = Path(tempfile.mkdtemp(prefix="kdx-state-"))
    seed(temp)
    daemon, url = start_daemon(temp)
    try:
        if not wait_for(url, 90):
            print(f"[!] the daemon did not start:\n{(temp / 'daemon.log').read_text()}")
            return 2
        problems = run(url, temp, args.out, args.chromium)
    finally:
        os.killpg(daemon.pid, signal.SIGTERM)
        daemon.wait(timeout=30)
        shutil.rmtree(temp, ignore_errors=True)
    print(f"[{'✓' if not problems else '✗'}] {len(problems)} problem(s); screenshots in {args.out}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
