"""The themes of the console and of the project's own page: routes and ``kdx ui theme``.

Whose theme it is: the person's own choice (``kdx ui theme set``) wins. A person who chose
nothing, or ``system``, gets the project's pair - ``modules.web_console.theme`` on a dark
system, ``theme_light`` on a light one - and so does a page nobody is signed in to.

``GET /api/v1/ui/theme.css`` is that theme as a stylesheet any page of the daemon links, before
and after signing in. It holds tokens and nothing else: no theme name, no list, no path, no
problem, because it answers without a token. ``GET /api/v1/ui/ui.css`` beside it holds the ready
parts (buttons, chips, cards, rows, bars, fields) that use those tokens; it is the same for all.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

from ...cli.render import (
    dump_json,
    ntr,
    print_key_values,
    print_section,
    print_table,
    tr,
    write_line,
)
from ...config.schema import ConfigField, ConfigKind
from ...constants import TAG_ERROR, TAG_NOTE, TAG_OK, ExitCode
from ...kernel.cli_contract import CliArgument, CliCommand, CliRequest
from ...kernel.ipc import IpcRequest, IpcResponse, IpcRoute
from ...kernel.ui_page_colors import page_colors, page_shapes
from ...kernel.ui_theme import (
    DEFAULT_LIGHT,
    DEFAULT_THEME,
    Theme,
    ThemeError,
    check_theme,
    complete,
    css_text,
    luminance,
    parse_theme,
    root_rule,
)
from ...kernel.users import current_caller
from .caller_rules import prefs_user, project_file
from .page_scripts import page_scripts
from .personal_commands import PREFS_ARGS
from .theme_choices import choices

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .module import WebConsoleModule

THEME_PATH: Final[str] = "/api/v1/ui/theme"
THEME_CSS_PATH: Final[str] = "/api/v1/ui/theme.css"
PARTS_CSS_PATH: Final[str] = "/api/v1/ui/ui.css"
PARTS_FILE: Final[Path] = Path(__file__).with_name("static") / "ui.css"
SYSTEM_THEME: Final[str] = "system"
_ACCENT: Final[re.Pattern[str]] = re.compile(r"^#[0-9a-fA-F]{6}$")
_CSS_HEADERS: Final[tuple[tuple[str, str], ...]] = (
    ("Cache-Control", "private, no-cache"),
    ("Vary", "Cookie, X-Kdx-Token, Authorization"),
)

THEME_FIELDS: Final[tuple[ConfigField, ...]] = (
    ConfigField(
        "theme",
        kind=ConfigKind.STR,
        default=DEFAULT_THEME,
        live=True,
        description="The theme of everyone who chose none, on a dark system and where the "
        "system does not say (a built-in one or a file of themes/).",
    ),
    ConfigField(
        "theme_light",
        kind=ConfigKind.STR,
        default=DEFAULT_LIGHT,
        live=True,
        description="The same on a light system.",
    ),
)


class ThemeDesk:
    """Answers which theme a person sees, for the routes and for the terminal."""

    def __init__(self, module: WebConsoleModule) -> None:
        self._module = module

    def _defaults(self, available: dict[str, Theme], problems: list[str]) -> tuple[str, str]:
        """Return the project's (dark, light) theme names; an unknown one is reported."""
        names: list[str] = []
        for key, fallback in (("theme", DEFAULT_THEME), ("theme_light", DEFAULT_LIGHT)):
            name = str(self._module.config.get(key, fallback) or fallback).strip().lower()
            if name not in available:
                problems.append(f"modules.web_console.{key}: no theme {name!r}; using {fallback}")
                name = fallback
            names.append(name)
        return names[0], names[1]

    def _settings(self, user: str | None) -> dict[str, Any]:
        return dict(self._module.prefs.load(user)["settings"])

    def payload(self, user: str | None, name: str | None = None) -> dict[str, Any]:
        """Return the theme for *user* (or the previewed *name*) with every choice."""
        available, problems = self._module.themes.themes()
        dark, light = self._defaults(available, problems)
        chosen = name or self._settings(user).get("theme") or SYSTEM_THEME
        following = chosen == SYSTEM_THEME
        if not following and chosen not in available:
            problems.append(f"theme {chosen!r} not found; using {dark}")
            chosen = dark
        theme = available[dark if following else chosen]
        listed = choices(available)
        listed.append({"name": SYSTEM_THEME, "source": "builtin", "high_contrast": False})
        return {
            "active": chosen,
            "tokens": theme.tokens,
            "css": css_text(theme),
            "system": {"dark": dark, "light": light} if following else None,
            "themes": listed,
            "problems": problems,
        }

    def stylesheet(self, user: str | None) -> str:
        """Return the theme of *user* (None: of nobody yet) as CSS, for both systems if needed."""
        available, unsaid = self._module.themes.themes()
        dark, light = self._defaults(available, unsaid)
        settings = self._settings(user) if user is not None else {}
        chosen = str(settings.get("theme") or SYSTEM_THEME)
        look = _accent(settings.get("accent"))
        if chosen in available:
            return root_rule({**available[chosen].tokens, **look})
        text = root_rule({**available[dark].tokens, **look})
        if light != dark:
            other = root_rule({**available[light].tokens, **look}, "  ")
            text += f"@media (prefers-color-scheme: light) {{\n{other}}}\n"
        return text

    # -- routes ----------------------------------------------------------------------

    def routes(self) -> tuple[IpcRoute, ...]:
        """Return the theme as JSON, and the stylesheets any page links, signed in or not."""
        return (
            IpcRoute(
                path=THEME_PATH,
                handler=self._serve,
                module=self._module.name,
                role="viewer",
                summary="the active theme for the caller with its tokens and CSS, and the "
                "themes to choose from ('?name=light' previews one)",
            ),
            IpcRoute(
                path=THEME_CSS_PATH,
                handler=self._serve_css,
                module=self._module.name,
                auth=False,
                content_type="text/css; charset=utf-8",
                summary="the same theme as a stylesheet a page links; no token needed",
            ),
            IpcRoute(
                path=PARTS_CSS_PATH,
                handler=_serve_parts,
                module=self._module.name,
                auth=False,
                content_type="text/css; charset=utf-8",
                summary="ready parts in that look (.kdx-btn, .kdx-card ...); no token needed",
            ),
            *page_scripts(self._module.name),
        )

    def _serve(self, request: IpcRequest) -> Any:
        caller = request.caller or current_caller()
        user = caller.name if caller is not None else None
        return self.payload(user, request.query.get("name", [""])[0] or None)

    def _serve_css(self, request: IpcRequest) -> IpcResponse:
        user = request.caller.name if request.caller is not None else None
        body = self.stylesheet(user).encode()
        return IpcResponse(body, "text/css; charset=utf-8", headers=_CSS_HEADERS)

    # -- commands --------------------------------------------------------------------

    def command(self) -> CliCommand:
        """Return the 'kdx ui theme' group."""
        return CliCommand(
            name="theme",
            help="List, show, choose or check themes (CSS tokens every console reads).",
            module_name=self._module.name,
            show_in_wizard=False,
            subcommands=(
                self._sub("list", "List the available themes and where each comes from.", ()),
                self._sub(
                    "show",
                    "Show a theme's tokens (default: the active one) or its CSS with --css.",
                    (NAME_OR_ACTIVE, CSS_ARG),
                ),
                self._sub(
                    "set",
                    "Choose the active theme ('system' follows the operating system).",
                    (NAME_ARG,),
                ),
                CliCommand(
                    name="check",
                    help="Check the contrast of a theme or of a theme file (--level AAA for the "
                    "7:1 bar), or list the colours, corners and fonts a page writes by hand "
                    "(--page).",
                    module_name=self._module.name,
                    handler=self._check,
                    show_in_wizard=False,
                    args=CHECK_ARGS,
                ),
            ),
        )

    def _sub(self, name: str, text: str, args: tuple[CliArgument, ...]) -> CliCommand:
        handler = {"list": self._list, "show": self._show, "set": self._set}[name]
        return CliCommand(
            name=name,
            help=text,
            module_name=self._module.name,
            handler=handler,
            show_in_wizard=False,
            args=(*args, *PREFS_ARGS),
        )

    def _list(self, request: CliRequest) -> int:
        payload = self.payload(prefs_user(request))
        pair = payload["system"] or {}
        if request.flag("as_json"):
            dump_json({key: payload[key] for key in ("active", "system", "themes", "problems")})
            return int(ExitCode.SUCCESS)
        rows = [
            (
                "*" if t["name"] == payload["active"] else "",
                t["name"],
                t["source"],
                ", ".join(tr(side) for side in ("dark", "light") if pair.get(side) == t["name"]),
            )
            for t in payload["themes"]
        ]
        print_table(rows, ("", "Theme", "From", "System"))
        for problem in payload["problems"]:
            write_line(f"{TAG_ERROR} {problem}")
        return int(ExitCode.SUCCESS)

    def _show(self, request: CliRequest) -> int:
        name = request.option("name")
        if name and name != SYSTEM_THEME:
            try:
                self._module.themes.get(str(name))
            except ThemeError as exc:
                write_line(f"{TAG_ERROR} {exc}")
                return int(ExitCode.USAGE_ERROR)
        payload = self.payload(prefs_user(request), name)
        if request.flag("css"):
            write_line(payload["css"].rstrip("\n"))
        elif request.flag("as_json"):
            dump_json(payload)
        else:
            print_section(payload["active"])
            print_key_values(list(payload["tokens"].items()))
        return int(ExitCode.SUCCESS)

    def _set(self, request: CliRequest) -> int:
        name = str(request.option("name"))
        if name != SYSTEM_THEME:
            try:
                self._module.themes.get(name)
            except ThemeError as exc:
                write_line(f"{TAG_ERROR} {exc}")
                return int(ExitCode.USAGE_ERROR)
        self._module.prefs.patch(prefs_user(request), {"settings": {"theme": name}})
        if request.flag("as_json"):
            dump_json({"active": name})
        else:
            write_line(f"{TAG_OK} " + tr("theme: {name}", name=name))
        return int(ExitCode.SUCCESS)

    def _check(self, request: CliRequest) -> int:
        target, page = str(request.option("target") or ""), str(request.option("page") or "")
        try:
            if page:
                return _check_page(request, project_file(request, Path(page).expanduser()))
            if not target:
                raise ThemeError("name a theme or a theme file, or a page with --page PATH")
            return self._check_theme(request, target)
        except (OSError, ThemeError) as exc:
            write_line(f"{TAG_ERROR} {exc}")
            return int(ExitCode.USAGE_ERROR)

    def _check_theme(self, request: CliRequest, target: str) -> int:
        level, path = str(request.option("level", "AA")), Path(target)
        if path.suffix in (".css", ".json"):
            path = project_file(request, path)
            tokens = complete(parse_theme(path.read_text("utf-8"), path.suffix, path.name))
        else:
            tokens = self._module.themes.get(target).tokens
        rows = check_theme(tokens, level)
        failed = [row for row in rows if not row["ok"]]
        if request.flag("as_json"):
            dump_json({"target": target, "level": level, "ok": not failed, "pairs": rows})
        else:
            table = [
                (r["pair"], f"{r['ratio']}", f"{r['need']}", "ok" if r["ok"] else "FAIL")
                for r in rows
            ]
            print_table(table, headers=("Pair", "Ratio", "Need", ""))
            ok = tr("every pair meets {level}", level=level)
            bad = ntr(
                "{count} pair below {level}",
                "{count} pairs below {level}",
                len(failed),
                level=level,
            )
            write_line(f"{TAG_ERROR} {bad}" if failed else f"{TAG_OK} {ok}")
        return int(ExitCode.SUCCESS if not failed else ExitCode.ERROR)


