#!/usr/bin/env python3
"""Look at the shell's bubbles in a headless browser: phone, tablet and desktop, light and dark.

    uv run --no-project --with playwright python scripts/ui_check.py [URL] [--home DIR]
        [--out DIR] [--modes phone,tablet,desktop] [--only tour] [--chromium PATH]

Without URL the script makes a temporary project with the invented "tickets" area from
tests/fixtures (counts: waiting 3, error 1, done 9 on the area; its panels add a running and a
warning count of 120), starts its daemon on a free port and stops it at the end. With URL it
drives that daemon (which must have the same area) and --home names its project so
'kdx ui link' can sign the browser in.

It checks: the area has one ribbon bubble in the colour of the most severe state and an
accessible label that names the counts; the side list shows at most three bubbles in severity
order, "99+" for a large number, a title on each, an icon in each, and none for "ok" or "done";
panels without counts and a count route that fails show nothing; a failing route is asked
less and less often (the page clock is moved forward, no waiting); the page logs no error.
Rows: the "Queue" table of the tickets area is drawn untouched by default (no tint, original
order, no row mark); its View menu works from the keyboard; colouring tints the rows and marks
each with an icon and a word without changing the text colour; "what waits first" and "longest
waiting" give the exact order (ties keep their place, an unreadable time sorts last); the choice
survives a reload and the default leaves nothing stored. The "Intake" table shows a word mapped
only by the panel's status.map ("new", "New") as the waiting chip and a row of the same colour,
and a word nothing names without colour.
Technical fields: a detail (and the inspector) folds id, etag, revision and a hash-looking value
under a closed "Technical details" that opens from the keyboard and keeps every value copyable; an
admin's "Show to everyone" keeps a field in view for all (and is removed again); the personal
"Always show technical details" switch keeps all in view. A form opened from a row ("Reply") is
titled with the row's first column, asks only for what the row cannot fill (a secret is never
filled), keeps the filled fields in a fold, and remembers nothing from one row to the next. A form
for people ("Reject"): only the textarea "Why" in view, the row's ticket, the required --actor
(hidden) and --json in the fold, "Same in a terminal" with every flag; Run with --actor empty
names it, opens the fold and runs nothing.
Status colours: Settings, Look, Status colours refuses a pale colour live (naming the ratio) and keeps
the old one, saves a good one, switches bubbles to dots, drops one state's bubble, keeps every bubble's
text readable (4.5:1) on its colour, keeps the icons, survives a reload, and "Reset to defaults" leaves
nothing stored.
After a person acts (the "Cases" table): a row button that resolves a case drops the area bubble count
and shows the new state in the inspector within 2 s; a button that removes the row clears the inspector;
a table drawn again by a live event leaves another panel's inspected row alone; a live event of a
panel in an area with counts asks the counts at once.
Tables for people (the "Reviews" table): the inspector names a field by its column label ("Opened", not
opened_at) and still folds technical fields by the raw key; a prose cell wraps, keeps its paragraphs, is
clipped at six lines with a "more" button that opens and closes from the keyboard, and has no button when the
text is short; an open cell jumps to the panel it names (also from the keyboard) and draws plain text when
the target is not there.
Cards: below 900 CSS px a table row is a card (phone 390, tablet 820): no element past the viewport, no header
row, every row button in view, a click or Enter on a card opens the inspector, `when` still filters; at 1440 the
table is unchanged.
Other scenarios (each in every mode and scheme): after_action (the "Cases" table above), when_actions (a row
button shown only when its `when` holds), reject_form (the form for people above), thresholds (cards coloured by
range keys; the Problems tile names what is wrong; Diagnostics leads to the area; a value that is no number has
no colour), people (the "Reviews" table above: the inspector shows a date and wrapped prose with "more"), inspector_keeps
(a button on row B leaves row A in the inspector) and slovak (the page and its help in Slovak, formal "vy").
The tour: the first-run bubble leaves the "Your modules" heading free, and on a phone sits below it.
Screenshots (every mode, light and dark) go to --out [ui-check-out]; look at them.

Playwright is not a dependency of the package: run this with uv as above. The browser is
--chromium, else KDX_CHROMIUM, else /usr/bin/chromium, launched with --no-sandbox.
Exit codes: 0 clean, 1 problems found, 2 usage or setup error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
FIXTURES = REPO / "tests" / "fixtures"
MODES: dict[str, dict[str, Any]] = {
    "phone": {
        "viewport": {"width": 390, "height": 844},
        "is_mobile": True,
        "has_touch": True,
    },
    "tablet": {"viewport": {"width": 820, "height": 1180}, "has_touch": True},
    "desktop": {"viewport": {"width": 1440, "height": 900}},
}
OPEN_COUNTS = "**/api/v1/tickets/open/counts"


class Report:
    def __init__(self) -> None:
        self.problems: list[str] = []

    def expect(self, ok: bool, what: str) -> bool:
        print(f"[{'✓' if ok else '✗'}] {what}", flush=True)
        if not ok:
            self.problems.append(what)
        return ok


def kdx(home: Path, *args: str) -> subprocess.CompletedProcess[str]:
    command = ["uv", "run", "--project", str(REPO), "kdx", "--home", str(home)]
    return subprocess.run(
        [*command, "--no-log-file", "-y", *args], capture_output=True, text=True, timeout=180
    )


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def start_daemon(
    home: Path, locale: str = "en", *options: str
) -> tuple[subprocess.Popen[bytes], str]:
    (home / "kdx.yml").write_text(
        f"core:\n  locale: {locale}\n  log:\n    file_enabled: false\n  modules:\n    extra_paths: ['{FIXTURES}']\n",
        encoding="utf-8",
    )
    port = free_port()
    log = (home / "daemon.log").open("wb")
    command = ["uv", "run", "--project", str(REPO), "kdx", "--home", str(home), "--no-log-file"]
    command += options
    daemon = subprocess.Popen(
        [*command, "-y", "run", "--ipc-port", str(port)],
        stdout=log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    return daemon, f"http://127.0.0.1:{port}/ui/"


# v0.13.1: layout probes. Both walk the text nodes of an element and read the line boxes the browser drew.
_TEXT_RECTS = (
    "const rects = [];"
    "const walk = document.createTreeWalker(e, NodeFilter.SHOW_TEXT);"
    "for (let n = walk.nextNode(); n; n = walk.nextNode()) {"
    "  if (!n.textContent.trim()) continue;"
    "  const r = document.createRange(); r.selectNodeContents(n);"
    "  for (const q of r.getClientRects()) if (q.width > 0 && q.height > 0) rects.push(q);"
    "}"
)
# how many lines a cell's text takes (a size, a length, a date must take one)
LINES_JS = "e => {" + _TEXT_RECTS + "return new Set(rects.map((q) => Math.round(q.top))).size; }"
# lines the clip of a box cuts through: none when it clips on whole lines
CUT_LINES_JS = (
    "e => {" + _TEXT_RECTS + "const edge = e.getBoundingClientRect().bottom;"
    "return rects.filter((q) => q.top < edge - 1 && q.bottom > edge + 1).length; }"
)
# the row's buttons that a scrolling or clipping ancestor cuts off, even in part
CLIPPED_BUTTONS_JS = (
    "e => [...e.querySelectorAll('button')].filter((b) => {"
    "  const r = b.getBoundingClientRect(); if (!r.width) return false;"
    "  for (let p = b.parentElement; p; p = p.parentElement) {"
    "    const o = getComputedStyle(p).overflowX;"
    "    if (o === 'visible') continue;"
    "    const q = p.getBoundingClientRect();"
    "    if (r.left < q.left - 1 || r.right > q.right + 1) return true;"
    "  }"
    "  return false; }).map((b) => b.textContent.trim())"
)
SK_DATE = re.compile(r"^\d{1,2}\.\s\d{1,2}\.\s\d{4}")  # 6. 12. 2025, 1:00:00


def no_language_gets_core_locale(report: Report) -> None:
    """A request without any Accept-Language gets core.locale, not the source text.

    core.locale en is the source language and Chromium always sends en-US, so the browser cannot
    tell. A second daemon runs with core.locale sk; a plain urllib call sends no language at all.
    """
    token = "ui-check-token-0123456789"
    home = Path(tempfile.mkdtemp(prefix="kdx-ui-check-"))
    daemon, url = start_daemon(home, "sk", "--ipc-token", token)
    try:
        if not wait_for(url, 90):
            report.expect(
                False, f"no language: the second daemon did not start ({home / 'daemon.log'})"
            )
            return
        base = "/".join(url.split("/")[:3]) + "/api/v1/tickets/greeting"
        asked = urllib.request.Request(base, headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(asked, timeout=10) as answer:
            said = json.loads(answer.read()).get("greeting")
        report.expect(
            said == "Dobrý deň", f"no language: a request with none gets core.locale (sk) {said!r}"
        )
    finally:
        os.killpg(daemon.pid, signal.SIGTERM)
        try:
            daemon.wait(timeout=30)
        except subprocess.TimeoutExpired:
            os.killpg(daemon.pid, signal.SIGKILL)
            daemon.wait(timeout=10)
        shutil.rmtree(home, ignore_errors=True)


def wait_for(url: str, seconds: float) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            with urllib.request.urlopen("/".join(url.split("/")[:3]) + "/health", timeout=2):
                return True
        except OSError:
            time.sleep(0.5)
    return False


def link_code(home: Path | None) -> str:
    if home is None:
        return ""
    found = re.search(r"#login=([\w-]+)", kdx(home, "ui", "link").stdout)
    return found.group(1) if found else ""


def run(
    url: str, home: Path | None, out: Path, chromium: str, modes: list[str], only: str = ""
) -> list[str]:
    from playwright.sync_api import sync_playwright

    report = Report()
    out.mkdir(parents=True, exist_ok=True)
    if not only:
        no_language_gets_core_locale(report)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chromium, args=["--no-sandbox"])
        saved: dict[str, Any] = {}

        def open_page(mode: str, scheme: str, clock: bool = False, locale: str = "") -> Any:
            wanted = {"locale": locale} if locale else {}
            context = browser.new_context(**MODES[mode], color_scheme=scheme, **saved, **wanted)
            page = context.new_page()
            page.set_default_timeout(8000)
            page.problems = []  # type: ignore[attr-defined]
            page.on("pageerror", lambda error: page.problems.append(f"script error: {error}"))
            page.on(
                "console",
                lambda m: page.problems.append(f"console: {m.text}") if m.type == "error" else None,
            )
            page.on(
                "response",
                lambda r: (
                    print(f"[i] 400: {r.request.method} {r.url} {r.request.post_data}")
                    if r.status == 400
                    else None
                ),
            )
            if clock:
                page.clock.install()
            return page

        def sign_in() -> None:
            page = open_page("desktop", "light")
            code = link_code(home)
            page.goto(url + (f"#login={code}" if code else ""))
            page.wait_for_selector("#ribbon .ribbon-item", state="visible", timeout=30000)
            saved["storage_state"] = page.context.storage_state()
            page.context.close()

        def goto_tickets(page: Any) -> None:
            page.goto(url)
            page.wait_for_selector("#ribbon .ribbon-item[data-area=tickets]", timeout=30000)
            page.wait_for_selector("#ribbon [data-area=tickets] .bubble", timeout=10000)
            page.wait_for_timeout(700)  # the first-run tour opens after a moment; close it
            if page.locator(".tour").count():
                page.keyboard.press("Escape")

        def look(mode: str, scheme: str) -> None:
            where = f"{mode} {scheme}"
            page = open_page(mode, scheme)
            goto_tickets(page)
            item = page.locator("#ribbon [data-area=tickets]")
            bubbles = item.locator(".bubble")
            report.expect(bubbles.count() == 1, f"{where}: one ribbon bubble on the area")
            klass = bubbles.first.get_attribute("class") or ""
            report.expect("state-error" in klass, f"{where}: the ribbon bubble is the error colour")
            report.expect(
                bubbles.first.inner_text().strip() == "4",
                f"{where}: the ribbon bubble sums the shown states (4)",
            )
            label = item.get_attribute("aria-label") or ""
            report.expect(
                "Waiting for you: 3" in label
                and "Errors: 1" in label
                and "done" not in label.lower(),
                f"{where}: the menu item says it in words ({label!r})",
            )
            report.expect(
                page.locator("#ribbon .bubble").count() == 1,
                f"{where}: no bubble on areas without counts",
            )
            page.screenshot(path=str(out / f"{mode}-{scheme}-1-ribbon.png"))
            item.click()
            if page.locator("#btn-list").is_visible():  # a phone opens the list on a tap
                page.click("#btn-list")
            page.wait_for_selector("#side-body .tree-node .bubble", timeout=10000)
            row = page.locator("#side-body .tree-node[data-panel=open]")
            kinds = [
                (b.get_attribute("class") or "").split("state-")[-1]
                for b in row.locator(".bubble").all()
            ]
            report.expect(
                kinds == ["error", "waiting", "warning"],
                f"{where}: up to three bubbles, most severe first {kinds}",
            )
            report.expect(
                row.locator(".bubble.state-warning .n").inner_text() == "99+",
                f"{where}: 120 is shown as 99+",
            )
            titles = [b.get_attribute("title") or "" for b in row.locator(".bubble").all()]
            report.expect(
                titles[1] == "Waiting for you: 3" and titles[2] == "Warnings: 120",
                f"{where}: each bubble has a title {titles}",
            )
            report.expect(
                row.locator(".bubble svg").count() == 3,
                f"{where}: each bubble has an icon, not colour alone",
            )
            report.expect(
                page.locator("#side-body .tree-node[data-panel=archive] .bubble").count() == 0
                and page.locator("#side-body .tree-node[data-panel=notes] .bubble").count() == 0
                and page.locator(".bubble.state-done, .bubble.state-ok").count() == 0,
                f"{where}: done, ok and panels without counts have no bubble",
            )
            page.screenshot(path=str(out / f"{mode}-{scheme}-2-side.png"))
            report.expect(not page.problems, f"{where}: no console or script error {page.problems}")  # type: ignore[attr-defined]
            page.context.close()

        QUEUE = [
            "Printer jams",
            "Login loop",
            "Refund asked",
            "New desk",
            "Backup slow",
            "Report build",
            "Lost badge",
            "Odd one",
            "Digits only",
        ]
        WAITING_FIRST = [
            "Login loop",
            "Refund asked",
            "New desk",
            "Odd one",
            "Digits only",
            "Backup slow",
            "Report build",
            "Lost badge",
            "Printer jams",
        ]
        OLDEST_FIRST = [
            "New desk",
            "Refund asked",
            "Backup slow",
            "Login loop",
            "Report build",
            "Printer jams",
            "Lost badge",
            "Odd one",
            "Digits only",
        ]

        def titles(page: Any) -> list[str]:
            return [
                c.inner_text().strip()
                for c in page.locator("#surface tbody tr td:nth-child(1)").all()
            ]

        def pick_queue(page: Any) -> None:
            goto_tickets(page)
            page.locator("#ribbon [data-area=tickets]").click()
            if page.locator("#btn-list").is_visible():
                page.click("#btn-list")
            page.locator("#side-body .tree-node[data-panel=queue]").click()
            page.wait_for_selector("#surface tbody tr", timeout=10000)

        def until(page: Any, js: str) -> None:
            # page.wait_for_function evaluates a string, which the shell's CSP forbids
            for _ in range(50):
                if page.evaluate(js):
                    return
                page.wait_for_timeout(100)
            raise TimeoutError(
                f"never true: {js}; focus is on {page.evaluate('() => document.activeElement.outerHTML.slice(0, 120)')}"
            )

        def rows(mode: str, scheme: str) -> None:
            where = f"rows {mode} {scheme}"
            page = open_page(mode, scheme)
            pick_queue(page)
            names = lambda: [t.splitlines()[-1] for t in titles(page)]  # noqa: E731 - a row mark adds a line first
            plain_colour = page.evaluate(
                "getComputedStyle(document.querySelector('#surface tbody td')).color"
            )
            report.expect(
                page.locator("#surface tbody.tinted").count() == 0
                and page.locator("#surface tbody tr[class*=state-]").count() == 0
                and page.locator("#surface .row-state").count() == 0
                and names() == QUEUE,
                f"{where}: by default the table is untouched (no tint, no mark, original order)",
            )
            page.screenshot(path=str(out / f"{mode}-{scheme}-3-rows-plain.png"))
            summary = page.locator("#surface .view-menu > summary")
            summary.focus()
            page.keyboard.press("Enter")
            report.expect(
                page.locator("#surface .view-menu").get_attribute("open") is not None
                and (summary.get_attribute("aria-label") or "").startswith("View"),
                f"{where}: the View menu opens from the keyboard and is labelled",
            )
            page.keyboard.press("Tab")
            page.keyboard.press("Space")
            page.wait_for_selector("#surface tbody.tinted")
            until(
                page, "() => !!document.activeElement && document.activeElement.type === 'checkbox'"
            )
            report.expect(
                page.locator("#surface .view-menu").get_attribute("open") is not None
                and page.evaluate("document.activeElement.type") == "checkbox",
                f"{where}: the menu stays open and the keyboard stays on the control",
            )
            report.expect(
                page.locator("#surface tbody tr[class*=state-]").count() == 9
                and page.locator("#surface tbody .row-state svg").count() == 9
                and "State: Waiting"
                in page.locator("#surface tbody tr", has_text="Refund asked").inner_text(),
                f"{where}: colouring marks every row with an icon and a word",
            )
            report.expect(
                page.evaluate("getComputedStyle(document.querySelector('#surface tbody td')).color")
                == plain_colour
                and names() == QUEUE,
                f"{where}: colouring leaves the text colour and the order alone",
            )
            page.screenshot(path=str(out / f"{mode}-{scheme}-4-rows-colour.png"))
            page.locator("#surface .view-menu input[value=waiting_first]").check()
            until(
                page,
                "() => document.querySelector('#surface tbody tr td').innerText.includes('Login loop')",
            )
            report.expect(names() == WAITING_FIRST, f"{where}: what waits first {names()}")
            page.screenshot(path=str(out / f"{mode}-{scheme}-5-rows-sorted.png"))
            page.locator("#surface .view-menu input[value=oldest_first]").check()
            until(
                page,
                "() => document.querySelector('#surface tbody tr td').innerText.includes('New desk')",
            )
            report.expect(names() == OLDEST_FIRST, f"{where}: longest waiting {names()}")
            page.wait_for_timeout(1200)  # the choice is saved a moment after it is made
            page.reload()
            page.wait_for_selector("#surface tbody tr", timeout=15000)
            report.expect(
                page.locator("#surface tbody.tinted").count() == 1 and names() == OLDEST_FIRST,
                f"{where}: the choice survives a reload",
            )
            page.locator("#surface .view-menu > summary").click()
            page.locator("#surface .view-menu input[type=checkbox]").uncheck()
            page.locator("#surface .view-menu input[value=original]").check()
            page.wait_for_timeout(1200)
            page.reload()
            page.wait_for_selector("#surface tbody tr", timeout=15000)
            report.expect(
                page.locator("#surface tbody.tinted").count() == 0 and names() == QUEUE,
                f"{where}: back to the default restores the table exactly",
            )
            report.expect(not page.problems, f"{where}: no console or script error {page.problems}")  # type: ignore[attr-defined]
            page.context.close()

        DIGEST = "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"
        DETAIL_KEYS = [
            "title",
            "state",
            "opened",
            "owner",
            "token",
            "size",
            "waited",
        ]  # what stays in view; the rest folds
        EDIT = "/api/v1/ui/config/edit"

        def post(page: Any, path: str, body: str, method: str = "POST") -> int:
            return int(
                page.evaluate(
                    "([path, body, method]) => fetch(path, { method, headers: { 'Content-Type': 'application/json' }, body }).then((r) => r.status)",
                    [path, body, method],
                )
            )

        def details_of(page: Any, title: str) -> None:
            # a button no longer picks its row: pick it, then open its details
            page.locator("#surface tbody tr", has_text=title).locator("td").first.click()
            page.locator("#surface tbody tr", has_text=title).get_by_role(
                "button", name="Details"
            ).click()
            page.wait_for_selector("#surface .detail .kv-wrap")

        def keys(page: Any) -> list[str]:
            return [d.inner_text() for d in page.locator("#surface .detail .kv-wrap > dl dt").all()]

        def technical(mode: str, scheme: str) -> None:
            where = f"technical {mode} {scheme}"
            page = open_page(mode, scheme)
            pick_queue(page)
            details_of(page, "Login loop")
            fold = page.locator("#surface .detail details.technical")
            summary = fold.locator("summary")
            report.expect(
                fold.count() == 1
                and fold.get_attribute("open") is None
                and summary.inner_text().strip() == "Technical details (4)",
                f"{where}: one closed fold, labelled with its count",
            )
            report.expect(
                keys(page) == DETAIL_KEYS
                and DIGEST not in page.locator("#surface .detail").inner_text(),
                f"{where}: id, etag, revision and a hash-looking value are out of view {keys(page)}",
            )
            report.expect(
                page.locator("#inspector-body details.technical").count() == 1,
                f"{where}: the inspector folds the same fields",
            )
            page.screenshot(path=str(out / f"{mode}-{scheme}-6-detail-closed.png"))
            summary.focus()
            page.keyboard.press("Enter")
            report.expect(
                fold.get_attribute("open") is not None
                and DIGEST in fold.inner_text()
                and "W/" in fold.inner_text(),
                f"{where}: the fold opens from the keyboard and keeps every value",
            )
            report.expect(
                fold.locator("button[aria-label='Copy checksum']").count() == 1
                and fold.locator(".tech-value").first.evaluate(
                    "(n) => getComputedStyle(n).userSelect"
                )
                == "all",
                f"{where}: each value can be copied or selected whole",
            )
            page.screenshot(path=str(out / f"{mode}-{scheme}-7-detail-open.png"))
            button = fold.locator("button[aria-label='Show id to everyone']")
            if report.expect(
                button.count() == 1, f"{where}: an admin sees Show to everyone beside a field"
            ):
                button.click()
                page.wait_for_selector("#surface .detail details.technical summary:has-text('(3)')")
                report.expect(
                    keys(page) == ["id", *DETAIL_KEYS] and fold.get_attribute("open") is not None,
                    f"{where}: the chosen field is out of the fold, the fold stays open",
                )
                page.reload()
                pick_queue(page)
                details_of(page, "Login loop")
                report.expect(
                    keys(page)[0] == "id",
                    f"{where}: the choice is kept for everyone (after a reload)",
                )
                report.expect(
                    post(page, EDIT, '{"unset": ["core.ui.show_fields"]}') == 200,
                    f"{where}: the choice is removed again",
                )
            report.expect(not page.problems, f"{where}: no console or script error {page.problems}")  # type: ignore[attr-defined]
            page.context.close()

        def personal() -> None:
            page = open_page("desktop", "light")
            goto_tickets(page)
            report.expect(
                post(page, "/api/v1/ui/prefs", '{"settings": {"technical": "maybe"}}', "PATCH")
                == 400,
                "personal switch: a bad value is refused by the daemon",
            )
            page.locator("#ribbon [data-area=settings]").click()
            page.locator("#side-body .tree-node[data-panel=appearance]").click()
            box = page.locator("#look-technical")
            box.check()
            page.wait_for_timeout(800)
            page.locator("#ribbon [data-area=tickets]").click()
            page.locator("#side-body .tree-node[data-panel=queue]").click()
            page.wait_for_selector("#surface tbody tr")
            details_of(page, "Login loop")
            report.expect(
                page.locator("#surface .detail details.technical").count() == 0
                and len(keys(page)) == 11,
                "personal switch: 'Always show technical details' keeps every field in view",
            )
            page.locator("#ribbon [data-area=settings]").click()
            page.locator("#side-body .tree-node[data-panel=appearance]").click()
            page.locator("#look-technical").uncheck()
            page.wait_for_timeout(800)
            page.locator("#ribbon [data-area=tickets]").click()
            page.locator("#side-body .tree-node[data-panel=queue]").click()
            page.wait_for_selector("#surface tbody tr")
            details_of(page, "Login loop")
            report.expect(
                page.locator("#surface .detail details.technical").count() == 1,
                "personal switch: off again folds again",
            )
            page.context.close()

        def reply(page: Any, title: str) -> Any:
            page.locator("#surface tbody tr", has_text=title).get_by_role(
                "button", name="Reply"
            ).click()
            form = page.locator("#surface form.row-form")
            form.wait_for()
            return form

        def row_form(mode: str, scheme: str) -> None:
            where = f"row form {mode} {scheme}"
            page = open_page(mode, scheme)
            pick_queue(page)
            form = reply(page, "Login loop")
            report.expect(
                form.locator("h3").inner_text() == "Reply: Login loop",
                f"{where}: the form is titled with the row's first column",
            )
            asked = [n.inner_text() for n in form.locator(":scope > .field label").all()]
            report.expect(
                asked == ["Token", "Note"],
                f"{where}: only what a person must fill is in view {asked}",
            )
            report.expect(
                page.evaluate("document.activeElement.id") == "f-queue-reply-token",
                f"{where}: the keyboard starts on the first field to fill",
            )
            token = form.locator("#f-queue-reply-token")
            report.expect(
                token.get_attribute("type") == "password"
                and token.input_value() == ""
                and form.locator(":scope > .field #f-queue-reply-token").count() == 1,
                f"{where}: a secret is never filled from the row and stays in view",
            )
            fold = form.locator("details.technical")
            report.expect(
                fold.get_attribute("open") is None
                and fold.locator("summary").inner_text().strip() == "Technical details (2)",
                f"{where}: the filled fields sit in a closed fold of their own",
            )
            page.screenshot(path=str(out / f"{mode}-{scheme}-8-row-form.png"))
            fold.locator("summary").focus()
            page.keyboard.press("Enter")
            report.expect(
                form.locator("#f-queue-reply-ticket").input_value() == "t-2"
                and form.locator("#f-queue-reply-etag").input_value() == 'W/"07a2"'
                and "--ticket t-2" in form.locator(".preview").inner_text(),
                f"{where}: ticket and etag come from the row (and the command line shows them)",
            )
            page.screenshot(path=str(out / f"{mode}-{scheme}-9-row-form-open.png"))
            form.get_by_role("button", name="Close").click()
            report.expect(
                page.locator("#surface form.row-form").count() == 0,
                f"{where}: Close removes the form",
            )
            form = reply(page, "Refund asked")
            report.expect(
                form.locator("#f-queue-reply-ticket").input_value() == "t-3",
                f"{where}: the next row fills its own values, nothing is remembered",
            )
            report.expect(not page.problems, f"{where}: no console or script error {page.problems}")  # type: ignore[attr-defined]
            page.context.close()

        def reject_form(mode: str, scheme: str) -> None:
            # proposal 013: a form for people shows "Why" only; the required --actor and --json are folded
            where = f"reject form {mode} {scheme}"
            page = open_page(mode, scheme)
            pick_queue(page)
            page.locator("#surface tbody tr", has_text="Login loop").get_by_role(
                "button", name="Reject"
            ).click()
            form = page.locator("#surface form.row-form")
            form.wait_for()
            report.expect(
                [n.inner_text() for n in form.locator(":scope > .field label").all()] == ["Why"]
                and form.locator("#f-queue-reject-note").evaluate("e => e.tagName") == "TEXTAREA",
                f"{where}: only the labelled textarea 'Why' is in view",
            )
            fold = form.locator("details.technical")
            inside = [(n.text_content() or "") for n in fold.locator(".field label").all()]
            report.expect(
                fold.get_attribute("open") is None
                and fold.locator("summary").inner_text().strip() == "Technical details (3)"
                and inside == ["Ticket", "Actor", "JSON output"],
                f"{where}: row-filled, hidden and --json arguments are in the closed fold, in words {inside}",
            )
            page.screenshot(path=str(out / f"{mode}-{scheme}-10-reject-form.png"))
            sent: list[Any] = []
            page.on("request", lambda r: sent.append(r))
            form.get_by_role("button", name="Run").click()
            report.expect(
                form.locator("p.error").inner_text() == "Actor is required."
                and fold.get_attribute("open") is not None
                and page.evaluate("document.activeElement.id") == "f-queue-reject-actor",
                f"{where}: the required hidden Actor is named, its fold opens and it has focus",
            )
            report.expect(
                not [r for r in sent if "tickets reject" in (r.post_data or "")],
                f"{where}: nothing ran while a required argument was empty",
            )
            page.screenshot(path=str(out / f"{mode}-{scheme}-11-reject-required.png"))
            form.locator("#f-queue-reject-actor").fill("ann")
            form.locator("#f-queue-reject-note").fill("Duplicate of t-1")
            form.locator("#f-queue-reject-as_json").check()
            report.expect(
                "--json" in form.locator(".preview").inner_text(),
                f"{where}: 'Same in a terminal' shows every flag, --json too",
            )
            form.locator("#f-queue-reject-as_json").uncheck()
            with page.expect_request(
                lambda r: r.url.endswith("/api/v1/rpc") and "tickets reject" in (r.post_data or "")
            ) as sent_request:
                form.get_by_role("button", name="Run").click()
            argv = json.loads(sent_request.value.post_data or "{}")["args"]["argv"]
            report.expect(
                argv == ["--ticket", "t-2", "--note", "Duplicate of t-1", "--actor", "ann"],
                f"{where}: the command gets the row, the reason and the actor {argv}",
            )
            report.expect(not page.problems, f"{where}: no console or script error {page.problems}")  # type: ignore[attr-defined]
            page.context.close()

        def slovak(mode: str, scheme: str) -> None:
            # proposal 012: a module's own words (chip values, keys, argument help, routes) in the page language
            where = f"slovak {mode} {scheme}"
            # core.locale is en for the whole run: the person's own choice (prefs) must still win
            page = open_page(mode, scheme)
            page.goto(url)
            page.wait_for_selector("#ribbon .ribbon-item", timeout=30000)
            saved_lang = post(page, "/api/v1/ui/prefs", '{"settings": {"locale": "sk"}}', "PATCH")
            report.expect(
                saved_lang == 200, f"{where}: the person chooses Slovak while core.locale is en"
            )
            page.context.close()
            page = open_page(mode, scheme)
            asked: list[str] = []
            page.on(
                "request",
                lambda r: (
                    asked.append(r.headers.get("accept-language", ""))
                    if r.url.endswith("/api/v1/tickets/cases")
                    else None
                ),
            )
            goto_tickets(page)
            desk_reset(page)
            page.locator("#ribbon [data-area=tickets]").click()
            if page.locator("#btn-list").is_visible():
                page.click("#btn-list")
            page.locator("#side-body .tree-node[data-panel=cases]").click()
            page.wait_for_selector("#surface tbody tr", timeout=10000)
            chips = [c.inner_text().strip() for c in page.locator("#surface tbody .chip").all()]
            report.expect(
                chips and set(chips) == {"čaká na vás"},
                f"{where}: the chip value reads in Slovak from the module's catalogue {chips}",
            )
            page.screenshot(path=str(out / f"{mode}-{scheme}-20-slovak-chip.png"))
            report.expect(
                asked and set(asked) == {"sk"},
                f"{where}: api() sends the page language as Accept-Language {asked}",
            )
            if page.locator("#btn-list").is_visible():
                page.click("#btn-list")
            page.locator("#side-body .tree-node[data-panel=queue]").click()
            page.wait_for_selector("#surface tbody tr:has-text('Login loop')", timeout=10000)
            cells = (
                page.locator("#surface tbody tr", has_text="Login loop")
                .locator("td")
                .all_inner_texts()
            )
            report.expect(
                any(SK_DATE.match(cell.strip()) for cell in cells),
                f"{where}: a time cell of the table is a Slovak date {cells}",
            )
            page.locator("#surface tbody tr", has_text="Login loop").get_by_role(
                "button", name=re.compile("Details|Podrobnosti")
            ).click()
            page.wait_for_selector("#surface .detail .kv-wrap")
            names = keys(page)
            report.expect(
                "vlastník" in names and "owner" not in names,
                f"{where}: a key of the details reads in Slovak {names}",
            )
            opened_sk = (
                page.locator("#surface .detail dt", has_text="opened")
                .locator("xpath=following-sibling::dd[1]")
                .text_content()
                or ""
            ).strip()
            report.expect(
                bool(SK_DATE.match(opened_sk)),
                f"{where}: Details shows a date in the Slovak format, not the browser's {opened_sk!r}",
            )
            page.locator("#surface tbody tr", has_text="Login loop").get_by_role(
                "button", name=re.compile("Reject|Zamietnuť")
            ).click()
            form = page.locator("#surface form.row-form")
            form.wait_for()
            helps = form.locator(":scope > .field small").all_inner_texts()
            report.expect(
                helps == ["Prečo ho zamietate (zamietnutie to vyžaduje)."],
                f"{where}: the help of a module argument reads in Slovak {helps}",
            )
            labels = [n.inner_text() for n in form.locator(":scope > .field label").all()]
            report.expect(
                labels == ["Prečo"], f"{where}: the field label still reads in Slovak {labels}"
            )
            page.screenshot(path=str(out / f"{mode}-{scheme}-21-slovak-help.png"))
            fold = form.locator("details.technical")
            fold.locator("summary").click()
            inside = [(n.text_content() or "") for n in fold.locator(".field label").all()]
            report.expect(
                inside == ["Tiket", "Vykonávateľ", "Výstup JSON"],
                f"{where}: the fields in the fold are worded in Slovak, not flags {inside}",
            )
            page.screenshot(path=str(out / f"{mode}-{scheme}-22-slovak-fold.png"))

            def greeting(headers: str, query: str = "") -> str:
                return str(
                    page.evaluate(
                        "([h, q]) => fetch('/api/v1/tickets/greeting' + q, { headers: h })"
                        ".then((r) => r.json()).then((j) => j.greeting)",
                        [json.loads(headers), query],
                    )
                )

            report.expect(
                greeting('{"Accept-Language": "sk"}') == "Dobrý deň",
                f"{where}: a module route answers in the page language (Accept-Language)",
            )
            report.expect(
                greeting('{"Accept-Language": "de,en;q=0.5"}') == "Good day",
                f"{where}: a language the module has no words for gets the source text",
            )
            report.expect(
                greeting('{"Accept-Language": "de"}', "?locale=sk") == "Dobrý deň",
                f"{where}: ?locale= wins over the header",
            )
            post(page, "/api/v1/ui/prefs", '{"settings": {"locale": null}}', "PATCH")
            report.expect(not page.problems, f"{where}: no console or script error {page.problems}")  # type: ignore[attr-defined]
            page.context.close()

        def desk_reset(page: Any) -> None:
            body = '{"command": "tickets reset", "args": {"argv": []}, "background": false}'
            report.expect(
                post(page, "/api/v1/rpc", body) == 200, "cases: reset to the two pending cases"
            )

        def waiting_in_label(page: Any) -> int:
            label = page.locator("#ribbon [data-area=tickets]").get_attribute("aria-label") or ""
            found = re.search(r"Waiting for you: (\d+)", label)
            return int(found.group(1)) if found else -1

        def after_action(mode: str, scheme: str) -> None:
            # proposal 016: after a row button the bubbles and the inspector change at once (no 15 s wait)
            where = f"after an action {mode} {scheme}"
            page = open_page(mode, scheme)
            goto_tickets(page)
            desk_reset(page)
            page.reload()
            page.wait_for_selector("#ribbon [data-area=tickets] .bubble", timeout=10000)
            page.locator("#ribbon [data-area=tickets]").click()
            if page.locator("#btn-list").is_visible():
                page.click("#btn-list")
            page.locator("#side-body .tree-node[data-panel=cases]").click()
            page.wait_for_selector("#surface tbody tr", timeout=10000)
            report.expect(
                waiting_in_label(page) == 3,
                f"{where}: the area starts with 3 waiting ({waiting_in_label(page)})",
            )
            inspector = page.locator("#inspector-body")
            page.locator("#surface tbody tr", has_text="Cable request").locator("td").first.click()
            report.expect(
                "pending" in inspector.inner_text(),
                f"{where}: the inspector shows the row as it is",
            )
            page.locator("#surface tbody tr", has_text="Cable request").get_by_role(
                "button", name="Resolve"
            ).click()
            for _ in range(20):  # 2 s in all, the real clock: the 15 s round cannot be what did it
                if waiting_in_label(page) == 2 and "resolved" in inspector.inner_text():
                    break
                page.wait_for_timeout(100)
            report.expect(
                waiting_in_label(page) == 2,
                f"{where}: the waiting count dropped by one within 2 s ({waiting_in_label(page)})",
            )
            report.expect(
                "resolved" in inspector.inner_text() and "pending" not in inspector.inner_text(),
                f"{where}: the inspector follows the reloaded row (now resolved)",
            )
            page.screenshot(path=str(out / f"{mode}-{scheme}-15-after-resolve.png"))
            page.locator("#surface tbody tr", has_text="Monitor swap").locator("td").first.click()
            report.expect(
                "Monitor swap" in inspector.inner_text(), f"{where}: the second row is inspected"
            )
            page.locator("#surface tbody tr", has_text="Monitor swap").get_by_role(
                "button", name="Close case"
            ).click()
            for _ in range(20):
                if waiting_in_label(page) == 1 and page.locator("#app.no-inspect").count():
                    break
                page.wait_for_timeout(100)
            report.expect(
                waiting_in_label(page) == 1,
                f"{where}: the count dropped again after the row left ({waiting_in_label(page)})",
            )
            report.expect(
                page.locator("#surface tbody tr", has_text="Monitor swap").count() == 0
                and page.locator("#app.no-inspect").count() == 1
                and "Monitor swap" not in inspector.inner_text(),
                f"{where}: the row left the table, so the inspector is cleared (no stale row)",
            )
            page.screenshot(path=str(out / f"{mode}-{scheme}-16-after-close.png"))
            desk_reset(page)
            report.expect(not page.problems, f"{where}: no console or script error {page.problems}")  # type: ignore[attr-defined]
            page.context.close()

        def when_actions(mode: str, scheme: str) -> None:
            # proposal 011: a row action is drawn only on rows it applies to; the cell itself stays
            where = f"when {mode} {scheme}"
            page = open_page(mode, scheme)
            goto_tickets(page)
            desk_reset(page)
            page.reload()
            page.wait_for_selector("#ribbon [data-area=tickets] .bubble", timeout=10000)
            page.locator("#ribbon [data-area=tickets]").click()
            if page.locator("#btn-list").is_visible():
                page.click("#btn-list")
            page.locator("#side-body .tree-node[data-panel=cases]").click()
            page.wait_for_selector("#surface tbody tr", timeout=10000)

            def buttons(title: str) -> list[str]:
                row = page.locator("#surface tbody tr", has_text=title)
                return [
                    text.strip() for text in row.locator("td.row-actions button").all_inner_texts()
                ]

            report.expect(
                buttons("Cable request") == ["Resolve", "Close case"],
                f"{where}: a pending case gets Resolve and Close case only ({buttons('Cable request')})",
            )
            page.locator("#surface tbody tr", has_text="Cable request").get_by_role(
                "button", name="Resolve"
            ).click()
            for _ in range(20):
                if buttons("Cable request") == ["Archive", "Close case"]:
                    break
                page.wait_for_timeout(100)
            report.expect(
                buttons("Cable request") == ["Archive", "Close case"],
                f"{where}: once resolved the case loses Resolve and gains Archive ({buttons('Cable request')})",
            )
            report.expect(
                buttons("Monitor swap") == ["Resolve", "Close case"],
                f"{where}: the other (still pending) case is unchanged ({buttons('Monitor swap')})",
            )
            report.expect(
                page.get_by_role("button", name="Review", exact=True).count() == 0,
                f"{where}: a when on a column no row has draws no button (and raises no error)",
            )
            heads = page.locator("#surface thead th").count()
            cells = [
                page.locator("#surface tbody tr").nth(i).locator("td").count() for i in range(2)
            ]
            report.expect(
                cells == [heads, heads]
                and page.locator("#surface tbody td.row-actions").count() == 2,
                f"{where}: every row keeps its actions cell, no gap in the columns ({cells} of {heads})",
            )
            page.screenshot(path=str(out / f"{mode}-{scheme}-17-when-actions.png"))
            desk_reset(page)
            report.expect(not page.problems, f"{where}: no console or script error {page.problems}")  # type: ignore[attr-defined]
            page.context.close()

        def cards(mode: str, scheme: str) -> None:
            # below 900 CSS px a table row is a card: nothing past the viewport, every button in view,
            # the inspector opens from a card by click and by Enter; at 1440 the table is unchanged
            where = f"cards {mode} {scheme}"
            narrow = mode != "desktop"
            page = open_page(mode, scheme)
            goto_tickets(page)
            desk_reset(page)
            page.reload()
            page.wait_for_selector("#ribbon [data-area=tickets] .bubble", timeout=10000)
            page.locator("#ribbon [data-area=tickets]").click()
            inspector = page.locator("#inspector-body")
            for panel in ("queue", "recent", "intake", "cases", "reviews"):
                if page.locator("#btn-list").is_visible():
                    page.click("#btn-list")
                page.locator(f"#side-body .tree-node[data-panel={panel}]").click()
                page.wait_for_selector("#surface tbody tr", timeout=10000)
                page.wait_for_timeout(200)
                over = page.evaluate(
                    """() => {
                      const w = document.documentElement.clientWidth;
                      const wide = [...document.querySelectorAll('#surface *')].filter(
                        (e) => e.getBoundingClientRect().width > 0 && e.getBoundingClientRect().right > w + 1
                          && !e.closest('.sr-only') && !e.closest('.prose-box'));
                      const worst = (sel) => Math.max(0, ...[...document.querySelectorAll(sel)].map((e) => e.scrollWidth - e.clientWidth));
                      return { scroll: document.documentElement.scrollWidth - w,
                        content: Math.max(worst('#surface .content'), worst('#surface .scroll-x')),
                        wide: wide.slice(0, 3).map((e) => e.tagName + '.' + e.className) };
                    }"""
                )
                if narrow:
                    report.expect(
                        over["scroll"] <= 0 and over["content"] <= 0 and not over["wide"],
                        f"{where}: {panel}: nothing extends past the viewport {over}",
                    )
                    report.expect(
                        page.evaluate(
                            "getComputedStyle(document.querySelector('#surface thead')).display"
                        )
                        == "none",
                        f"{where}: {panel}: the header row is gone, rows are cards",
                    )
                else:
                    report.expect(
                        page.evaluate(
                            "getComputedStyle(document.querySelector('#surface thead')).display"
                        )
                        != "none"
                        and page.evaluate(
                            "getComputedStyle(document.querySelector('#surface tbody tr')).display"
                        )
                        == "table-row",
                        f"{where}: {panel}: at 1440 the table is unchanged",
                    )
                hidden = page.evaluate(
                    """() => [...document.querySelectorAll('#surface tbody button')].filter((b) => {
                      const r = b.getBoundingClientRect();
                      return r.width === 0 || r.left < 0 || r.right > document.documentElement.clientWidth + 1;
                    }).map((b) => b.textContent)"""
                )
                report.expect(not hidden, f"{where}: {panel}: every row button is in view {hidden}")
                keyed = page.evaluate(
                    "[...document.querySelectorAll('#surface tbody tr')].every((r) => r.hasAttribute('data-row-key') && r.dataset.rowKey === r.querySelector('td').innerText.trim().split('\\n').pop())"
                )
                report.expect(keyed, f"{where}: {panel}: every card carries data-row-key")
                page.screenshot(path=str(out / f"{mode}-{scheme}-20-cards-{panel}.png"))
            # a real Tab from a card reaches its first button
            if page.locator("#btn-list").is_visible():
                page.click("#btn-list")
            page.locator("#side-body .tree-node[data-panel=queue]").click()
            page.wait_for_selector("#surface tbody tr", timeout=10000)
            page.locator("#surface tbody tr").first.focus()
            page.keyboard.press("Tab")
            report.expect(
                page.evaluate(
                    "document.activeElement.tagName === 'BUTTON' && !!document.activeElement.closest('tr')"
                ),
                f"{where}: Tab from a card reaches its action button",
            )
            if narrow:  # a tinted card says its state in words, not by colour alone
                page.locator("#surface .view-menu > summary").click()
                page.locator("#surface .view-menu input[type=checkbox]").check()
                page.wait_for_selector("#surface tbody.tinted")
                card = page.locator("#surface tbody tr", has_text="Refund asked")
                report.expect(
                    "State: Waiting" in card.inner_text() and "pending" in card.inner_text(),
                    f"{where}: a tinted card names its state in words",
                )
                page.screenshot(path=str(out / f"{mode}-{scheme}-21-cards-tinted.png"))
                page.locator("#surface .view-menu input[type=checkbox]").uncheck()
                page.wait_for_timeout(1200)  # the choice is saved a moment after it is made
            # the built-in tables are cards too
            builtin = [
                ("system", "modules", "Modules"),
                ("system", "config", "Config"),
                ("system", "tasks", "Tasks"),
                ("activity", "events", "Events"),
                ("activity", "jobs", "Jobs"),
                ("activity", "audit", "Audit"),
            ]
            for area, panel, label in builtin:
                if page.locator("#btn-list").is_visible() and area != "home":
                    page.click("#btn-list")
                page.locator(f"#ribbon [data-area={area}]").click()
                if panel != "overview":
                    if page.locator("#btn-list").is_visible():
                        page.click("#btn-list")
                    page.locator(f"#side-body .tree-node[data-panel={panel}]").click()
                page.wait_for_timeout(1200)
                have = page.locator("#surface tbody tr").count()
                if label in ("Modules", "Config"):
                    report.expect(have > 0, f"{where}: built-in {label} has rows to measure")
                if not have:
                    continue
                over = page.evaluate(
                    """() => {
                      const w = document.documentElement.clientWidth;
                      const worst = (sel) => Math.max(0, ...[...document.querySelectorAll(sel)].map((e) => e.scrollWidth - e.clientWidth));
                      const out = [...document.querySelectorAll('#surface table, #surface table *')].filter((e) => {
                        const r = e.getBoundingClientRect();
                        return r.width > 0 && (r.right > w + 1 || r.left < -1); }).length;
                      const hid = [...document.querySelectorAll('#surface tbody button')].filter((b) => {
                        const r = b.getBoundingClientRect();
                        return r.width === 0 || r.right > w + 1; }).length;
                      return { scroll: document.documentElement.scrollWidth - w, scrollx: worst('#surface .scroll-x'),
                        content: worst('#surface .content'), outside: out, hiddenButtons: hid,
                        thead: getComputedStyle(document.querySelector('#surface thead')).display,
                        keyed: [...document.querySelectorAll('#surface tbody tr')].every((r) => r.hasAttribute('data-row-key')) };
                    }"""
                )
                if narrow:
                    report.expect(
                        over["scroll"] <= 0
                        and over["scrollx"] <= 0
                        and over["content"] <= 0
                        and over["outside"] == 0
                        and over["hiddenButtons"] == 0
                        and over["thead"] == "none",
                        f"{where}: built-in {label} ({have} rows) is cards, nothing past the viewport {over}",
                    )
                    report.expect(
                        over["keyed"], f"{where}: built-in {label} cards carry data-row-key"
                    )
                else:
                    report.expect(
                        over["thead"] != "none",
                        f"{where}: built-in {label} is still a table at 1440",
                    )
                page.screenshot(path=str(out / f"{mode}-{scheme}-22-cards-builtin-{panel}.png"))
            # the inspector opens from a card, by click and by Enter
            page.locator("#ribbon [data-area=tickets]").click()
            if page.locator("#btn-list").is_visible():
                page.click("#btn-list")
            page.locator("#side-body .tree-node[data-panel=cases]").click()
            page.wait_for_selector("#surface tbody tr", timeout=10000)
            page.locator("#surface tbody tr", has_text="Cable request").locator("td").first.click()
            report.expect(
                "Cable request" in (inspector.text_content() or ""),
                f"{where}: a click on a card opens the inspector",
            )
            card = page.locator("#surface tbody tr", has_text="Monitor swap")
            card.focus()
            page.keyboard.press("Enter")
            report.expect(
                "Monitor swap" in (inspector.text_content() or "")
                and "Cable request" not in (inspector.text_content() or ""),
                f"{where}: Enter on a card opens the inspector",
            )

            def names(t):
                return [
                    x.strip()
                    for x in page.locator("#surface tbody tr", has_text=t)
                    .locator("td.row-actions button")
                    .all_inner_texts()
                ]

            report.expect(
                names("Cable request") == ["Resolve", "Close case"],
                f"{where}: when still filters {names('Cable request')}",
            )
            card.get_by_role("button", name="Close case").focus()
            report.expect(
                page.evaluate("document.activeElement.textContent") == "Close case",
                f"{where}: a card's button takes the keyboard focus",
            )
            report.expect(not page.problems, f"{where}: no console or script error {page.problems}")  # type: ignore[attr-defined]
            page.context.close()

        def other_panel_stays() -> None:
            # the Cases table draws again (a live event) while a row of another panel is inspected
            page = open_page("desktop", "light")
            goto_tickets(page)
            desk_reset(page)
            report.expect(
                post(page, "/api/v1/ui/prefs", '{"layout": {"split": "vertical"}}', "PATCH") == 200,
                "split view on",
            )
            page.route(
                "**/api/v1/ui/events",
                lambda r: r.fulfill(
                    status=200,
                    headers={"Content-Type": "text/event-stream"},
                    body='data: {"name": "tickets.changed"}\n\n',
                ),
            )
            page.reload()
            page.wait_for_selector("#ribbon [data-area=tickets] .bubble", timeout=10000)
            page.locator("#ribbon [data-area=tickets]").click()
            page.locator("#side-body .tree-node[data-panel=recent]").click()
            page.wait_for_selector("#surface tbody tr", timeout=10000)
            page.locator("#surface-b").click()
            page.locator("#side-body .tree-node[data-panel=cases]").click()
            page.wait_for_selector("#surface-b tbody tr", timeout=10000)
            inspector = page.locator("#inspector-body")
            page.locator("#surface tbody tr", has_text="Login loop").locator("td").first.click()
            report.expect(
                "Login loop" in inspector.inner_text(), "split: a row of Recent is inspected"
            )
            redraws: list[int] = []
            page.on(
                "request",
                lambda r: redraws.append(1) if r.url.endswith("/api/v1/tickets/cases") else None,
            )
            page.wait_for_timeout(4000)  # the stream repeats its event every 3 s: Cases draws again
            report.expect(
                len(redraws) >= 1,
                f"split: the Cases table was drawn again meanwhile ({len(redraws)})",
            )
            report.expect(
                "Login loop" in inspector.inner_text()
                and page.locator("#app.no-inspect").count() == 0,
                "split: the inspector of the other panel is left alone",
            )
            desk_reset(page)
            post(page, "/api/v1/ui/prefs", '{"layout": {"split": null}}', "PATCH")
            page.context.close()

        def live_event() -> None:
            # an event the Cases panel listens for asks the counts once, with no command from this page
            page = open_page("desktop", "light")
            asked: list[int] = []
            page.route(
                "**/api/v1/ui/events",
                lambda r: r.fulfill(
                    status=200,
                    headers={"Content-Type": "text/event-stream"},
                    body='data: {"name": "tickets.changed"}\n\n',
                ),
            )
            goto_tickets(page)
            page.locator("#ribbon [data-area=tickets]").click()
            page.locator("#side-body .tree-node[data-panel=cases]").click()
            page.wait_for_selector("#surface tbody tr", timeout=10000)
            page.on(
                "request",
                lambda r: asked.append(1) if r.url.endswith("/api/v1/tickets/counts") else None,
            )
            page.wait_for_timeout(
                2500
            )  # the stream repeats every 3 s; each event is one debounced ask
            report.expect(
                1 <= len(asked) <= 2,
                f"live event: the area counts were asked at once, not by the clock ({len(asked)})",
            )
            page.context.close()

        def mapped() -> None:
            # the chip, the row colour and the sorting read one state: status.map in any case,
            # and a word nothing names stays uncoloured (not a grey "done")
            page = open_page("desktop", "light")
            goto_tickets(page)
            page.locator("#ribbon [data-area=tickets]").click()
            page.locator("#side-body .tree-node[data-panel=intake]").click()
            page.wait_for_selector("#surface tbody tr", timeout=10000)
            chip = lambda title: page.locator("#surface tbody tr", has_text=title).locator(".chip")  # noqa: E731
            report.expect(
                "state-waiting" in (chip("Desk move").get_attribute("class") or "")
                and "state-waiting" in (chip("Chair swap").get_attribute("class") or ""),
                "mapped: 'new' and 'New' from status.map show the waiting chip",
            )
            report.expect(
                (chip("Lamp later").get_attribute("class") or "").strip() == "chip",
                f"mapped: a word nothing names has no colour ({chip('Lamp later').get_attribute('class')})",
            )
            page.locator("#surface .view-menu summary").click()
            page.locator("#view-colour-intake").check()
            page.wait_for_selector("#surface tbody.tinted")
            row = page.locator("#surface tbody tr", has_text="Desk move")
            report.expect(
                "state-waiting" in (row.get_attribute("class") or ""),
                "mapped: the row colour agrees with the chip",
            )
            page.locator("#view-colour-intake").uncheck()  # leave nothing stored
            page.wait_for_timeout(500)
            report.expect(not page.problems, f"mapped: no console or script error {page.problems}")  # type: ignore[attr-defined]
            page.context.close()

        def escalate() -> None:
            # a danger action that opens a form still asks for a second click on Run
            page = open_page("desktop", "light")
            sent: list[str] = []
            page.on(
                "request",
                lambda r: (
                    sent.append(r.url)
                    if r.method == "POST" and r.url.endswith("/api/v1/rpc")
                    else None
                ),
            )
            pick_queue(page)
            page.locator("#surface tbody tr", has_text="Login loop").get_by_role(
                "button", name="Escalate"
            ).click()
            form = page.locator("#surface form.row-form")
            form.wait_for()
            run = form.locator("button[type=submit]")
            run.click()
            page.wait_for_timeout(500)
            report.expect(
                not sent and "again" in run.inner_text().lower(),
                f"danger + form: the first Run click only arms it ({len(sent)} sent, {run.inner_text()!r})",
            )
            run.click()
            page.wait_for_timeout(1500)
            report.expect(
                len(sent) == 1, f"danger + form: the second Run click runs it ({len(sent)} sent)"
            )
            page.context.close()

        def rgb(text: str) -> tuple[int, ...]:
            return tuple(int(n) for n in re.findall(r"\d+", text)[:3])

        def ratio(first: tuple[int, ...], second: tuple[int, ...]) -> float:
            def lum(c: tuple[int, ...]) -> float:
                lin = [
                    v / 255 / 12.92 if v / 255 <= 0.03928 else ((v / 255 + 0.055) / 1.055) ** 2.4
                    for v in c
                ]
                return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

            high, low = sorted((lum(first), lum(second)), reverse=True)
            return (high + 0.05) / (low + 0.05)

        def open_settings_look(page: Any) -> None:
            page.locator("#ribbon [data-area=settings]").click()
            if page.locator("#btn-list").is_visible():
                page.click("#btn-list")
            page.locator("#side-body .tree-node[data-panel=appearance]").click()
            page.wait_for_selector("#look-state-waiting")

        def set_colour(page: Any, name: str, value: str) -> None:
            page.locator(f"#look-state-{name}").evaluate(
                "(e, v) => { e.value = v; e.dispatchEvent(new Event('input', { bubbles: true }));"
                " e.dispatchEvent(new Event('change', { bubbles: true })); }",
                value,
            )

        def bubbles_ok(page: Any, where: str) -> None:
            for node in page.locator(".bubble").all():
                paint = node.evaluate(
                    "(e) => [getComputedStyle(e).backgroundColor, getComputedStyle(e).color]"
                )
                report.expect(
                    ratio(rgb(paint[0]), rgb(paint[1])) >= 4.5,
                    f"{where}: bubble text reads on its colour ({ratio(rgb(paint[0]), rgb(paint[1])):.1f}:1)",
                )

        def states(mode: str, scheme: str) -> None:
            where = f"states {mode} {scheme}"
            page = open_page(mode, scheme)
            goto_tickets(page)
            open_settings_look(page)
            page.locator("#look-state-waiting").scroll_into_view_if_needed()
            report.expect(
                page.locator("#look-bubble-style").input_value() == "number"
                and page.locator("#look-state-bubble-ok").count() == 0,
                f"{where}: defaults are numbers, and ok has no bubble choice",
            )
            page.screenshot(path=str(out / f"{mode}-{scheme}-10-states-default.png"))
            set_colour(page, "warning", "#ffff00")
            note = page.locator(".contrast-note:visible")
            report.expect(
                note.count() == 1 and "3:1" in note.inner_text(),
                f"{where}: a pale colour is refused live, naming the ratio ({note.all_inner_texts()})",
            )
            page.screenshot(path=str(out / f"{mode}-{scheme}-11-states-refused.png"))
            report.expect(
                page.locator("#look-state-warning").input_value() != "#ffff00",
                f"{where}: the refused colour is not kept",
            )
            set_colour(page, "waiting", "#b45309")
            page.wait_for_selector("#look-bubble-style")
            page.locator("#look-bubble-style").select_option("dot")
            page.wait_for_timeout(500)
            page.locator("#look-state-bubble-warning").uncheck()
            page.wait_for_timeout(500)
            page.locator("#look-state-waiting").scroll_into_view_if_needed()
            page.screenshot(path=str(out / f"{mode}-{scheme}-12-states-changed.png"))
            page.locator("#ribbon [data-area=tickets]").click()
            if page.locator("#btn-list").is_visible():
                page.click("#btn-list")
            page.wait_for_selector("#side-body .tree-node[data-panel=open] .bubble")
            row = page.locator("#side-body .tree-node[data-panel=open]")
            kinds = [(b.get_attribute("class") or "") for b in row.locator(".bubble").all()]
            report.expect(
                len(kinds) == 3
                and all("dot" in k for k in kinds)
                and "state-warning" not in " ".join(kinds),
                f"{where}: dots, and no warning bubble ({kinds})",
            )
            report.expect(
                row.locator(".bubble .n").count() == 0 and row.locator(".bubble svg").count() == 3,
                f"{where}: a dot has no number but keeps its icon",
            )
            fill = row.locator(".bubble.state-waiting").evaluate(
                "(e) => getComputedStyle(e).backgroundColor"
            )
            report.expect(
                rgb(fill) == (180, 83, 9),
                f"{where}: the waiting bubble has the chosen colour ({fill})",
            )
            bubbles_ok(page, where)
            page.screenshot(path=str(out / f"{mode}-{scheme}-13-bubbles-changed.png"))
            page.reload()
            page.wait_for_selector("#ribbon [data-area=tickets] .bubble", timeout=10000)
            page.locator("#ribbon [data-area=tickets]").click()
            if page.locator("#btn-list").is_visible():
                page.click("#btn-list")
            page.wait_for_selector("#side-body .tree-node[data-panel=open] .bubble")
            after = page.locator("#side-body .tree-node[data-panel=open] .bubble.state-waiting")
            report.expect(
                rgb(after.evaluate("(e) => getComputedStyle(e).backgroundColor")) == (180, 83, 9),
                f"{where}: the choice survives a reload",
            )
            open_settings_look(page)
            page.get_by_role("button", name="Reset to defaults").click()
            page.wait_for_timeout(800)
            report.expect(
                page.locator("#look-bubble-style").input_value() == "number"
                and page.locator("#look-state-bubble-warning").is_checked(),
                f"{where}: Reset to defaults brings back numbers and every bubble",
            )
            stored = page.evaluate("() => fetch('/api/v1/ui/prefs').then((r) => r.json())")
            report.expect(
                "states" not in stored.get("settings", {}),
                f"{where}: the reset leaves nothing stored",
            )
            # untick all four: no bubble anywhere, and it survives a reload (an empty list is not "default")
            for name in ("error", "waiting", "warning", "running"):
                page.locator(f"#look-state-bubble-{name}").uncheck()
                page.wait_for_timeout(500)
            page.reload()
            page.wait_for_selector("#ribbon .ribbon-item", timeout=10000)
            page.wait_for_timeout(1500)
            page.locator("#ribbon [data-area=tickets]").click()
            if page.locator("#btn-list").is_visible():
                page.click("#btn-list")
            page.wait_for_selector("#side-body .tree-node[data-panel=open]")
            page.wait_for_timeout(1000)
            report.expect(
                page.locator(".bubble").count() == 0,
                f"{where}: all four unticked and reloaded: no bubble anywhere ({page.locator('.bubble').count()})",
            )
            # a pale colour for a dark-theme person; a theme switch falls back to the default
            warn = "#side-body .tree-node[data-panel=open] .bubble.state-warning"
            patch = (
                '{"settings": {"theme": "graphite", "states": {"colors": {"warning": "#ffff00"}}}}'
            )
            report.expect(
                post(page, "/api/v1/ui/prefs", patch, "PATCH") == 200,
                f"{where}: pale yellow is accepted on a dark theme",
            )
            page.reload()
            page.locator("#ribbon [data-area=tickets]").click()
            if page.locator("#btn-list").is_visible():
                page.click("#btn-list")
            page.wait_for_selector(warn, timeout=10000)
            fill = page.locator(warn).evaluate("(e) => getComputedStyle(e).backgroundColor")
            report.expect(
                rgb(fill) == (255, 255, 0),
                f"{where}: the pale colour shows on the dark theme ({fill})",
            )
            report.expect(
                post(page, "/api/v1/ui/prefs", '{"settings": {"theme": "light"}}', "PATCH") == 200,
                f"{where}: switching theme is not refused",
            )
            page.reload()
            page.locator("#ribbon [data-area=tickets]").click()
            if page.locator("#btn-list").is_visible():
                page.click("#btn-list")
            page.wait_for_selector(warn, timeout=10000)
            fill = page.locator(warn).evaluate("(e) => getComputedStyle(e).backgroundColor")
            report.expect(
                rgb(fill) != (255, 255, 0),
                f"{where}: on the light theme the default shows, not the faint colour ({fill})",
            )
            bubbles_ok(page, where)
            open_settings_look(page)
            report.expect(
                "default is used" in page.locator(".state-line", has_text="Warning").inner_text(),
                f"{where}: Settings says the saved colour is too faint on this theme",
            )
            page.screenshot(path=str(out / f"{mode}-{scheme}-14-states-faint.png"))
            if (
                home is not None
            ):  # a custom theme counts with its own panel, an unknown one as the system
                (home / "themes").mkdir(exist_ok=True)
                (home / "themes" / "night.json").write_text(
                    '{"panel": "#050505"}', encoding="utf-8"
                )
                yellow = '"states": {"colors": {"error": "#ffff00"}}'
                night = post(
                    page,
                    "/api/v1/ui/prefs",
                    '{"settings": {"theme": "night", ' + yellow + "}}",
                    "PATCH",
                )
                unknown = post(
                    page,
                    "/api/v1/ui/prefs",
                    '{"settings": {"theme": "nope", ' + yellow + "}}",
                    "PATCH",
                )
                report.expect(
                    (night, unknown) == (200, 400),
                    f"{where}: the daemon accepts pale yellow on a custom dark theme and refuses it on an unknown one ({night}, {unknown})",
                )
                # the browser reports the refusal above a moment later; exactly that one is expected
                for _ in range(50):
                    if any("400" in line for line in page.problems):  # type: ignore[attr-defined]
                        break
                    page.wait_for_timeout(100)
                expected = next(line for line in page.problems if "400" in line)  # type: ignore[attr-defined]
                page.problems.remove(expected)  # type: ignore[attr-defined]
                for theme, faint in (("night", False), ("nope", True)):
                    post(
                        page,
                        "/api/v1/ui/prefs",
                        '{"settings": {"theme": "' + theme + '", "states": null}}',
                        "PATCH",
                    )
                    page.reload()
                    open_settings_look(page)
                    if faint:
                        set_colour(page, "error", "#ffff00")
                    else:  # it is saved: the next theme must not overtake that
                        with page.expect_response(
                            lambda r: r.url.endswith("/ui/prefs") and r.request.method == "PATCH"
                        ):
                            set_colour(page, "error", "#ffff00")
                    shown = page.locator(".contrast-note:visible").count() == 1
                    report.expect(
                        shown == faint,
                        f"{where}: the browser agrees for theme {theme!r}: pale yellow {'refused' if faint else 'accepted'} live",
                    )
            post(page, "/api/v1/ui/prefs", '{"settings": {"theme": null, "states": null}}', "PATCH")
            report.expect(not page.problems, f"{where}: no console or script error {page.problems}")  # type: ignore[attr-defined]
            page.context.close()

        POSITIVE = {
            "pos_sha256": DIGEST,
            "pos_jwt": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I1v",
            "pos_blob": "q83vEjRWeJq0XU2d8kQp1zLmN7bT5yHc9AaBcDeF+gHzIj==",
            "pos_etag": '"33a64df551425fcc55e4d42a148795d9f25f89d4"',
            "pos_weak_etag": 'W/"33a64df551425fcc55e4d42a148795d9f25f89d4"',
        }
        NEGATIVE = {
            "neg_slug": "Quarterly-Report-2024-Final-Draft-Version",
            "neg_path": "/srv/Backups/Site2024/Weekly/Full",
            "neg_email": "Someone.Surname2024@example-company.organisation.eu",
            "neg_url": "https://Example.com/Reports/2024/Quarterly/Final",
            "neg_sentence": "This is a long sentence with more than thirty-two characters 2024",
            "neg_name": "Bartholomew Alexander Montgomery Fitzgerald",
            "neg_short": "a1B2c3",
        }

        def heuristic() -> None:
            # what looks like a hash folds by its value; slugs, paths, addresses and sentences stay in view
            page = open_page("desktop", "light")
            ticket = {"title": "Odd values", **POSITIVE, **NEGATIVE}
            page.route("**/api/v1/tickets/ticket**", lambda r: r.fulfill(json={"ticket": ticket}))
            pick_queue(page)
            details_of(page, "Login loop")
            folded = [
                d.text_content()
                for d in page.locator("#surface .detail details.technical dl dt").all()
            ]  # the fold is closed
            report.expect(
                folded == list(POSITIVE), f"hash-looking values fold, nothing else does {folded}"
            )
            page.context.close()

        def secret_by_name() -> None:
            # even when the catalogue does not flag an argument secret, a secret-looking name is never filled
            page = open_page("desktop", "light")

            def strip(route: Any) -> None:
                response = route.fetch()
                body = response.json()
                for command in body["commands"]:
                    for arg in command.get("args", []):
                        arg["secret"] = False
                route.fulfill(response=response, json=body)

            page.route("**/api/v1/ui/catalog", strip)
            pick_queue(page)
            form = reply(page, "Login loop")
            asked = [n.inner_text() for n in form.locator(":scope > .field label").all()]
            report.expect(
                "Token" in asked and form.locator("#f-queue-reply-token").input_value() == "",
                f"a secret-looking name is never filled from a row, flagged or not {asked}",
            )
            page.context.close()

        def row_without_column() -> None:
            page = open_page("desktop", "light")

            def strip(route: Any) -> None:
                response = route.fetch()
                body = response.json()
                for item in body["tickets"]:
                    item.pop("etag", None)
                route.fulfill(response=response, json=body)

            page.route("**/api/v1/tickets/queue", strip)
            pick_queue(page)
            form = reply(page, "Login loop")
            asked = [n.inner_text() for n in form.locator(":scope > .field label").all()]
            report.expect(
                asked == ["Etag", "Token", "Note"]
                and form.locator("#f-queue-reply-etag").input_value() == ""
                and form.locator("details.technical summary").inner_text().strip()
                == "Technical details (1)",
                f"a row without the column: the field stays in view and empty {asked}",
            )
            page.context.close()

        def two_tabs() -> None:
            # two tabs loaded before either saves: each tab's choice for a different panel survives
            first = open_page("desktop", "light")
            second = open_page("desktop", "light")
            for page in (first, second):
                goto_tickets(page)
            for page, panel in ((first, "queue"), (second, "recent")):
                page.locator("#ribbon [data-area=tickets]").click()
                page.locator(f"#side-body .tree-node[data-panel={panel}]").click()
                page.wait_for_selector("#surface tbody tr", timeout=10000)
                page.locator("#surface .view-menu > summary").click()
                page.locator("#surface .view-menu input[type=checkbox]").check()
                page.wait_for_timeout(1500)
            third = open_page("desktop", "light")
            goto_tickets(third)
            kept = []
            for panel in ("queue", "recent"):
                third.locator("#ribbon [data-area=tickets]").click()
                third.locator(f"#side-body .tree-node[data-panel={panel}]").click()
                third.wait_for_selector("#surface tbody tr", timeout=10000)
                kept.append(third.locator("#surface tbody.tinted").count() == 1)
            report.expect(kept == [True, True], f"two tabs: both panels keep their colour {kept}")
            for panel in ("queue", "recent"):  # leave nothing stored
                third.locator(f"#side-body .tree-node[data-panel={panel}]").click()
                third.wait_for_selector("#surface tbody tr", timeout=10000)
                third.locator("#surface .view-menu > summary").click()
                third.locator("#surface .view-menu input[type=checkbox]").uncheck()
                third.wait_for_timeout(1500)
            for page in (first, second, third):
                page.context.close()

        def people(mode: str, scheme: str) -> None:
            # proposal 015: labels in the inspector, prose cells, a cell that opens a panel
            where = f"people {mode} {scheme}"
            page = open_page(mode, scheme)
            goto_tickets(page)
            desk_reset(page)
            page.reload()
            page.wait_for_selector("#ribbon [data-area=tickets] .bubble", timeout=10000)
            page.locator("#ribbon [data-area=tickets]").click()
            if page.locator("#btn-list").is_visible():
                page.click("#btn-list")
            page.locator("#side-body .tree-node[data-panel=reviews]").click()
            page.wait_for_selector("#surface tbody tr", timeout=10000)
            row = page.locator("#surface tbody tr", has_text="Printer rollers")
            row.locator("td").first.click()
            names = [text.strip() for text in page.locator("#inspector-body dt").all_inner_texts()]
            report.expect(
                "Opened" in names and "Proposed text" in names and "Case" in names,
                f"{where}: the inspector names fields by the column label {names}",
            )
            report.expect(
                "opened_at" not in names, f"{where}: the inspector does not show opened_at"
            )
            # the inspector speaks like the table: a date, not epoch seconds; prose wrapped with "more"
            said = (
                page.locator("#inspector-body dt", has_text="Opened")
                .locator("xpath=following-sibling::dd[1]")
                .text_content()
                or ""
            ).strip()
            report.expect(
                bool(said) and not re.fullmatch(r"\d{6,}", said) and "1764547200" not in said,
                f"{where}: the inspector shows a date, not epoch seconds ({said!r})",
            )
            if not page.locator("#inspector").is_visible():
                page.keyboard.press(
                    "Control+Alt+b"
                )  # below 1100 px the inspector is a drawer; the shell's own shortcut opens it
                page.wait_for_selector("#app.show-inspector #inspector", timeout=3000)
            pane = page.locator("#inspector-body .prose")
            report.expect(
                pane.locator(".prose-box p").count() == 5
                and page.locator("#inspector-body pre.block").count() == 0,
                f"{where}: the inspector's prose is wrapped paragraphs, not a pre block",
            )
            page.wait_for_selector("#inspector-body .prose button", timeout=5000)
            pmore = pane.locator("button")
            report.expect(
                pmore.count() == 1 and pmore.inner_text().strip() == "more",
                f"{where}: the inspector's prose has a 'more' button",
            )
            pmore.click()
            report.expect(
                pmore.inner_text().strip() == "less"
                and pane.locator(".prose-box.open").count() == 1,
                f"{where}: 'more' in the inspector shows the whole text",
            )
            report.expect(
                "Printer rollers" in (page.locator("#inspector-body").text_content() or ""),
                f"{where}: reading more does not change the inspected row",
            )
            pmore.focus()
            page.keyboard.press("Enter")  # the keyboard, as a person without a mouse would
            report.expect(
                pmore.inner_text().strip() == "more",
                f"{where}: Enter in the inspector clips the text again",
            )
            page.screenshot(path=str(out / f"{mode}-{scheme}-17b-inspector-date-prose.png"))
            if page.locator("#app.show-inspector").count():
                page.keyboard.press(
                    "Control+Alt+b"
                )  # close the drawer again: the next screenshots are not half covered
                page.wait_for_selector("#app:not(.show-inspector)", timeout=3000)
            folded = [  # the fold is closed: read the text, not what is visible
                (d.text_content() or "").strip()
                for d in page.locator("#inspector-body details.technical dl dt").all()
            ]
            report.expect(
                "id" in folded, f"{where}: the technical fold names a field by its raw key {folded}"
            )
            box = row.locator(".prose-box")
            more = row.locator(".prose button")
            report.expect(
                box.locator("p").count() == 5,
                f"{where}: the paragraphs of the text are kept ({box.locator('p').count()})",
            )
            clipped = box.evaluate("e => e.scrollHeight > e.clientHeight + 1")
            lines = box.evaluate("e => e.clientHeight / parseFloat(getComputedStyle(e).lineHeight)")
            report.expect(
                clipped and lines <= 6.2, f"{where}: a long text is clipped at six lines ({lines})"
            )
            cut = box.evaluate(CUT_LINES_JS)
            report.expect(
                cut == 0, f"{where}: the clip falls between two lines ({cut} lines cut through)"
            )
            report.expect(
                more.count() == 1 and more.inner_text().strip() == "more",
                f"{where}: a 'more' button shows",
            )
            report.expect(
                more.get_attribute("aria-expanded") == "false",
                f"{where}: the button says it is closed",
            )
            page.screenshot(path=str(out / f"{mode}-{scheme}-17-prose-clipped.png"))
            more.focus()
            report.expect(
                page.evaluate("document.activeElement && document.activeElement.textContent")
                == "more",
                f"{where}: 'more' takes the keyboard focus",
            )
            page.keyboard.press("Enter")
            report.expect(
                box.evaluate("e => e.scrollHeight <= e.clientHeight + 1")
                and more.inner_text().strip() == "less"
                and more.get_attribute("aria-expanded") == "true",
                f"{where}: Enter shows the whole text and the button says 'less'",
            )
            page.screenshot(path=str(out / f"{mode}-{scheme}-18-prose-open.png"))
            page.keyboard.press("Enter")
            report.expect(
                box.evaluate("e => e.scrollHeight > e.clientHeight + 1")
                and more.inner_text().strip() == "more",
                f"{where}: Enter again clips it",
            )
            short = page.locator("#surface tbody tr", has_text="Short note")
            report.expect(
                short.locator(".prose button").count() == 0
                and short.locator(".prose p").count() == 1,
                f"{where}: a short text has no 'more' button",
            )
            report.expect(
                row.locator("td.cell-open button").count() == 1
                and short.locator("td.cell-open button").count() == 1,
                f"{where}: an open cell is a button",
            )
            report.expect(
                row.locator("td", has_text="x-1").locator("button").count() == 0,
                f"{where}: an open cell whose target is not there is plain text",
            )
            row.locator("td.cell-open button").focus()
            page.keyboard.press("Enter")
            page.wait_for_selector("#surface tbody tr:has-text('Cable request')", timeout=10000)
            report.expect(
                page.locator("#surface tbody tr", has_text="Printer rollers").count() == 0,
                f"{where}: the open cell jumped to the Cases panel",
            )
            page.screenshot(path=str(out / f"{mode}-{scheme}-19-open-jumped.png"))
            report.expect(not page.problems, f"{where}: no console or script error {page.problems}")  # type: ignore[attr-defined]
            page.context.close()

        def kinds_like_table(mode: str, scheme: str) -> None:
            # the table, the inspector and "Details" draw a time, a size and a length the same way
            where = f"kinds {mode} {scheme}"
            page = open_page(mode, scheme)
            pick_queue(page)
            row = page.locator("#surface tbody tr", has_text="Login loop")
            cells = row.inner_text()
            report.expect(
                "3.0 KB" in cells and "2h 3m" in cells,
                f"{where}: the table shows a size and a length",
            )
            row.locator("td").first.click()
            inspector = page.locator("#inspector-body")
            if (
                mode == "desktop"
            ):  # the inspector is open beside the table: a value stays on one line
                kinds = re.compile(r"^(\d+(\.\d)? [KMGT]?B|\d+[dhms]( \d+[hms])?|.*\d:\d\d.*)$")
                tight = [
                    (cell.inner_text().strip(), cell.evaluate(LINES_JS))
                    for cell in row.locator("td").all()
                    if kinds.match(cell.inner_text().strip())
                ]
                report.expect(
                    len(tight) >= 3 and all(lines == 1 for _, lines in tight),
                    f"{where}: a size, a length and a time do not wrap with the inspector open {tight}",
                )
                cut_off = [
                    names
                    for line in page.locator("#surface tbody tr").all()
                    if (names := line.evaluate(CLIPPED_BUTTONS_JS))
                ]
                report.expect(
                    not cut_off,
                    f"{where}: no row button is cut off with the inspector open {cut_off}",
                )
                page.screenshot(path=str(out / f"{mode}-{scheme}-17d-queue-inspector.png"))
            shown = inspector.text_content() or ""
            report.expect(
                "3.0 KB" in shown
                and "2h 3m" in shown
                and "3072" not in shown
                and "7400" not in shown
                and "1764979200" not in shown,
                f"{where}: the inspector shows them formatted ({shown[:120]!r})",
            )
            row.get_by_role("button", name="Details").click()
            page.wait_for_selector("#surface .detail .kv-wrap")
            seen = page.locator("#surface .detail").inner_text()
            report.expect(
                "3.0 KB" in seen and "2h 3m" in seen and "3072" not in seen and "7400" not in seen,
                f"{where}: Details shows a size and a length formatted ({seen[:120]!r})",
            )
            opened = (
                page.locator("#surface .detail dt", has_text="opened")
                .locator("xpath=following-sibling::dd[1]")
                .text_content()
                or ""
            )
            report.expect(
                bool(opened.strip())
                and "1764979200" not in opened
                and not re.fullmatch(r"\s*\d{6,}\s*", opened),
                f"{where}: Details shows opened as a date ({opened!r})",
            )
            page.screenshot(path=str(out / f"{mode}-{scheme}-17c-details-kinds.png"))
            report.expect(not page.problems, f"{where}: no console or script error {page.problems}")  # type: ignore[attr-defined]
            page.context.close()

        def inspector_keeps(mode: str, scheme: str) -> None:
            # an action button on row B does not make B the inspected row while A is inspected
            where = f"inspector keeps {mode} {scheme}"
            page = open_page(mode, scheme)
            goto_tickets(page)
            desk_reset(page)
            page.reload()
            page.wait_for_selector("#ribbon [data-area=tickets] .bubble", timeout=10000)
            page.locator("#ribbon [data-area=tickets]").click()
            if page.locator("#btn-list").is_visible():
                page.click("#btn-list")
            page.locator("#side-body .tree-node[data-panel=cases]").click()
            page.wait_for_selector("#surface tbody tr", timeout=10000)
            inspector = page.locator("#inspector-body")
            page.locator("#surface tbody tr", has_text="Cable request").locator("td").first.click()
            report.expect(
                "Cable request" in (inspector.text_content() or ""), f"{where}: row A is inspected"
            )
            page.locator("#surface tbody tr", has_text="Monitor swap").get_by_role(
                "button", name="Resolve"
            ).click()
            for _ in range(30):
                if (
                    page.locator("#surface tbody tr", has_text="Monitor swap")
                    .locator(".chip", has_text="resolved")
                    .count()
                ):
                    break
                page.wait_for_timeout(100)
            page.wait_for_timeout(300)
            shown = inspector.text_content() or ""
            report.expect(
                page.locator("#surface tbody tr", has_text="Monitor swap")
                .locator(".chip", has_text="resolved")
                .count()
                == 1,
                f"{where}: the action on row B ran",
            )
            report.expect(
                "Cable request" in shown and "Monitor swap" not in shown,
                f"{where}: the inspector still shows row A after a button on row B ({shown[:60]!r})",
            )
            desk_reset(page)
            report.expect(not page.problems, f"{where}: no console or script error {page.problems}")  # type: ignore[attr-defined]
            page.context.close()

        def thresholds(mode: str, scheme: str) -> None:
            # proposal 014: cards coloured by range keys, the Problems tile names what is wrong,
            # Diagnostics leads to the area; a value that is no number has no colour and no error
            where = f"thresholds {mode} {scheme}"
            page = open_page(mode, scheme)
            goto_tickets(page)
            page.locator("#ribbon [data-area=home]").click()
            page.wait_for_selector(
                "[data-card='tickets.big'] strong:not(:has-text('…'))", timeout=10000
            )
            folded = page.locator("details.fold:not([open]):visible > summary")
            while folded.count():  # cards with nothing in them and the program's numbers
                folded.first.click()
            card = lambda name: page.locator(f"[data-card='tickets.{name}']")  # noqa: E731

            def look_of(name: str) -> tuple[str, str]:
                found = (card(name).get_attribute("class") or "").split()
                return (
                    next((c for c in found if c.startswith("state-")), ""),
                    card(name).locator(".state-word").inner_text()
                    if card(name).locator(".state-word").count()
                    else "",
                )

            expected = {
                "zero": ("state-done", "Done"),  # "0" is an exact key: it wins over ">=0"
                "three": ("state-waiting", "Waiting"),
                "digits": ("state-waiting", "Waiting"),  # the text "3" counts as a number
                "big": ("state-waiting", "Waiting"),  # the first range that holds wins
                "na": ("", ""),
                "blank": ("", ""),  # "" is not 0
                "missing": ("", ""),
                "size": ("", ""),  # "12 GB" is not a number
            }
            for name, want in expected.items():
                report.expect(
                    look_of(name) == want, f"{where}: card {name} looks {want} ({look_of(name)})"
                )
            report.expect(
                card("missing").locator("strong").inner_text() == "-",
                f"{where}: a missing value is drawn as a dash",
            )
            page.screenshot(path=str(out / f"{mode}-{scheme}-20-thresholds-cards.png"))
            problems = page.locator("button.tile", has_text="Problems")
            report.expect(
                "tickets \u00b7 backlog" in problems.inner_text(),
                f"{where}: the Problems tile names the worst check ({problems.inner_text()!r})",
            )
            report.expect(
                1 <= problems.locator(".tile-line").count() <= 3,
                f"{where}: the Problems tile names at most three checks",
            )
            problems.click()
            page.wait_for_selector("li.check")
            line = page.locator("li.check", has_text="tickets \u00b7 backlog")
            button = line.locator("button", has_text="Open Tickets")
            report.expect(button.count() == 1, f"{where}: the check offers 'Open Tickets'")
            page.locator("#diag-info").check()
            report.expect(
                page.locator("li.check button", has_text="Open").count()
                == page.locator("li.check", has_text="tickets \u00b7 ").count(),
                f"{where}: only a check whose module has an area offers 'Open'",
            )
            page.screenshot(path=str(out / f"{mode}-{scheme}-21-thresholds-diagnostics.png"))
            button.click()
            page.wait_for_selector("#ribbon [data-area=tickets][aria-current=true]", timeout=10000)
            report.expect(True, f"{where}: 'Open Tickets' goes to the area")
            report.expect(not page.problems, f"{where}: no console or script error {page.problems}")  # type: ignore[attr-defined]
            page.context.close()

        def backoff() -> None:
            # a route that fails shows no bubble and is asked less and less often
            page = open_page("desktop", "light", clock=True)
            asked: list[int] = []

            def fail(route: Any) -> None:
                asked.append(1)
                route.fulfill(status=500, json={"error": "boom"})

            page.route(OPEN_COUNTS, fail)
            page.goto(url)
            page.wait_for_selector("#ribbon .ribbon-item[data-area=tickets]", timeout=30000)
            page.locator("#ribbon [data-area=tickets]").click()
            page.wait_for_selector("#side-body .tree-node[data-panel=open]")
            for _ in range(6):
                page.clock.run_for(15000)
                page.wait_for_timeout(150)
            report.expect(
                page.locator("#side-body .tree-node[data-panel=open] .bubble").count() == 0,
                "a failing counts route shows no bubble",
            )
            report.expect(
                1 <= len(asked) <= 4,
                f"a failing counts route is asked less and less often ({len(asked)} of 7 rounds)",
            )
            page.context.close()

        def junk() -> None:
            # numbers that are not numbers never make a bubble; a digit string does
            page = open_page("desktop", "light")
            body = '{"error":"x","waiting":-2,"warning":true,"running":"Infinity","ok":[3],"done":1e309}'
            page.route(OPEN_COUNTS, lambda r: r.fulfill(body=body, content_type="application/json"))
            page.goto(url)
            page.wait_for_selector("#ribbon .ribbon-item[data-area=tickets]", timeout=30000)
            page.locator("#ribbon [data-area=tickets]").click()
            page.wait_for_selector("#side-body .tree-node[data-panel=open]")
            page.wait_for_timeout(500)
            report.expect(
                page.locator("#side-body .tree-node[data-panel=open] .bubble").count() == 0,
                "junk values (text, negative, true, Infinity, array) make no bubble",
            )
            page.unroute(OPEN_COUNTS)
            page.route(OPEN_COUNTS, lambda r: r.fulfill(json={"waiting": "4"}))
            page.reload()
            page.wait_for_selector("#side-body .tree-node[data-panel=open] .bubble", timeout=10000)
            report.expect(
                page.locator("#side-body .tree-node[data-panel=open] .bubble .n").first.inner_text()
                == "4",
                'a plain digit string "4" shows 4',
            )
            page.context.close()

        def signed_out() -> None:
            # after sign-out: no bubbles of the last person, and no counts requests at all
            page = open_page("desktop", "light")
            page.goto(url)
            page.wait_for_selector("#ribbon [data-area=tickets] .bubble", timeout=30000)
            page.click("#state-pill")
            page.click("#conn button:has-text('Sign out')")
            page.wait_for_selector("#token-gate", state="visible", timeout=10000)
            report.expect(
                page.locator("#ribbon .bubble").count() == 0,
                "signed out: the last person's bubbles are gone",
            )
            asked: list[str] = []
            page.on("request", lambda r: asked.append(r.url) if "/counts" in r.url else None)
            page.wait_for_timeout(31000)  # two ticks of the 15 s timer
            report.expect(
                not asked,
                f"signed out: no counts request in 31 s with the sign-in page up ({len(asked)})",
            )
            page.context.close()

        def tour(mode: str, scheme: str) -> None:
            # the first-run bubble never covers the "Your modules" heading; on a phone it sits below it
            where = f"tour {mode} {scheme}"
            page = open_page(mode, scheme)
            goto_tickets(page)
            post(
                page, "/api/v1/ui/prefs", '{"settings": {"tour": null}}', "PATCH"
            )  # the first run again
            page.reload()
            page.wait_for_selector(".tour", timeout=10000)
            heading = page.locator("#surface h2:has-text('Your modules')")
            heading.wait_for(timeout=10000)
            steps = 0
            while page.locator(".tour").count() and steps < 8:
                steps += 1
                box = page.locator(".tour").bounding_box()
                head = heading.bounding_box()
                if head is None or box is None:
                    break
                apart = (
                    box["y"] >= head["y"] + head["height"] - 1
                    or box["y"] + box["height"] <= head["y"] + 1
                    or box["x"] + box["width"] <= head["x"] + 1
                    or box["x"] >= head["x"] + head["width"] - 1
                )
                report.expect(apart, f"{where}: step {steps}: the bubble leaves the heading free")
                if mode == "phone":
                    report.expect(
                        box["y"] >= head["y"] + head["height"] - 1,
                        f"{where}: step {steps}: on a phone the bubble sits below the heading",
                    )
                if steps == 1:
                    page.screenshot(path=str(out / f"tour-{mode}-{scheme}.png"))
                done = page.locator(".tour button:has-text('Done')")
                if done.count():
                    done.click()
                else:
                    page.locator(".tour button:has-text('Next')").click()
                page.wait_for_timeout(150)
            report.expect(steps >= 1, f"{where}: the tour ran")
            page.context.close()

        try:
            sign_in()
        except Exception as error:  # nothing else can run without a page
            report.expect(False, f"signing in stopped: {str(error).splitlines()[0]}")
            browser.close()
            return report.problems
        if only == "tour":
            for mode in modes:
                for scheme in ("light", "dark"):
                    try:
                        tour(mode, scheme)
                    except Exception as error:
                        report.expect(
                            False, f"tour {mode} {scheme} stopped: {str(error).splitlines()[0]}"
                        )
            browser.close()
            return report.problems
        for mode in modes:
            for scheme in ("light", "dark"):
                try:
                    look(mode, scheme)
                except Exception as error:  # a missing element is a finding
                    report.expect(False, f"{mode} {scheme} stopped: {str(error).splitlines()[0]}")
        for mode in modes:
            for scheme in ("light", "dark"):
                try:
                    rows(mode, scheme)
                except Exception as error:
                    report.expect(
                        False, f"rows {mode} {scheme} stopped: {str(error).splitlines()[0]}"
                    )
        for mode in modes:
            for scheme in ("light", "dark"):
                for scenario in (technical, row_form, reject_form, states, slovak):
                    try:
                        scenario(mode, scheme)
                    except Exception as error:
                        report.expect(
                            False,
                            f"{scenario.__name__} {mode} {scheme} stopped: {str(error).splitlines()[0]}",
                        )
        for mode in modes:
            for scheme in ("light", "dark"):
                try:
                    after_action(mode, scheme)
                except Exception as error:
                    report.expect(
                        False, f"after_action {mode} {scheme} stopped: {str(error).splitlines()[0]}"
                    )
        for mode in modes:
            for scheme in ("light", "dark"):
                try:
                    when_actions(mode, scheme)
                except Exception as error:
                    report.expect(
                        False, f"when_actions {mode} {scheme} stopped: {str(error).splitlines()[0]}"
                    )
        for mode in modes:
            for scheme in ("light", "dark"):
                try:
                    thresholds(mode, scheme)
                except Exception as error:
                    report.expect(
                        False, f"thresholds {mode} {scheme} stopped: {str(error).splitlines()[0]}"
                    )
        for mode in modes:
            for scheme in ("light", "dark"):
                try:
                    cards(mode, scheme)
                except Exception as error:
                    report.expect(
                        False, f"cards {mode} {scheme} stopped: {str(error).splitlines()[0]}"
                    )
        for mode in modes:
            for scheme in ("light", "dark"):
                try:
                    people(mode, scheme)
                except Exception as error:
                    report.expect(
                        False, f"people {mode} {scheme} stopped: {str(error).splitlines()[0]}"
                    )
        for mode in modes:
            for scheme in ("light", "dark"):
                try:
                    inspector_keeps(mode, scheme)
                except Exception as error:
                    report.expect(
                        False,
                        f"inspector_keeps {mode} {scheme} stopped: {str(error).splitlines()[0]}",
                    )
        for mode in modes:
            for scheme in ("light", "dark"):
                try:
                    kinds_like_table(mode, scheme)
                except Exception as error:
                    report.expect(
                        False,
                        f"kinds_like_table {mode} {scheme} stopped: {str(error).splitlines()[0]}",
                    )
        for mode in modes:
            for scheme in ("light", "dark"):
                try:
                    tour(mode, scheme)
                except Exception as error:
                    report.expect(
                        False, f"tour {mode} {scheme} stopped: {str(error).splitlines()[0]}"
                    )
        for extra in (
            other_panel_stays,
            live_event,
            personal,
            row_without_column,
            escalate,
            heuristic,
            secret_by_name,
            mapped,
        ):
            try:
                extra()
            except Exception as error:
                report.expect(False, f"{extra.__name__} stopped: {str(error).splitlines()[0]}")
        try:
            two_tabs()
        except Exception as error:
            report.expect(False, f"two_tabs stopped: {str(error).splitlines()[0]}")
        try:
            backoff()
        except Exception as error:
            report.expect(False, f"backoff stopped: {str(error).splitlines()[0]}")
        for extra in (junk, signed_out):
            try:
                extra()
            except Exception as error:
                report.expect(False, f"{extra.__name__} stopped: {str(error).splitlines()[0]}")
        browser.close()
    return report.problems


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("url", nargs="?", default="")
    parser.add_argument("--home", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=Path("ui-check-out"))
    parser.add_argument("--modes", default=",".join(MODES))
    parser.add_argument("--only", default="", choices=("", "tour"), help="run one scenario only")
    parser.add_argument("--chromium", default=os.environ.get("KDX_CHROMIUM", "/usr/bin/chromium"))
    args = parser.parse_args(argv)
    modes = [mode.strip() for mode in args.modes.split(",") if mode.strip()]
    if not modes or any(mode not in MODES for mode in modes):
        print(f"[!] --modes takes {', '.join(MODES)}", file=sys.stderr)
        return 2
    if not Path(args.chromium).exists():
        print(f"[!] no browser at {args.chromium}", file=sys.stderr)
        return 2
    temp, daemon, home, url = None, None, args.home, args.url
    try:
        if not url:
            temp = Path(tempfile.mkdtemp(prefix="kdx-ui-check-"))
            home = temp
            daemon, url = start_daemon(temp)
            if not wait_for(url, 90):
                print(f"[!] the daemon did not start; see {temp / 'daemon.log'}", file=sys.stderr)
                return 2
        problems = run(url, home, args.out, args.chromium, modes, args.only)
    finally:
        if daemon is not None:
            os.killpg(daemon.pid, signal.SIGTERM)
            try:
                daemon.wait(timeout=30)
            except subprocess.TimeoutExpired:  # a daemon that ignores SIGTERM is stopped for good
                os.killpg(daemon.pid, signal.SIGKILL)
                daemon.wait(timeout=10)
        if temp is not None:
            shutil.rmtree(temp, ignore_errors=True)
    print(f"[{'✓' if not problems else '✗'}] {len(problems)} problem(s); screenshots in {args.out}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
