"""Walk sign-in, the console, every theme and a full-screen page in a real browser.

    uv run --no-project --with playwright python scripts/ui_access_check.py PROJECT --out DIR

PROJECT is a throw-away project made by ``kdx init NAME --ui vue|react`` with its page built
(``web/dist``). The script adds two made-up people (an admin and a viewer), runs the daemon with
the console on a port of its own, looks as each of them on a phone, a tablet and a desktop, and
leaves screenshots in DIR. Exit code 1 when an expectation fails.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ui_check import MODES, REPO, Report, free_port, wait_for

PASSWORD = "correct-horse-battery-9"
PEOPLE = {"alma": "admin", "vera": "viewer"}
THEMES = ("graphite", "light", "amber", "amber-light", "contrast", "system")
WIDER = "document.documentElement.scrollWidth > document.documentElement.clientWidth + 1"
FILLED = """() => {
  const frame = document.querySelector('.surface.filled iframe.embed');
  const area = document.querySelector('.surface.filled');
  if (!frame || !area) return 'no full-screen page';
  const f = frame.getBoundingClientRect(), a = area.getBoundingClientRect();
  if (Math.abs(f.left - a.left) > 1 || Math.abs(f.right - a.right) > 1) return 'not the full width';
  if (Math.abs(f.bottom - a.bottom) > 1) return `ends ${a.bottom - f.bottom}px above the edge`;
  if (f.height < 0.65 * a.height) return `only ${f.height} of ${a.height}px high`;
  return area.scrollHeight > area.clientHeight + 1 ? 'a second scroll bar' : '';
}"""


def command(home: Path, *args: str, stdin: str = "") -> None:
    kdx = [str(REPO / ".venv/bin/kdx"), "--home", str(home), "--no-log-file", "-y"]
    subprocess.run([*kdx, *args], input=stdin, text=True, check=True, capture_output=True)


def start(home: Path, console_role: str) -> tuple[subprocess.Popen[bytes], str, str]:
    """Return the daemon, the console's address and the application's."""
    console, application = free_port(), free_port()
    kdx = [str(REPO / ".venv/bin/kdx"), "--home", str(home), "--no-log-file", "-y"]
    kdx += ["run", "--ipc-port", str(application)]
    settings = {"KDX_CORE__UI__PORT": str(console), "KDX_CORE__UI__CONSOLE_ROLE": console_role}
    quiet = subprocess.DEVNULL
    daemon = subprocess.Popen(kdx, stdout=quiet, stderr=quiet, env={**os.environ, **settings})
    urls = (f"http://127.0.0.1:{console}", f"http://127.0.0.1:{application}")
    if not wait_for(urls[0] + "/health", 30):
        daemon.kill()
        raise SystemExit("the daemon did not start")
    return daemon, *urls


class Walk:
    """One person on one kind of screen."""

    def __init__(self, page: Any, report: Report, where: str, out: Path) -> None:
        self.page, self.report, self.where, self.out = page, report, where, out

    def expect(self, ok: bool, what: str) -> None:
        self.report.expect(ok, f"{self.where}: {what}")

    def shot(self, name: str) -> None:
        self.expect(not self.page.evaluate(WIDER), f"{name}: nothing scrolls sideways")
        self.page.screenshot(path=str(self.out / f"{self.where.replace(' ', '-')}-{name}.png"))

    def sign_in_console(self, url: str, name: str) -> None:
        page = self.page
        page.goto(url + "/ui/")
        page.wait_for_selector("#signin-form", state="visible")
        self.shot("1-console-sign-in")
        page.fill("#signin-form input[autocomplete=username]", name)
        page.fill("#signin-form input[type=password]", PASSWORD)
        page.click("#signin-form button[type=submit]")

    def sign_in_page(self, url: str, name: str) -> None:
        page = self.page
        page.goto(url + "/")
        page.wait_for_selector("form.password", state="visible")
        self.expect(page.url.startswith(url + "/app/"), "/ leads to the application")
        self.shot("2-application-sign-in")
        page.fill("form.password input[autocomplete=username]", name)
        page.fill("form.password input[type=password]", PASSWORD)
        page.click("form.password button[type=submit]")
        page.wait_for_selector('[data-area="home"]')

    def console(self, url: str) -> None:
        page = self.page
        page.wait_for_selector("#ribbon .ribbon-item", state="visible")
        page.goto(url + "/ui/#/web_app/page")
        page.wait_for_selector(".surface.filled iframe.embed")
        page.wait_for_timeout(900)
        if page.locator(".tour").count():
            page.keyboard.press("Escape")
        problem = page.evaluate(FILLED)
        self.expect(not problem, f"the page fills the main area {problem}")
        inside = page.frame_locator("iframe.embed")
        inside.locator('[data-area="home"]').wait_for()
        self.expect(inside.locator("iframe").count() == 0, "the page does not frame itself")
        self.expect(not inside.locator(".statusbar").is_visible(), "framed, no second status bar")
        self.shot("3-full-screen")
        page.set_viewport_size({"width": page.viewport_size["width"], "height": 600})
        page.wait_for_timeout(200)
        problem = page.evaluate(FILLED)
        self.expect(not problem, f"it follows the window's size {problem}")
        with page.context.expect_page() as opened:
            page.click('a.pin[target="_blank"]')
        own = opened.value
        own.wait_for_selector('[data-area="home"]')
        self.expect(own.url.split("#")[0].endswith("/app/"), "Open on its own: a tab with the page, signed in")
        self.expect(own.locator(".statusbar").count() == 1, "on its own it has its status bar")
        own.close()

    def closed(self, url: str) -> None:
        page = self.page
        page.wait_for_selector('[data-area="home"]')
        self.expect(page.url.startswith(url + "/app/"), "signing in leads to the application")
        self.shot("3-application-below-the-role")
        page.goto(url + "/ui/")
        page.wait_for_selector("#gate-closed", state="visible")
        self.shot("3-console-closed")
        self.expect(page.locator("#ribbon .ribbon-item").count() == 0, "no console menu is drawn")

    def steps(self, urls: tuple[str, str], person: str, open_console: bool) -> None:
        page, mode = self.page, dict(self.page.viewport_size)
        self.sign_in_page(urls[1], person)
        answer = page.context.request.get(urls[1] + "/ui/")
        self.expect(answer.status == 404, "no console on the main port")
        page.context.clear_cookies()
        self.sign_in_console(urls[0], person)
        if not open_console and PEOPLE[person] != "admin":
            self.closed(urls[0])
            return
        self.console(urls[0])
        if open_console:
            page.set_viewport_size(mode)
            self.themes(urls[0], urls[1] + "/app/", person, THEMES)

    def themes(self, console: str, application: str, person: str, names: tuple[str, ...]) -> None:
        page = self.page
        self.sign_in_page(application.removesuffix("/app/"), person)  # each port keeps its cookie
        for name in names:
            for part, url in (("console", console + "/ui/#/home"), ("application", application)):
                page.goto("about:blank")
                page.goto(url)
                page.wait_for_selector(
                    "#ribbon .ribbon-item, [data-area=home]"
                )
                page.evaluate(
                    "name => fetch('/api/v1/ui/prefs', {method: 'PATCH', credentials: 'same-origin',"
                    " headers: {'Content-Type': 'application/json'},"
                    " body: JSON.stringify({settings: {theme: name, tour: 'done'}})}).then((r) => r.status)",
                    name,
                )
                page.reload()
                page.wait_for_timeout(900)
                if page.locator(".tour").count():
                    page.keyboard.press("Escape")
                self.shot(f"4-theme-{name}-{part}")


def walk(mode: str, person: str, open_console: bool, urls: tuple[str, str], out: Path) -> Any:
    from playwright.sync_api import sync_playwright

    report = Report()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path="/usr/bin/chromium", args=["--no-sandbox"])
        context = browser.new_context(**MODES[mode], color_scheme="dark")
        page = context.new_page()
        page.set_default_timeout(10000)
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        gate = "open" if open_console else "admins"
        one = Walk(page, report, f"{gate} {mode} {person}", out)
        try:
            one.steps(urls, person, open_console)
        except Exception as exc:  # a step that never came is a finding, not a crash
            page.screenshot(path=str(out / f"FAILED-{gate}-{mode}-{person}.png"))
            one.expect(False, f"{page.url}: {str(exc).splitlines()[0]}")
        one.expect(not errors, f"no script error {errors}")
        browser.close()
    return report.problems


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("project", type=Path)
    parser.add_argument("--out", type=Path, default=Path("ui-access-out"))
    options = parser.parse_args(argv)
    options.out.mkdir(parents=True, exist_ok=True)
    home = options.project.resolve()
    for name, role in PEOPLE.items():
        listed = subprocess.run(
            [str(REPO / ".venv/bin/kdx"), "--home", str(home), "users", "list", "--json"],
            capture_output=True,
            text=True,
        ).stdout
        if f'"{name}"' not in listed:
            command(home, "users", "add", name, "--role", role)
            command(home, "users", "passwd", name, "--password-stdin", stdin=PASSWORD + "\n")
    problems: list[str] = []
    for gate in ("viewer", "admin"):
        daemon, *urls = start(home, gate)
        try:
            with ProcessPoolExecutor(max_workers=2) as pool:
                jobs = [
                    pool.submit(walk, mode, person, gate == "viewer", tuple(urls), options.out)
                    for mode in MODES
                    for person in PEOPLE
                ]
                for job in jobs:
                    problems += job.result()
        finally:
            daemon.terminate()
            daemon.wait(20)
    print(json.dumps({"problems": problems}, indent=2))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
