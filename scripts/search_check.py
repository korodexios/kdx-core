#!/usr/bin/env python3
"""Look something up in a "search" panel: the console and, when built, a page of the project.

    uv run --no-project --with playwright python scripts/search_check.py [--out DIR]
        [--app DIST] [--chromium PATH]

A temporary project has a module with five pages of text. The script asks on a desk (1440 px, dark)
and on a phone (390 px, light). It checks that:

  - before a question the screen says what to do, and a question without a result says so;
  - results come while a person writes, titles first, and show the passage with the words marked;
    case and accents do not matter;
  - a result opens beside the list, is in the address, and the question stays;
  - a link opens its page before anything was asked, with its name and not its id;
  - a heading that repeats the name of the page is not shown twice;
  - nothing is wider than the window, on a phone every button is at least 44 px high.

--app checks the screen as a page of the project draws it: DIST is the folder a vue or react
template was built into. Screenshots go to --out [search-check-out]; look at them.
Exit codes: 0 clean, 1 problems, 2 setup error.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pages_check import Handbook, check

PANEL = """
[[ui.panels]]
id = "find"
type = "search"
title = "Find"
source = "/api/v1/desk/find"
detail = { source = "/api/v1/desk/page?id={id}" }
empty = "Write what you look for"
"""
MODULE = '''"""Texts to look in."""
from pathlib import Path

from kdx_core.kernel.contract import Module
from kdx_core.kernel.ipc import IpcRoute, IpcStaticMount
from kdx_core.kernel.ui_reader import document
from kdx_core.kernel.ui_search import find_in

LONG = "Nothing else is written here, so read on. " * 12
PAGES = [
    {"id": "beds", "title": "Beds", "text": LONG + "Tomatoes in the **Skleník** want water. " + LONG},
    {"id": "skl", "title": "Skleník", "text": "Glass, wood and one door.", "by": "ana"},
    {"id": "pumps", "title": "Pumps", "text": "Three of them, in the cellar."},
    {"id": "tools", "title": "Tools", "text": "A spade and two rakes."},
    {"id": "key", "title": "The key", "text": "It hangs by the door of the skleník."},
]


class Desk(Module):
    name = "desk"
    description = "Texts to look in."
    version = "0.1.0"

    def static_dirs(self):
        dist = Path(__file__).parent / "dist"
        return (IpcStaticMount("/app", directory=dist),) if dist.is_dir() else ()

    def ipc_routes(self):
        return tuple(
            IpcRoute(path=f"/api/v1/desk/{name}", handler=call, module="desk")
            for name, call in (("find", self.find), ("page", self.page))
        )

    def find(self, request):
        return find_in(str(request.argument("q") or ""), PAGES)

    def page(self, request):
        page = next(row for row in PAGES if row["id"] == str(request.argument("id")))
        return document(f"# {page['title']}\\n\\n{page['text']}", title=page["title"])


MODULE = Desk()
'''
OPENED = "(title) => document.querySelector('.reader-page h2')?.textContent === title"


def asking(screen: Handbook) -> None:
    page = screen.page
    page.goto(f"{screen.base}#/desk/find")
    page.wait_for_selector(".reader-find input")
    page.locator(".reader-empty", has_text="Write what you look for").wait_for(timeout=8000)
    screen.shape("nothing-asked")
    page.locator(".reader-find input").press_sequentially("sklenik", delay=30)
    page.locator("mark").first.wait_for(timeout=8000)
    screen.expect(screen.rows() == ["Skleník", "Beds", "The key"], f"titles first {screen.rows()}")
    marks = page.locator("mark").all_inner_texts()
    screen.expect(marks == ["Skleník", "Skleník", "skleník"], f"the words are marked {marks}")
    note = page.locator(".reader-note", has_text="Tomatoes").inner_text()
    screen.expect(note.startswith("…") and len(note) < 200, f"the passage around it ({note})")
    screen.shape("results")
    page.fill(".reader-find input", "sklenik nowhere")
    page.locator(".reader-empty", has_text="Nothing in the list matches").wait_for(timeout=8000)
    screen.expect(True, "no result is said in words")
    page.fill(".reader-find input", "SKLENÍK")
    page.locator(".reader-row", has_text="Beds").click()
    page.wait_for_function(OPENED, arg="Beds")
    page.wait_for_selector(".reader-page .md p")
    screen.expect(screen.hash() == "#/desk/find/beds", f"its address ({screen.hash()})")
    screen.expect(page.locator(".reader-page .md h3").count() == 0, "its name stands there once")
    screen.shape("opened")
    screen.to_list()
    asked = page.locator(".reader-find input").input_value()
    screen.expect(asked == "SKLENÍK" and len(screen.rows()) == 3, f"the question stays ({asked})")


def linked(screen: Handbook) -> None:
    page = screen.page
    page.goto(f"{screen.base}#/desk/find/pumps")
    page.reload()
    page.wait_for_selector(".reader-page .md p")
    title = screen.title()
    screen.expect(title == "Pumps", f"a link opens its page by its name ({title})")
    text = page.locator(".reader-page .md").inner_text()
    screen.expect("in the cellar" in text, "with its text")
    screen.picture("linked")


def main(argv: list[str]) -> int:
    return check(argv, __doc__ or "", "search", PANEL, MODULE, (asking, linked))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
