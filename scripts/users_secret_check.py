#!/usr/bin/env python3
"""Fill the Commands form of 'ui users add' in a headless browser and look for the password.

    uv run --no-project --with playwright python scripts/users_secret_check.py [--out DIR]
        [--chromium PATH]

The script makes a temporary project, starts its daemon (as signin_check.py does), signs in
with a one-time link, opens Commands > ui users add, types a password into the generic form
and presses Run and "Add to Home as a button". The password must then be in no file of the
project (preferences included), not in the preview, the run card, the address or the
browser's storage, and the new person must be able to sign in with it. A 390 px screenshot
goes to --out [users-secret-out]; look at it. Exit codes: 0 clean, 1 problems, 2 setup error.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import sys
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from signin_check import link_code, start_daemon, wait_for

SECRET = "tangerine-mountain-91"
FIELD = '[id="f-ui.users.add-{}"]'


def run(url: str, home: Path, out: Path, chromium: str) -> list[str]:
    from playwright.sync_api import sync_playwright

    problems: list[str] = []

    def expect(ok: bool, what: str) -> None:
        print(f"[{'✓' if ok else '✗'}] {what}", flush=True)
        if not ok:
            problems.append(what)

    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chromium, args=["--no-sandbox"])
        context = browser.new_context(
            viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True
        )
        page = context.new_page()
        page.set_default_timeout(10000)
        page.on("pageerror", lambda error: expect(False, f"script error: {error}"))
        page.goto(url)
        page.wait_for_selector("#signin-form, #token-gate", state="attached")
        page.evaluate(f"location.hash = '#login={link_code(home)}'")
        page.click("[data-tour-skip]")  # the first-run tour opens a moment after the start
        page.click('[data-area="commands"]')
        page.fill("input.side-filter", "ui users add")
        page.click('[data-panel="ui.users.add"]')
        password = page.locator(FIELD.format("password"))
        password.wait_for(state="visible")
        expect(password.get_attribute("type") == "password", "the password field is masked")
        page.fill(FIELD.format("name"), "carl")
        password.fill(SECRET)
        shown = page.locator(".preview").inner_text()
        expect(SECRET not in shown and "--password" not in shown, "not in the preview")
        page.screenshot(path=str(out / "form-narrow.png"))
        page.click('button:has-text("Add to Home as a button")')
        page.get_by_role("button", name="Save", exact=True).click()  # the Home button's label
        page.wait_for_timeout(500)
        page.click('form button[type="submit"]:has-text("Run")')
        page.wait_for_selector(".runs >> text=added", timeout=15000)
        card = page.locator(".runs").inner_text()
        expect(SECRET not in card, "not in the run card")
        expect(password.input_value() == "", "the field is cleared after Run")
        page.screenshot(path=str(out / "after-run-narrow.png"))
        expect(SECRET not in page.url, "not in the address")
        stored = page.evaluate("JSON.stringify([localStorage, sessionStorage])")
        expect(SECRET not in stored, "not in the browser's storage")
        expect(SECRET not in page.content(), "not in the page")
        browser.close()
    found = [
        p for p in home.rglob("*") if p.is_file() and SECRET in p.read_text("utf-8", "replace")
    ]
    expect(not found, f"in no file of the project {[str(f) for f in found]}")
    prefs = [p for p in (home / "data").rglob("*.json") if "ui" in p.parts]
    expect(bool(prefs), "a preferences file was written (the check looked at it)")
    request = urllib.request.Request(
        url.split("/ui/")[0] + "/api/v1/ui/password-login",
        data=json.dumps({"name": "carl", "password": SECRET}).encode(),
        headers={"Content-Type": "application/json"},
    )
    expect(urllib.request.urlopen(request).status == 200, "carl signs in with that password")
    return problems


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--out", type=Path, default=Path("users-secret-out"))
    parser.add_argument("--chromium", default=os.environ.get("KDX_CHROMIUM", "/usr/bin/chromium"))
    args = parser.parse_args(argv)
    if not Path(args.chromium).exists():
        print(f"[!] no browser at {args.chromium}", file=sys.stderr)
        return 2
    temp = Path(tempfile.mkdtemp(prefix="kdx-secret-"))
    daemon, url = start_daemon(temp)
    try:
        if not wait_for(url, 90):
            print(f"[!] the daemon did not start; see {temp / 'daemon.log'}", file=sys.stderr)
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
