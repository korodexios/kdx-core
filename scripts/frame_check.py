#!/usr/bin/env python3
"""Open the console in every frame a project may choose and count its menus, on a desk and a phone.

    uv run --no-project --with playwright python scripts/frame_check.py [--out DIR]
        [--frames two,one,tabs,none] [--chromium PATH]

The script makes a temporary project with three small areas (one screen, three screens, a filling
page without a title bar), starts one daemon and changes its frame in place (no restart). It
checks for each frame of core.ui.frame that:

  - the second menu is a list, a row of chips or nothing, as the frame and the area ask for;
  - an area with one screen has no second menu, "Side list" brings it back and lets it go again,
    and the choice survives a reload;
  - on a phone the areas are one row above the content, nothing is wider than the window, and
    every button that shows is at least 40 px high;
  - a page with bare = true has no title bar and its buttons are in the View menu;
  - a module that brings a second screen shows the menu without a reload;
  - the browser reports no error.

Screenshots go to --out [frame-check-out]; look at them. Two frames at once in two processes take
half the time. Exit codes: 0 clean, 1 problems, 2 setup error.
"""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ui_check import REPO, Report, free_port, kdx, link_code, wait_for

TOUR_DONE = '{"settings": {"tour": "done"}}'
FRAMES = ("two", "one", "tabs", "none")
PANEL = """
[[ui.panels]]
id = "{id}"
type = "text"
title = "{title}"
text = "The screen called {title}."
"""
HEAD = '[module]\nname = "{name}"\ndescription = "Demo."\nversion = "0.1.0"\n'
HEAD += 'entrypoint = "module.MODULE"\nenabled = true\nrequires_core = ">=0.1"\n'
HEAD += '[ui]\ntitle = "{title}"\nicon = "document"\norder = {order}\n'
DESK = """
[[ui.panels]]
id = "page"
type = "embed"
title = "Desk"
src = "/desk/"
height = "fill"
bare = true
"""
MODULE = '''"""A demo module."""
from pathlib import Path

from kdx_core.kernel.contract import Module
from kdx_core.kernel.ipc import IpcStaticMount


class Demo(Module):
    name = "{name}"
    version = "0.1.0"
    description = "Demo."

    def static_dirs(self):
        folder = Path(__file__).parent / "page"
        if not folder.is_dir():
            return ()
        return (IpcStaticMount("/{name}", directory=folder, embeddable=True),)


MODULE = Demo()
'''
# what each frame offers for the area with three screens; "" for the one with a single screen
OFFERS = {"two": "list", "one": "chips", "tabs": "chips", "none": ""}
SEEN = """() => {
  const on = (id) => { const e = document.getElementById(id); return Boolean(e && e.getClientRects().length); };
  const box = document.getElementById("ribbon").getBoundingClientRect();
  const wide = [...document.querySelectorAll("body *")].filter((e) => {
    const r = e.getBoundingClientRect();
    if (!r.width || r.right <= innerWidth + 1) return false;
    for (let p = e.parentElement; p; p = p.parentElement) {
      if (getComputedStyle(p).overflowX !== "visible" && p.getBoundingClientRect().right <= innerWidth + 1) return false;
    }
    return true;
  }).map((e) => e.id || e.className || e.tagName);
  const low = [...document.querySelectorAll("button:not(.skip), a.pin")].filter((e) => {
    const r = e.getBoundingClientRect(); return r.width && r.height && r.height < 40 && !e.classList.contains("splitter");
  }).map((e) => e.id || e.className || e.textContent);
  return { list: on("side"), chips: on("chips"), ribbon: on("ribbon"), row: box.width > box.height,
    top: on("btn-view"), corner: on("btn-corner"), title: Boolean(document.querySelector("#surface .title-row")),
    wide, low, chip: [...document.querySelectorAll(".chip-item")].map((e) => e.textContent) };
}"""


def make_module(root: Path, name: str, title: str, order: int, panels: str) -> None:
    folder = root / "extra" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "__init__.py").write_text("")
    (folder / "module.py").write_text(MODULE.replace("{name}", name))
    head = HEAD.format(name=name, title=title, order=order)
    (folder / "kdx_module.toml").write_text(head + panels)


