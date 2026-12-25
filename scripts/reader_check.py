#!/usr/bin/env python3
"""Read and answer in a "reader" panel: the console and, when built, a page of the project.

    uv run --no-project --with playwright python scripts/reader_check.py [--out DIR]
        [--app DIST] [--chromium PATH]

The script makes a temporary project with a module that has eight notes to answer, starts one
daemon and goes through the screen on a desk (1440 px), in a window of 800 px and on a phone (390
px), dark and light. It checks that:

  - the list stands beside the text, on a phone they are two screens with a way back;
  - the open item is in the address: a link opens it, Back returns, J and K move, an item that is
    gone is said in words;
  - the filter ignores case and accents; an empty list is a sentence;
  - Markdown is drawn, and HTML, a picture from outside or a javascript: link in it does nothing;
  - an answer asks in the bar, says what happened, the item leaves the list and the next is
    offered; a refusal is shown in the command's words; a dangerous answer stands apart and asks;
  - a reload of the list keeps the filter and a question being asked;
  - a page without a build reads, runs a command and draws Markdown with /api/v1/ui/client.js;
  - one button is coloured, nothing is wider than the window, on a phone every button is at least
    44 px high, and the browser reports no error.

--app checks the screen as a page of the project draws it: DIST is the folder a vue or react
template was built into. Screenshots go to --out [reader-check-out]; look at them.
Exit codes: 0 clean, 1 problems, 2 setup error.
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
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from frame_check import TOUR_DONE, run_daemon
from ui_check import Report, kdx, link_code, wait_for

TOML = """
[module]
name = "desk"
description = "Notes that wait for an answer."
version = "0.1.0"
entrypoint = "module.MODULE"
enabled = true
requires_core = ">=0.1"

[ui]
title = "Desk"
icon = "document"
order = 10

[[ui.panels]]
id = "review"
type = "reader"
title = "Review"
source = "/api/v1/desk/notes"
detail = { source = "/api/v1/desk/note?id={id}" }
empty = "Nothing waits for you"
refresh = 1

[[ui.panels.actions]]
id = "approve"
label = "Approve"
command = "desk decide"
args = { id = "{id}", answer = "yes" }
confirm = true
ask = "Write it to the wiki?"
done = "The note is in the wiki."

[[ui.panels.actions]]
id = "later"
label = "Later"
command = "desk decide"
args = { id = "{id}", answer = "later" }

[[ui.panels.actions]]
id = "refuse"
label = "Refuse"
command = "desk decide"
args = { id = "{id}", answer = "no" }
danger = true
ask = "Refuse this note?"
done = "The note is refused."

[[ui.panels]]
id = "answered"
type = "reader"
title = "Answered"
source = "/api/v1/desk/none"
detail = { source = "/api/v1/desk/note?id={id}" }
empty = "Nothing is answered yet"
"""
MODULE = '''"""Notes a person answers."""
from pathlib import Path

from kdx_core.kernel.cli_contract import CliArgument, CliCommand
from kdx_core.kernel.contract import Module
from kdx_core.kernel.ipc import IpcRoute, IpcStaticMount
from kdx_core.kernel.ui_reader import document, item, items_payload

WATERING = """The pump is switched by the **float**, not by the timer. The sensor is in
zone 2 and is read every *10 minutes*.

## What to check

- Zone 1: tomatoes, 12 litres a day
- Zone 2: cucumbers, 9 litres a day
  - in winter every third day is enough
- [x] the float moves freely
- [ ] the filter is clean

> A dry sensor reads 0. That is not a dry bed.

| Zone | Plant | Litres | Every | Remark that makes this table wide on a phone |
|---|---|---|---|---|
| 1 | tomatoes | 12 | day | from May to September |
| 2 | cucumbers | 9 | day | shade at noon |

```
pump --zone 2 --minutes 10 --and-a-long-line-that-scrolls-by-itself-instead-of-the-whole-page
```

More at https://example.org/garden and in [the manual](https://example.org/manual).
"""
HOSTILE = """<img src=x onerror="window.broken = 1"><script>window.broken = 2</script>