def _serve_parts(_request: IpcRequest) -> IpcResponse:
    headers = (("Cache-Control", "no-cache"),)
    return IpcResponse(PARTS_FILE.read_bytes(), "text/css; charset=utf-8", headers=headers)


def _accent(value: Any) -> dict[str, str]:
    """Return the tokens of the person's own accent colour ('kdx ui look'), {} without one."""
    if not isinstance(value, str) or not _ACCENT.match(value):
        return {}
    ink = "#17161c" if luminance(value) > 0.18 else "#ffffff"
    return {"accent": value.lower(), "on-accent": ink}


def _check_page(request: CliRequest, page: Path) -> int:
    """List what *page* writes by hand; it is advice, so the exit code stays 0."""
    colors, shapes = page_colors(page), page_shapes(page)
    if request.flag("as_json"):
        found = [item.as_dict() for item in colors], [item.as_dict() for item in shapes]
        dump_json({"page": str(page), "colors": found[0], "shapes": found[1]})
        return int(ExitCode.SUCCESS)
    if not colors and not shapes:
        write_line(
            f"{TAG_OK} " + tr("every colour, corner and font of this page follows the theme")
        )
        return int(ExitCode.SUCCESS)
    words = {"corner": tr("corner"), "text size": tr("text size"), "font": tr("font")}
    rows = [(item.file, item.line, tr("colour"), item.color) for item in colors]
    rows += [(item.file, item.line, words[item.kind], item.value) for item in shapes]
    table = [(file, str(line), kind, value) for file, line, kind, value in sorted(rows)]
    print_table(table, ("File", "Line", "", ""))
    note = ntr(
        "{count} value written by hand stays the same in every theme; use var(--kdx-...)",
        "{count} values written by hand stay the same in every theme; use var(--kdx-...)",
        len(rows),
    )
    write_line(f"{TAG_NOTE} {note}")
    return int(ExitCode.SUCCESS)


NAME_ARG = CliArgument(("name",), metavar="NAME", help="Theme name, see 'kdx ui theme list'.")
NAME_OR_ACTIVE = CliArgument(
    ("name",), metavar="NAME", nargs="?", help="Theme name [the active theme]."
)
CSS_ARG = CliArgument(
    ("--css",), dest="css", action="store_true", help="Print the :root rule instead."
)
CHECK_ARGS = (
    CliArgument(
        ("target",), metavar="NAME_OR_FILE", nargs="?", help="A theme name or a .css/.json file."
    ),
    CliArgument(
        ("--page",),
        dest="page",
        metavar="PATH",
        help="A page's file or folder: list its colours, corners and fonts outside a :root "
        "fallback.",
    ),
    CliArgument(
        ("--level",),
        dest="level",
        choices=("AA", "AAA"),
        default="AA",
        help="AA is 4.5:1 [default], AAA is 7:1.",
    ),
    CliArgument(("--json",), dest="as_json", action="store_true", help="Emit JSON."),
)