def make_project(root: Path) -> None:
    single = PANEL.format(id="only", title="Only one")
    many = "".join(
        PANEL.format(id=name, title=name.title()) for name in ("first", "second", "third")
    )
    make_module(root, "notes", "Notes", 10, single)
    make_module(root, "orders", "Orders", 20, many)
    make_module(root, "desk", "Desk", 30, DESK)
    page = root / "extra/desk/page"
    page.mkdir()
    (page / "index.html").write_text("<!doctype html><title>Desk</title><h1>My desk</h1>")


def run_daemon(home: Path) -> tuple[subprocess.Popen[bytes], str]:
    (home / "kdx.yml").write_text(
        "core:\n  log: {file_enabled: false}\n  modules: {extra_paths: ['extra']}\n",
        encoding="utf-8",
    )
    port = free_port()
    command = ["uv", "run", "--project", str(REPO), "kdx", "--home", str(home), "--no-log-file"]
    with (home / "daemon.log").open("wb") as log:
        daemon = subprocess.Popen(
            [*command, "-y", "run", "--ipc-port", str(port)],
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    return daemon, f"http://127.0.0.1:{port}/ui/"


def visit(page: Any, area: str) -> dict[str, Any]:
    page.evaluate("(area) => { location.hash = `#/${area}`; }", area)
    page.wait_for_function(
        "(area) => document.querySelector(`#ribbon [data-area=${area}]`)"
        ".getAttribute('aria-current') === 'true'",
        arg=area,
    )
    page.wait_for_timeout(250)
    return dict(page.evaluate(SEEN))


def look(report: Report, browser: Any, url: str, home: Path, frame: str, out: Path) -> None:
    for mode, width, height in (("desk", 1280, 800), ("phone", 390, 780)):
        where = f"{frame} {mode}"
        context = browser.new_context(viewport={"width": width, "height": height})
        page = context.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda error, found=errors: found.append(str(error)))
        page.goto(f"{url}#login={link_code(home)}")
        page.wait_for_selector("#ribbon .ribbon-item", state="attached")
        page.wait_for_function("() => document.getElementById('token-gate').hidden")
        phone = mode == "phone"
        # a wall display keeps no menu; on a phone the project gets the areas and the chips
        offer = "chips" if phone and frame == "none" else OFFERS[frame]
        seen = visit(page, "orders")
        shown = "list" if seen["list"] else "chips" if seen["chips"] else ""
        drawer = phone and offer == "list"
        report.expect(
            shown == offer or (drawer and shown == ""),
            f"{where}: three screens are offered as {offer or 'nothing'} ({shown or 'nothing'})",
        )
        if drawer:
            page.click("#btn-list")
            report.expect(
                page.locator("#side .tree-node").count() == 3, f"{where}: ≡ opens the list"
            )
            page.screenshot(path=str(out / f"{frame}-{mode}-drawer.png"))
            page.click("#side-back")
        if offer == "chips":
            report.expect(seen["chip"] == ["First", "Second", "Third"], f"{where}: {seen['chip']}")
            page.click(".chip-item[data-panel=second]")
            said = page.locator("#surface").inner_text()
            report.expect("The screen called Second." in said, f"{where}: a chip opens its screen")
            current = page.locator(".chip-item[aria-current=page]").inner_text()
            report.expect(current == "Second", f"{where}: the open one is marked ({current})")
        page.screenshot(path=str(out / f"{frame}-{mode}-orders.png"))
        bar = frame == "none" and not phone
        report.expect(seen["ribbon"] != bar, f"{where}: the areas show unless there is no menu")
        report.expect(seen["corner"] == bar, f"{where}: the corner button only without menus")
        if not bar:
            report.expect(seen["row"] == (phone or frame == "tabs"), f"{where}: areas in a row")
        report.expect(
            not seen["wide"], f"{where}: nothing is wider than the window {seen['wide'][:4]}"
        )
        if phone:
            report.expect(not seen["low"], f"{where}: every button is 40 px high {seen['low'][:6]}")
        single = visit(page, "notes")
        report.expect(
            not single["list"] and not single["chips"], f"{where}: one screen, no second menu"
        )
        page.screenshot(path=str(out / f"{frame}-{mode}-notes.png"))
        desk = visit(page, "desk")
        page.screenshot(path=str(out / f"{frame}-{mode}-desk.png"))
        report.expect(not desk["title"], f"{where}: a bare page has no title bar")
        if not bar:
            page.click("#btn-view")
            pins = page.locator("#view-menu .pin").count()
            report.expect(pins == 3, f"{where}: its three buttons are in the View menu ({pins})")
            page.keyboard.press("Escape")
        else:
            page.click("#btn-corner")
            report.expect(
                page.locator("#palette").is_visible(), f"{where}: the corner opens search"
            )
            page.keyboard.press("Escape")
        report.expect(not errors, f"{where}: no error in the page {errors[:2]}")
        context.close()