![a picture](https://example.org/tracker.png) [a link](javascript:window.broken=3)
"""
TITLES = {
    "n1": ("Skleník: polievanie", WATERING, "waiting", "mira"),
    "n/2": ("Compost: what does not belong", "No meat and no citrus.", "warning", "oto"),
    "n3": ("Weather station: gaps", HOSTILE, "waiting", "tim"),
    "n4": ("Someone else answered", "This one is refused by the command.", "error", "mira"),
    "n5": ("Fuse of the pump", "After the change watch it for ten minutes. " * 60, "ok", "oto"),
    "n6": ("Seeds for spring", "Order before the end of January.", "running", "mira"),
    "n7": ("A key for the shed", "", "", ""),
    "n8": ("Rain barrel", "Close the tap before the frost.", "done", "tim"),
}


class Desk(Module):
    name = "desk"
    version = "0.1.0"
    description = "Notes that wait for an answer."

    def __init__(self):
        super().__init__()
        self.left = dict(TITLES)

    def static_dirs(self):
        here = Path(__file__).parent
        mounts = {"/plain": here / "plain", "/app": here / "dist"}
        return tuple(
            IpcStaticMount(prefix, directory=folder)
            for prefix, folder in mounts.items()
            if folder.is_dir()
        )

    def ipc_routes(self):
        paths = {"notes": self.notes, "note": self.note, "none": lambda _: items_payload([])}
        return tuple(
            IpcRoute(path=f"/api/v1/desk/{name}", handler=call, module="desk")
            for name, call in paths.items()
        )

    def notes(self, _request):
        return items_payload(
            item(key, title, note=text.strip().split("\\n")[0].replace("*", "")[:120], by=by, state=state,
                 at=1766480400.0 - index * 5400)
            for index, (key, (title, text, state, by)) in enumerate(self.left.items())
        )

    def note(self, request):
        key = str(request.argument("id"))
        old = "Its author has replaced it with a newer one." if key == "n/2" else ""
        return document(self.left[key][1], warning=old)

    def register_cli(self, surface):
        arguments = (CliArgument(("id",)), CliArgument(("answer",), choices=("yes", "later", "no")))
        decide = CliCommand("decide", help="Answer a note.", handler=self.decide, args=arguments)
        surface.add_command(CliCommand("desk", help="Notes.", subcommands=(decide,)))

    def decide(self, request):
        from kdx_core.cli.render import write_line

        key, answer = request.option("id"), request.option("answer")
        if key == "n4":
            write_line("The note was changed by oto a minute ago. Read it again.", raw=True)
            return 1
        if answer != "later":
            self.left.pop(key, None)
        write_line(f"{key}: {answer}", raw=True)
        return 0


MODULE = Desk()
'''
PLAIN = """<!doctype html><title>Plain</title>
<main></main><script type="module" src="page.js"></script>"""
PLAIN_JS = """import { api, connect, markdown, run } from "/api/v1/ui/client.js";
const me = await connect();
const { items } = await api("/api/v1/desk/notes");
const refused = await run("desk decide", ["n4", "yes"]);
const said = await run("desk decide", ["n8", "yes"]);
const wrong = await api("/api/v1/desk/nowhere").catch((error) => error.status);
document.querySelector("main").replaceChildren(await markdown("**drawn**"));
window.found = { me: me && me.name, items: items.length, refused, said, wrong };
"""
SIZES = {"desk": (1440, 900), "small": (800, 900), "phone": (390, 780)}
LOOK = """() => {
  const seen = (e) => e.getClientRects().length > 0;
  const root = document.querySelector(".reader");
  const wide = [...document.querySelectorAll("body *")].filter((e) => {
    const r = e.getBoundingClientRect();
    if (!r.width || r.right <= innerWidth + 1) return false;
    for (let p = e.parentElement; p; p = p.parentElement) {
      const inside = p.getBoundingClientRect().right <= innerWidth + 1;
      if (getComputedStyle(p).overflowX !== "visible" && inside) return false;
    }
    return true;
  }).map((e) => e.className || e.tagName);
  const low = [...root.querySelectorAll("button, input[type=search]")].filter(seen)
    .filter((e) => e.getBoundingClientRect().height < 44).map((e) => e.textContent || e.tagName);
  return { wide, low, list: seen(root.querySelector(".reader-side")),
    text: seen(root.querySelector(".reader-main")),
    main: [...root.querySelectorAll(".rd-go")].filter(seen).length };
}"""


class Screen:
    """The reader on one page, at one size."""

    def __init__(self, report: Report, page: Any, base: str, where: str, out: Path) -> None:
        self.report, self.page, self.base, self.where, self.out = report, page, base, where, out
        self.phone = page.viewport_size["width"] <= 800

    def expect(self, ok: object, what: str) -> None:
        self.report.expect(bool(ok), f"{self.where}: {what}")

    def picture(self, name: str) -> None:
        self.page.screenshot(path=str(self.out / f"{self.where.replace(' ', '-')}-{name}.png"))

    def rows(self) -> list[str]:
        return [text.split("\n")[0] for text in self.page.locator(".reader-row").all_inner_texts()]

    def title(self) -> str:
        return str(self.page.locator(".reader-page h2").inner_text())

    def hash(self) -> str:
        return str(self.page.evaluate("location.hash"))

    def shape(self, name: str) -> None:
        seen = self.page.evaluate(LOOK)
        self.expect(
            not seen["wide"], f"{name}: nothing is wider than the window {seen['wide'][:3]}"
        )
        self.expect(seen["main"] <= 1, f"{name}: at most one coloured button ({seen['main']})")
        if self.phone:
            self.expect(not seen["low"], f"{name}: every target is 44 px high {seen['low'][:4]}")
            self.expect(seen["list"] != seen["text"], f"{name}: the list or the text, not both")
        else:
            self.expect(seen["list"] and seen["text"], f"{name}: the list beside the text")
        self.picture(name)

    def click_row(self, title: str) -> None:
        self.page.locator(".reader-row", has_text=title).click()
        self.page.wait_for_function(
            "(t) => document.querySelector('.reader-page h2')?.textContent.includes(t)", arg=title
        )
        self.page.wait_for_function("() => document.querySelector('.reader-page .md')")

    def said(self, text: str) -> bool:
        try:
            self.page.locator(".reader-said", has_text=text).wait_for(timeout=15000)
        except Exception:
            return False
        return True


def reading(screen: Screen) -> None:
    page = screen.page
    page.goto(f"{screen.base}#/desk/review")
    page.wait_for_selector(".reader-row")
    if screen.phone:
        screen.shape("list")
        screen.expect(screen.hash() == "#/desk/review", "the list has the address of the screen")
        screen.click_row("Skleník")
    page.wait_for_selector(".reader-page .md h4")
    screen.expect(screen.title() == "Skleník: polievanie", "the first note is open")
    screen.expect(screen.hash() == "#/desk/review/n1", f"it is in the address ({screen.hash()})")
    drawn = "() => ['strong','em','ul ul','input[type=checkbox]','blockquote','table','pre',"
    drawn += "'a[href]'].filter((s) => !document.querySelector(`.md ${s}`))"
    screen.expect(page.evaluate(drawn) == [], f"Markdown is drawn {page.evaluate(drawn)}")
    screen.shape("text")
    if screen.phone:
        page.go_back()
        page.wait_for_function("() => document.querySelector('[data-view=list]')")
        screen.expect(screen.hash() == "#/desk/review", "Back returns to the list")
    screen.click_row("Compost")
    screen.expect(screen.hash().endswith("/n%2F2"), f"any id is an address ({screen.hash()})")
    screen.expect("newer one" in page.locator(".reader-warning").inner_text(), "a warning is said")
    screen.picture("warning")
    page.keyboard.press("j")
    screen.expect(screen.title() == "Weather station: gaps", "J opens the next note")
    page.wait_for_selector(".reader-page .md p")
    page.wait_for_timeout(300)
    screen.expect(
        page.evaluate("() => !window.broken && !document.querySelector('.md img, .md script')"),
        "HTML and a picture in the text do nothing",
    )
    page.keyboard.press("k")
    screen.expect(screen.title() == "Compost: what does not belong", "K opens the one before")
    page.goto(f"{screen.base}#/desk/review/gone")
    page.reload()
    page.wait_for_selector(".reader-page .muted:has-text('no longer')")
    screen.expect(True, "an item that is gone is said in words")
    screen.picture("gone")


def finding(screen: Screen) -> None:
    page = screen.page
    page.goto(f"{screen.base}#/desk/review/n5")
    page.reload()
    page.wait_for_selector(".reader-page .md")
    screen.expect(screen.title() == "Fuse of the pump", "a link opens its note")
    bar = page.locator(".reader-bar").bounding_box()
    height = page.viewport_size["height"]
    screen.expect(bar and bar["y"] + bar["height"] <= height, "the bar stays in sight")
    screen.shape("long")
    if screen.phone:
        page.click(".reader-back")
    page.fill(".reader-find input", "SKLENIK")
    screen.expect(screen.rows() == ["Skleník: polievanie"], f"the filter {screen.rows()}")
    page.wait_for_timeout(1500)  # the list is read again every second
    kept = page.evaluate("() => document.activeElement.value")
    screen.expect(kept == "SKLENIK", f"a refresh keeps the filter and the cursor in it ({kept})")
    page.fill(".reader-find input", "nothing like it")
    screen.expect(
        "Nothing in the list matches" in page.locator(".reader-empty").inner_text(), "no match"
    )
    page.fill(".reader-find input", "")
    page.goto(f"{screen.base}#/desk/answered")
    page.wait_for_selector(".reader-empty")
    said = page.locator(".reader-side .reader-empty").inner_text()
    screen.expect(said == "Nothing is answered yet", f"an empty list is a sentence ({said})")
    screen.shape("empty")


def answering(screen: Screen) -> None:
    page = screen.page
    page.goto(f"{screen.base}#/desk/review/n4")
    page.reload()
    page.wait_for_selector(".reader-page .md")
    page.click(".reader-answers >> text=Later")
    screen.expect(screen.said("changed by oto"), "a refusal is said in the command's words")
    screen.expect(screen.title() == "Someone else answered", "the note stays open")
    screen.shape("refused")
    page.goto(f"{screen.base}#/desk/review/n1")
    page.wait_for_function(
        "() => document.querySelector('.reader-page h2')?.textContent.startsWith('Sklen')"
    )
    page.click(".reader-answers >> text=Refuse")
    screen.expect(screen.said("Refuse this note?"), "a dangerous answer asks")
    page.click(".reader-answers >> text=Not now")
    screen.expect(page.locator(".rd-go").inner_text() == "Approve", "Not now changes nothing")
    page.click(".reader-answers >> text=Approve")
    screen.expect(screen.said("Write it to the wiki?"), "an answer asks in the bar")
    screen.shape("asks")
    page.wait_for_timeout(2500)  # the list is read again every second
    screen.expect(screen.said("Write it to the wiki?"), "a refresh keeps the question")
    page.locator(".rd-go", has_text="Approve").click()
    screen.expect(screen.said("The note is in the wiki."), "it says what happened")
    page.locator(".rd-go", has_text="Next").wait_for()
    screen.expect("Skleník: polievanie" not in screen.rows(), "the note has left the list")
    screen.shape("answered")
    page.click(".rd-go")
    page.wait_for_function(
        "() => document.querySelector('.reader-page h2')?.textContent.startsWith('Compost')"
    )
    screen.expect(True, "Next opens the note that follows")


def plain_page(report: Report, page: Any, url: str) -> None:
    """A page without a build uses client.js: who I am, a route, a command, Markdown."""
    page.goto(url.replace("/ui/", "/plain/"))
    page.wait_for_function("() => window.found", timeout=20000)
    found = page.evaluate("window.found")
    report.expect(bool(found["me"]) and found["items"] > 4, f"client.js reads {found}")
    report.expect(found["said"]["ok"] and "n8: yes" in found["said"]["output"], "it runs a command")
    refused = not found["refused"]["ok"] and "changed by oto" in found["refused"]["output"]
    report.expect(refused, "it returns a refusal in words")
    report.expect(found["wrong"] == 404, f"it throws the status ({found['wrong']})")
    report.expect(page.locator("main strong").inner_text() == "drawn", "it draws Markdown")


def _is_outside(address: str) -> bool:
    """Return True for the foreign host the test texts link to."""
    return urlsplit(address).hostname == "example.org"


def look(report: Report, browser: Any, url: str, base: str, home: Path, out: Path) -> None:
    for scheme in ("dark", "light"):
        for mode, (width, height) in SIZES.items():
            kdx(home, "module-reload", "desk")
            context = browser.new_context(
                viewport={"width": width, "height": height}, color_scheme=scheme
            )
            page = context.new_page()
            errors: list[str] = []
            outside: list[str] = []
            page.on("pageerror", lambda error, found=errors: found.append(str(error)))
            page.on(
                "request",
                lambda sent, found=outside: _is_outside(sent.url) and found.append(sent.url),
            )
            page.goto(f"{url}#login={link_code(home)}")
            page.wait_for_function("() => document.getElementById('token-gate').hidden")
            name = "app" if base != url else "console"
            screen = Screen(report, page, base, f"{name} {mode} {scheme}", out)
            for part in (reading, finding, answering):
                part(screen)
            if mode == "desk" and scheme == "dark":
                plain_page(report, page, url)
            report.expect(not errors, f"{screen.where}: no error in the page {errors[:2]}")
            report.expect(not outside, f"{screen.where}: nothing is asked for outside {outside}")
            context.close()


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("--out", type=Path, default=Path("reader-check-out"))
    parser.add_argument("--app", type=Path, help="a built page (its dist folder) to check as well")
    parser.add_argument("--chromium", default=os.environ.get("KDX_CHROMIUM", "/usr/bin/chromium"))
    args = parser.parse_args(argv)
    from playwright.sync_api import sync_playwright

    args.out.mkdir(parents=True, exist_ok=True)
    report = Report()
    home = Path(tempfile.mkdtemp(prefix="kdx-reader-check-"))
    folder = home / "extra/desk"
    folder.mkdir(parents=True)
    if args.app:
        shutil.copytree(args.app, folder / "dist")
    (folder / "plain").mkdir()
    (folder / "plain/index.html").write_text(PLAIN, encoding="utf-8")
    (folder / "plain/page.js").write_text(PLAIN_JS, encoding="utf-8")
    (folder / "__init__.py").write_text("")
    (folder / "module.py").write_text(MODULE, encoding="utf-8")
    (folder / "kdx_module.toml").write_text(TOML, encoding="utf-8")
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
            look(report, browser, url, base, home, args.out)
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
