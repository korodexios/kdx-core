#!/usr/bin/env python3
"""See what a click says: links between items, words for each result, a task that stops, a name.

    uv run --no-project --with playwright python scripts/links_check.py [--out DIR] [--chromium PATH]

On a desk and a phone the script checks that:

  - a link in a text and a [[Name]] open the item they name; an unknown one stays words;
  - an answer that ends with a declared result code says the words for that result;
  - the details of a row in a long table scroll into view, and a time in them is a date;
  - a running queue task that is asked to stop is shown as stopping, then as cancelled;
  - a setting shows its name, and its layer in words;
  - a page without a build gets a file with its name from /api/v1/ui/client.js;
  - a name the daemon does not know gets a page with the command, in the reader's language;
  - the browser asks for nothing that is missing and reports no error.

Screenshots go to --out [links-check-out]; look at them. Exit codes: 0 clean, 1 problems, 2 setup error.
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

TOML = """
[module]
name = "shelf"
description = "Demo."
version = "0.1.0"
entrypoint = "module.MODULE"
enabled = true
requires_core = ">=0.1"
[ui]
title = "Shelf"
icon = "document"
[[ui.panels]]
id = "notes"
type = "reader"
title = "Notes"
source = "/api/v1/shelf/notes"
detail = { source = "/api/v1/shelf/note?id={id}" }
[[ui.panels.actions]]
id = "seal"
label = "Seal"
command = "shelf seal"
args = { note = "{id}" }
done = { SUCCESS = "It is sealed.", WAITS = "It waits for a second person." }
[[ui.panels]]
id = "parts"
type = "table"
title = "Parts"
source = "/api/v1/shelf/parts"
columns = ["name"]
detail = { source = "/api/v1/shelf/part?name={name}", path = "", kinds = { made = "time" } }
[[ui.panels]]
id = "options"
type = "settings"
title = "Options"
module = "shelf"
"""
MODULE = '''"""A demo module."""
import time
from pathlib import Path

from kdx_core.config.schema import ConfigField, ConfigKind
from kdx_core.kernel.cli_contract import CliArgument, CliCommand
from kdx_core.kernel.contract import Module
from kdx_core.kernel.ipc import IpcResponse, IpcRoute, IpcStaticMount
from kdx_core.kernel.ui_reader import document, item, items_payload

TEXTS = {
    "n1": "Read [the second](second.md) or [[Second]], not [a stranger](stranger.md).",
    "n2": "The second note.",
}


class Shelf(Module):
    name = "shelf"
    version = "0.1.0"
    description = "Demo."

    def config_schema(self):
        return (ConfigField("limit", kind=ConfigKind.INT, default=3, label="How many at once"),)

    def start(self):
        self.require_context().queue.handle("slow", self.slow)

    def slow(self, task):
        while not task.cancel_requested():
            time.sleep(0.1)
        time.sleep(7)  # longer than the list needs to read itself again

    def static_dirs(self):
        return (IpcStaticMount("/shelf", directory=Path(__file__).parent / "web"),)

    def ipc_routes(self):
        place = "shelf/notes/n2"
        links = {"second.md": place, "Second": place}
        notes = items_payload([item("n1", "First"), item("n2", "Second")])
        parts = [{"name": f"part {n}"} for n in range(60)]
        named = (("Content-Disposition", "attachment; filename*=UTF-8\'\'spr%C3%A1va.txt"),)
        return (
            IpcRoute("/api/v1/shelf/notes", lambda request: notes),
            IpcRoute(
                "/api/v1/shelf/note",
                lambda request: document(TEXTS[request.query["id"][0]], links=links),
            ),
            IpcRoute("/api/v1/shelf/parts", lambda request: parts),
            IpcRoute("/api/v1/shelf/part", lambda request: {"made": 1798045139.08}),
            IpcRoute(
                "/api/v1/shelf/file", lambda request: IpcResponse(b"hello", "text/plain", headers=named)
            ),
        )

    def register_cli(self, surface):
        surface.add_command(
            CliCommand(
                name="shelf",
                help="Notes.",
                module_name=self.name,
                subcommands=(
                    CliCommand(
                        name="seal",
                        help="Seal a note.",
                        handler=lambda request: 30,
                        args=(CliArgument(("note",), help="The note."),),
                        outcome_codes={30: "WAITS"},
                    ),
                ),
            )
        )


MODULE = Shelf()
'''
PAGE = '<!doctype html><title>Plain</title><script type="module" src="page.js"></script>'
PAGE_JS = """import { connect, file } from "/api/v1/ui/client.js";
await connect();
const { blob, name } = await file("/api/v1/shelf/file");
const lost = await file("/api/v1/shelf/none").catch((error) => error.status);
window.found = { name, text: await blob.text(), lost };
"""
SIZES = {"desk": (1280, 800), "phone": (390, 780)}


def reader(report: Report, page: Any, url: str, size: str, out: Path) -> None:
    text = page.locator(".reader-main")
    for name in ("the second", "Second"):
        page.goto(f"{url}#/shelf/notes/n1")
        page.wait_for_selector(".reader-main :text('stranger')")
        report.expect(
            text.get_by_role("link", name="a stranger").count() == 0
            and text.get_by_role("button", name="a stranger").count() == 0,
            f"{size}: an address nobody named is words",
        )
        page.screenshot(path=str(out / f"{size}-links.png"))
        text.locator("a, button").get_by_text(name, exact=True).or_(
            text.locator("a, button", has_text=name)
        ).first.click()
        page.wait_for_selector(".reader-main :text('The second note.')")
        report.expect(page.url.endswith("/shelf/notes/n2"), f"{size}: {name} opens it ({page.url})")
    page.locator(".reader").get_by_role("button", name="Seal").click()
    page.wait_for_selector(":text('It waits for a second person.')")
    page.screenshot(path=str(out / f"{size}-result.png"))
    fits(report, page, f"{size} reader")


def details(report: Report, page: Any, url: str, size: str, out: Path) -> None:
    page.goto(f"{url}#/shelf/parts")
    page.get_by_role("button", name="Podrobnosti").first.click()
    shown = page.locator(".detail")
    shown.get_by_text("made", exact=False).first.wait_for()
    page.wait_for_timeout(200)
    box = shown.bounding_box()
    height = SIZES[size][1]
    report.expect(bool(box) and 0 <= box["y"] < height, f"{size}: the details are in view ({box})")
    report.expect("1798045139" not in shown.inner_text(), f"{size}: the time is a date")
    page.screenshot(path=str(out / f"{size}-details.png"))
    page.goto(f"{url}#/shelf/options")
    page.get_by_text("How many at once").first.wait_for()
    report.expect(
        page.get_by_text("vstavaná hodnota").count() > 0, f"{size}: the layer is in Slovak"
    )
    page.screenshot(path=str(out / f"{size}-settings.png"))


def queue(report: Report, page: Any, url: str, home: Path, out: Path) -> None:
    kdx(home, "queue", "submit", "slow")
    page.goto(f"{url}#/job_queue/tasks")
    page.wait_for_selector("table.rows .chip")
    page.wait_for_timeout(1500)
    print(kdx(home, "queue", "cancel", "1").stdout.strip())
    page.wait_for_selector(":text('zastavuje sa')", timeout=15000)
    page.screenshot(path=str(out / "desk-stopping.png"))
    page.wait_for_function("() => !document.body.innerText.includes('zastavuje sa')", timeout=20000)
    report.expect('"cancelled"' in kdx(home, "queue", "list", "--json").stdout, "it was cancelled")


def look(report: Report, browser: Any, url: str, home: Path, size: str, out: Path) -> None:
    width, height = SIZES[size]
    context = browser.new_context(
        viewport={"width": width, "height": height}, locale="sk-SK", has_touch=size == "phone"
    )
    page = context.new_page()
    page.set_default_timeout(10000)
    page.problems = []
    page.on("pageerror", lambda error: page.problems.append(str(error)))
    missing: list[str] = []
    page.on("response", lambda seen: missing.append(seen.url) if seen.status == 404 else None)
    page.goto(f"{url}#login={link_code(home)}")
    page.wait_for_selector("#ribbon [data-area=shelf]")
    reader(report, page, url, size, out)
    details(report, page, url, size, out)
    if size == "desk":
        queue(report, page, url, home, out)
    report.expect(not missing, f"{size}: nothing is missing ({missing})")
    page.goto(url.replace("/ui/", "/shelf/index.html"))
    page.wait_for_function("() => window.found")
    found = page.evaluate("() => window.found")
    wanted = {"name": "správa.txt", "text": "hello", "lost": 404}
    report.expect(found == wanted, f"{size}: a page gets its file ({found})")
    report.expect(not page.problems, f"{size}: no error ({page.problems})")
    context.close()


def refused(report: Report, play: Any, chromium: str, url: str, out: Path) -> None:
    rule = "--host-resolver-rules=MAP kdx.example.org 127.0.0.1"
    browser = play.chromium.launch(executable_path=chromium, args=["--no-sandbox", rule])
    for size, (width, height) in SIZES.items():
        page = browser.new_page(viewport={"width": width, "height": height}, locale="sk-SK")
        page.goto(url.replace("127.0.0.1", "kdx.example.org"))
        text = page.inner_text("body")
        report.expect("kdx ui domain kdx.example.org" in text, f"{size}: the page has the command")
        report.expect("Spustite toto" in text, f"{size}: the page speaks Slovak")
        wide = page.evaluate("() => document.documentElement.scrollWidth > innerWidth")
        report.expect(not wide, f"{size}: the page fits")
        page.screenshot(path=str(out / f"{size}-refused.png"))
    browser.close()


def make(home: Path) -> None:
    folder = home / "extra/shelf"
    (folder / "web").mkdir(parents=True)
    files = {"__init__.py": "", "module.py": MODULE, "kdx_module.toml": TOML}
    files |= {"web/index.html": PAGE, "web/page.js": PAGE_JS}
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Check links, results and names in a browser.")
    parser.add_argument("--out", type=Path, default=Path("links-check-out"))
    parser.add_argument("--chromium", default=os.environ.get("KDX_CHROMIUM", "/usr/bin/chromium"))
    args = parser.parse_args()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("[!] playwright is missing: uv run --no-project --with playwright ...")
        return 2
    args.out.mkdir(parents=True, exist_ok=True)
    home = Path(tempfile.mkdtemp(prefix="kdx-links-check-"))
    make(home)
    os.environ["KDX_CORE__IPC__HOST"] = "0.0.0.0"  # a name is only asked about on a LAN bind
    daemon, url = run_daemon(home)
    del os.environ["KDX_CORE__IPC__HOST"]
    report = Report()
    try:
        if not wait_for(url, 90):
            print(f"[!] the daemon did not start; see {home / 'daemon.log'}", file=sys.stderr)
            return 2
        kdx(home, "ui", "prefs", "patch", TOUR_DONE)
        with sync_playwright() as play:
            browser = play.chromium.launch(executable_path=args.chromium, args=["--no-sandbox"])
            for size in SIZES:
                look(report, browser, url, home, size, args.out)
            browser.close()
            refused(report, play, args.chromium, url, args.out)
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