def keep_and_let_go(report: Report, browser: Any, url: str, home: Path, out: Path) -> None:
    """The person's side of it, and a module that grows while the page is open."""
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    page = context.new_page()
    page.clock.install()
    page.goto(f"{url}#login={link_code(home)}")
    page.wait_for_selector("#ribbon .ribbon-item", state="attached")
    page.clock.run_for(500)

    def showing(area: str) -> bool:
        page.evaluate("(area) => { location.hash = `#/${area}`; }", area)
        page.clock.run_for(600)
        return bool(page.evaluate(SEEN)["list"])

    report.expect(not showing("notes") and showing("orders"), "auto: only the area with a choice")
    showing("notes")
    page.click("#btn-view")
    box = page.locator("#view-menu [data-pane=side]")
    report.expect(not box.is_checked(), "the View menu says that the side list is not on screen")
    box.click()
    page.clock.run_for(1500)
    page.keyboard.press("Escape")
    report.expect(showing("notes"), "ticking it keeps the list for one item")
    page.reload()
    page.wait_for_selector("#ribbon .ribbon-item", state="attached")
    page.clock.run_for(500)
    report.expect(showing("notes"), "the choice survives a reload")
    page.keyboard.press("Control+b")
    page.clock.run_for(1500)
    report.expect(not showing("notes") and showing("orders"), "Ctrl+B lets go of it again")
    showing("notes")
    two = PANEL.format(id="only", title="Only one") + PANEL.format(id="more", title="One more")
    make_module(home, "notes", "Notes", 10, two)
    said = kdx(home, "module-reload", "notes")
    report.expect(said.returncode == 0, f"the module is loaded again {said.stderr[-200:]}")
    page.clock.run_for(80_000)
    page.wait_for_timeout(400)
    page.clock.run_for(500)
    report.expect(bool(page.evaluate(SEEN)["list"]), "a second screen brings the menu, no reload")
    page.screenshot(path=str(out / "two-second-screen.png"))
    context.close()


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("--out", type=Path, default=Path("frame-check-out"))
    parser.add_argument("--frames", default=",".join(FRAMES))
    parser.add_argument("--chromium", default=os.environ.get("KDX_CHROMIUM", "/usr/bin/chromium"))
    args = parser.parse_args(argv)
    frames = [name for name in args.frames.split(",") if name]
    if not frames or set(frames) - set(FRAMES):
        print(f"[!] --frames takes {', '.join(FRAMES)}", file=sys.stderr)
        return 2
    from playwright.sync_api import sync_playwright

    args.out.mkdir(parents=True, exist_ok=True)
    report = Report()
    home = Path(tempfile.mkdtemp(prefix="kdx-frame-check-"))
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
            for frame in frames:
                kdx(home, "config", "set", "core.ui.frame", frame)
                look(report, browser, url, home, frame, args.out)
            if "two" in frames:
                kdx(home, "config", "set", "core.ui.frame", "two")
                keep_and_let_go(report, browser, url, home, args.out)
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
