"""Web console: the daemon serves a browser GUI that drives the same core the CLI does.

The GUI is a thin client like every other: it reads '/api/v1/status', runs module
commands through '/api/v1/rpc', and asks for reload or shutdown on the core's own
routes. This module only ships the page and the read-only helpers the page needs - the
command catalog (built from the declarative CLI contract, so new commands appear as forms),
the log tail, the configuration and a live feed of bus events - plus 'kdx ui' to open it.

The page's files carry no secret and are served without a token; every call that reads state
or acts presents the shared token or the session cookie that a sign-in link or a password gives.
"""

from __future__ import annotations

import contextlib
import json
import queue
import sys
import threading
import time
import webbrowser
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from ...cli.config_edit import apply_edits, schema_view
from ...cli.render import dump_json, print_key_values, print_section, print_table, tr, write_line
from ...cli.ui_test import run_gui_tests
from ...config.editor import ConfigEditError
from ...config.layered import is_secret_key, redact_for_display
from ...config.schema import ConfigField, ConfigKind, ConfigSchema
from ...constants import TAG_ERROR, TAG_NOTE, TAG_OK, ExitCode
from ...events.bus import Event
from ...kernel.audit import read_audit, shown_to
from ...kernel.cli_contract import CliArgument, CliCommand, CliRequest, CliSurface
from ...kernel.context import CoreContext
from ...kernel.contract import Module
from ...kernel.i18n import I18n
from ...kernel.ipc import (
    DISCOVERY_NAME,
    IpcDiscovery,
    IpcRequest,
    IpcRoute,
    IpcStaticMount,
    IpcStream,
)
from ...kernel.proxy_advice import proxy_checks
from ...kernel.ui_manifest import build_manifest
from ...kernel.ui_prefs import PrefsError, PrefsStore
from ...kernel.ui_theme import (
    DEFAULT_THEME,
    ThemeError,
    ThemeStore,
    check_theme,
    complete,
    css_text,
    parse_theme,
)
from ...kernel.ui_tiers import probe_environment
from ...kernel.users import current_caller, role_rank
from ...logging.engine import tail_lines
from . import technical_fields, theme_choices, users_screen
from .addresses import reachable_for
from .caller_rules import prefs_user, refuse_over_rpc
from .describe import describe_argument
from .first_account import SetupCode, sign_in_commands
from .login_cli import UI_PREFIX, announce_link, daemon_link, local_link
from .login_link import LoginCodes
from .page_i18n import WEB_DOMAIN, WEB_LOCALES_DIR, accept_language, page_locale, page_messages
from .password_login import SignInLimiter, sign_in_routes
from .personal_commands import PREFS_ARGS, personal_commands
from .tier_commands import tier_commands
from .token_session import token_routes

CATALOG_PATH = "/api/v1/ui/catalog"
LOGS_PATH = "/api/v1/ui/logs"
CONFIG_PATH = "/api/v1/ui/config"
CONFIG_SCHEMA_PATH = "/api/v1/ui/config/schema"
CONFIG_EDIT_PATH = "/api/v1/ui/config/edit"
EVENTS_PATH = "/api/v1/ui/events"
AUDIT_PATH = "/api/v1/ui/audit"
I18N_PATH = "/api/v1/ui/i18n"
MANIFEST_PATH = "/api/v1/ui/manifest"
PREFS_PATH = "/api/v1/ui/prefs"
THEME_PATH = "/api/v1/ui/theme"
SYSTEM_THEME = "system"
SHELL_PAGE = "shell.html"
FRONTENDS = {"shell": SHELL_PAGE, "console": SHELL_PAGE}  # since 0.9.0 both: the shell
EVENT_QUEUE_SIZE = 500
KEEPALIVE_SECONDS = 15.0
STATIC_DIR = Path(__file__).resolve().parent / "static"
DEFAULT_LOG_LINES = 200
MAX_LOG_LINES = 5000
READY_WAIT_SECONDS = 30.0
READY_POLL_SECONDS = 0.1

BrowserOpener = Callable[[str], Any]


class WebConsoleModule(Module):
    """Publishes the browser console on the control plane and the 'kdx ui' launcher."""

    name = "web_console"
    description = "Browser GUI on the control plane: status, module commands, logs, config."
    version = "0.1.0"

    def __init__(self) -> None:
        super().__init__()
        self.opener: BrowserOpener | None = None
        self._prefs_store: PrefsStore | None = None
        self._closing = threading.Event()
        self._feeds: set[queue.Queue[Event | None]] = set()
        self._feeds_lock = threading.Lock()
        self.login_codes, self.sign_limiter = LoginCodes(), SignInLimiter()  # in memory
        self.setup_code = SetupCode()

    def init(self, context: CoreContext) -> None:
        """Register the page's own message domain with the language service."""
        super().init(context)
        self.sign_limiter.clear()
        self.setup_code.watch(context, self.sign_limiter.refusals.close)  # last 429 summary
        context.i18n.register(WEB_DOMAIN, WEB_LOCALES_DIR)

    def diagnostics(self) -> tuple[Any, ...]:
        """Warn in 'kdx doctor' when every visitor would share the proxy's address."""
        return proxy_checks(self.context.config if self.context else None, self.name)

    def start(self) -> None:
        """Open the event feeds for business."""
        self._closing.clear()
        super().start()

    def stop(self) -> None:
        """End every open event feed, so no browser holds a server thread past shutdown."""
        self._closing.set()
        self.setup_code.close()
        with self._feeds_lock:
            feeds = list(self._feeds)
        for feed in feeds:
            with contextlib.suppress(queue.Full):
                feed.put_nowait(None)
        super().stop()

    def config_schema(self) -> ConfigSchema:
        """Declare the one scoped key this module reads."""
        return ConfigSchema(
            module=self.name,
            fields=(
                ConfigField(
                    "open_browser",
                    kind=ConfigKind.BOOL,
                    default=True,
                    description="Whether 'kdx ui' opens a browser or only prints the URL.",
                ),
                ConfigField(
                    "frontend",
                    kind=ConfigKind.STR,
                    default="shell",
                    choices=tuple(FRONTENDS),
                    description="Kept for older configs: since 0.9.0 both values serve the "
                    "one shell, which holds everything the classic console did.",
                ),
            ),
        )

    def static_dirs(self) -> tuple[IpcStaticMount, ...]:
        """Serve the page's files; they hold no secret, so they need no token."""
        page = FRONTENDS.get(self.config.get_str("frontend", "shell"), SHELL_PAGE)
        return (
            IpcStaticMount(
                route_prefix=UI_PREFIX, directory=STATIC_DIR, auth=False, index_names=(page,)
            ),
        )

    def ipc_routes(self) -> tuple[IpcRoute, ...]:
        """Answer the page's reads: the command catalog, the log tail, the config."""
        return (
            IpcRoute(
                path=CATALOG_PATH,
                handler=self._catalog_route,
                module=self.name,
                summary="every module command with its declared arguments",
            ),
            IpcRoute(
                path=LOGS_PATH,
                handler=self._logs_route,
                module=self.name,
                summary="the last lines of the chassis log file",
            ),
            IpcRoute(
                path=CONFIG_PATH,
                handler=self._config_route,
                module=self.name,
                summary="resolved configuration with provenance, secrets masked",
            ),
            IpcRoute(
                path=CONFIG_SCHEMA_PATH,
                handler=self._config_schema_route,
                module=self.name,
                summary="declared settings with value and layer ('?module=NAME', '?group=...')",
            ),
            IpcRoute(
                path=CONFIG_EDIT_PATH,
                handler=self._config_edit_route,
                methods=("POST",),
                module=self.name,
                role="admin",
                summary="set or unset keys of the local layer, then reload: {set: {}, unset: []}",
            ),
            IpcRoute(
                path=I18N_PATH,
                handler=self._i18n_route,
                module=self.name,
                auth=False,  # the sign-in page needs its words too
                summary="the page's messages ('?locale=de'; else core.locale or the browser's)",
            ),
            IpcRoute(
                path=MANIFEST_PATH,
                handler=self._manifest_route,
                module=self.name,
                role="viewer",
                summary="the GUI every loaded module declares ('?locale=de')",
            ),
            IpcRoute(
                path=PREFS_PATH,
                handler=self._prefs_route,
                methods=("GET", "PUT", "PATCH", "DELETE"),
                module=self.name,
                role="viewer",
                summary="the caller's own GUI preferences: read, replace, merge, reset",
            ),
            *self._account_routes(),
            IpcRoute(
                path=THEME_PATH,
                handler=self._theme_route,
                module=self.name,
                role="viewer",
                summary="the active theme for the caller with its tokens and CSS, and the "
                "themes to choose from ('?name=light' previews one)",
            ),
            IpcRoute(
                path=AUDIT_PATH,
                handler=self._audit_route,
                module=self.name,
                summary="the newest audit records; admin only",
            ),
            IpcRoute(
                path=EVENTS_PATH,
                handler=self._events_route,
                module=self.name,
                summary="live bus events as server-sent events",
                content_type="text/event-stream",
            ),
        )

    def _account_routes(self) -> tuple[IpcRoute, ...]:
        codes, limiter, setup = self.login_codes, self.sign_limiter, self.setup_code
        return (
            *token_routes(self.name, self.require_context),
            *sign_in_routes(self.name, self.require_context, codes, limiter, setup),
            *users_screen.users_routes(self.name, self.require_context),
        )

    def register_cli(self, surface: CliSurface) -> None:
        """Contribute 'kdx ui' to the root surface."""
        surface.add_command(
            CliCommand(
                name="ui",
                help="Open the browser console (starts the daemon when none is running).",
                module_name=self.name,
                handler=self._ui_command,
                show_in_wizard=False,
                args=(
                    CliArgument(
                        ("--no-browser",),
                        dest="no_browser",
                        action="store_true",
                        help="Print the console URL instead of opening a browser.",
                    ),
                    CliArgument(
                        ("--shell",),
                        dest="shell",
                        action="store_true",
                        help="Open the one-window shell, whatever frontend is set.",
                    ),
                    CliArgument(
                        ("--console",),
                        dest="console",
                        action="store_true",
                        help="Same as --shell (one shell since 0.9.0).",
                    ),
                ),
                subcommands=(
                    CliCommand(
                        name="manifest",
                        help="Print the GUI every loaded module declares (what the browser gets).",
                        module_name=self.name,
                        handler=self._manifest_command,
                        show_in_wizard=False,
                        args=PREFS_ARGS[:1],
                    ),
                    *tier_commands(self.name, self._test_command),
                    *sign_in_commands(self.name),
                    users_screen.users_command(self.name),
                    CliCommand(
                        name="prefs",
                        help="Show, change or reset the remembered GUI choices.",
                        module_name=self.name,
                        show_in_wizard=False,
                        subcommands=(
                            CliCommand(
                                name="show",
                                help="Show the stored GUI preferences.",
                                module_name=self.name,
                                handler=self._prefs_show,
                                show_in_wizard=False,
                                args=PREFS_ARGS,
                            ),
                            CliCommand(
                                name="patch",
                                help="Merge a JSON object into the preferences "
                                "(a null value deletes that key).",
                                module_name=self.name,
                                handler=self._prefs_patch,
                                show_in_wizard=False,
                                args=(
                                    CliArgument(
                                        ("changes",),
                                        metavar="JSON",
                                        help='e.g. \'{"defaults": {"job_queue.submit":'
                                        '{"kind": "demo"}}}\'.',
                                    ),
                                    *PREFS_ARGS,
                                ),
                            ),
                            CliCommand(
                                name="reset",
                                help="Forget the remembered choices (defaults stay unless named).",
                                module_name=self.name,
                                handler=self._prefs_reset,
                                show_in_wizard=False,
                                args=(
                                    CliArgument(
                                        ("sections",),
                                        metavar="SECTION",
                                        nargs="*",
                                        help="nav, panels, buttons, values, defaults, "
                                        "settings, layout; none means all but "
                                        "defaults.",
                                    ),
                                    *PREFS_ARGS,
                                ),
                            ),
                        ),
                    ),
                    *personal_commands(self.name, lambda: self.prefs, prefs_user),
                    CliCommand(
                        name="theme",
                        help="List, show, choose or check themes (CSS tokens every console reads).",
                        module_name=self.name,
                        show_in_wizard=False,
                        subcommands=(
                            CliCommand(
                                name="list",
                                help="List the available themes and where each comes from.",
                                module_name=self.name,
                                handler=self._theme_list,
                                show_in_wizard=False,
                                args=PREFS_ARGS,
                            ),
                            CliCommand(
                                name="show",
                                help="Show a theme's tokens (default: the active one) or its "
                                "CSS with --css.",
                                module_name=self.name,
                                handler=self._theme_show,
                                show_in_wizard=False,
                                args=(
                                    CliArgument(
                                        ("name",),
                                        metavar="NAME",
                                        nargs="?",
                                        help="Theme name [the active theme].",
                                    ),
                                    CliArgument(
                                        ("--css",),
                                        dest="css",
                                        action="store_true",
                                        help="Print the :root rule instead.",
                                    ),
                                    *PREFS_ARGS,
                                ),
                            ),
                            CliCommand(
                                name="set",
                                help="Choose the active theme ('system' follows the "
                                "operating system).",
                                module_name=self.name,
                                handler=self._theme_set,
                                show_in_wizard=False,
                                args=(
                                    CliArgument(
                                        ("name",),
                                        metavar="NAME",
                                        help="Theme name, see 'kdx ui theme list'.",
                                    ),
                                    *PREFS_ARGS,
                                ),
                            ),
                            CliCommand(
                                name="check",
                                help="Check the contrast of a theme or of a theme file "
                                "(--level AAA for the 7:1 bar).",
                                module_name=self.name,
                                handler=self._theme_check,
                                show_in_wizard=False,
                                args=(
                                    CliArgument(
                                        ("target",),
                                        metavar="NAME_OR_FILE",
                                        help="A theme name or a .css/.json file.",
                                    ),
                                    CliArgument(
                                        ("--level",),
                                        dest="level",
                                        choices=("AA", "AAA"),
                                        default="AA",
                                        help="AA is 4.5:1 [default], AAA is 7:1.",
                                    ),
                                    CliArgument(
                                        ("--json",),
                                        dest="as_json",
                                        action="store_true",
                                        help="Emit JSON.",
                                    ),
                                ),
                            ),
                        ),
                    ),
                ),
            )
        )

    def _manifest_command(self, request: CliRequest) -> int:
        manifest = self.manifest()  # the language is the chassis' own: kdx --locale de ...
        if request.flag("as_json"):
            dump_json(manifest)
            return int(ExitCode.SUCCESS)
        for entry in manifest["modules"]:
            print_section(f"{entry['title']} ({entry['module']})")
            print_table(
                [
                    [p["id"], p["type"], p["title"], p.get("source") or p.get("command") or ""]
                    for p in entry["panels"]
                ],
                headers=("panel", "type", "title", "source / command"),
            )
        for issue in manifest["issues"]:
            where = issue["module"] + (f".{issue['panel']}" if issue.get("panel") else "")
            write_line(f"{TAG_ERROR} {where}: {issue['message']}")
        if not manifest["modules"]:
            write_line(f"{TAG_NOTE} no loaded module declares a [ui] table")
        return int(ExitCode.SUCCESS)

    def _test_command(self, request: CliRequest) -> int:
        path_text = str(request.option("path") or "").strip()
        root = Path(path_text).expanduser() if path_text else Path(request.context.paths.root)
        report = run_gui_tests(
            root,
            manifest=self.manifest(),
            environment=probe_environment(),
            headed=request.flag("headed"),
            install=request.flag("install"),
            pm=str(request.option("pm") or "").strip().lower(),
        )
        if request.flag("as_json"):
            dump_json(report.as_dict())
        else:
            for step in report.steps:
                tag = {"passed": TAG_OK, "failed": TAG_ERROR}.get(step.status, TAG_NOTE)
                took = f" ({step.seconds:.1f}s)" if step.seconds else ""
                write_line(f"{tag} {step.name}: {step.status}{took} {step.detail}".rstrip())
                if step.output:
                    for line in step.output.splitlines():
                        write_line(f"    {line}")
        return int(ExitCode.SUCCESS if report.ok else ExitCode.ERROR)

    def _prefs_emit(self, request: CliRequest, prefs: dict[str, Any]) -> int:
        if request.flag("as_json"):
            dump_json(prefs)
            return int(ExitCode.SUCCESS)
        for section in ("nav", "panels", "buttons", "values", "defaults", "settings", "layout"):
            value = prefs[section]
            write_line(f"{section}: " + (json.dumps(value, ensure_ascii=False) if value else "-"))
        return int(ExitCode.SUCCESS)

    def _prefs_show(self, request: CliRequest) -> int:
        return self._prefs_emit(request, self.prefs.load(prefs_user(request)))

    def _prefs_patch(self, request: CliRequest) -> int:
        try:
            changes = json.loads(str(request.option("changes") or ""))
            prefs = self.prefs.patch(prefs_user(request), changes)
        except (ValueError, PrefsError) as exc:
            write_line(f"{TAG_ERROR} {exc}")
            return int(ExitCode.USAGE_ERROR)
        return self._prefs_emit(request, prefs)

    def _prefs_reset(self, request: CliRequest) -> int:
        sections = tuple(str(s) for s in (request.option("sections") or ()))
        try:
            prefs = self.prefs.reset(prefs_user(request), sections)
        except PrefsError as exc:
            write_line(f"{TAG_ERROR} {exc}")
            return int(ExitCode.USAGE_ERROR)
        return self._prefs_emit(request, prefs)

    # -- themes ----------------------------------------------------------------------

    @property
    def themes(self) -> ThemeStore:
        """Return the theme finder: built in, ``<root>/themes/`` and the person's folder."""
        paths = self.require_context().paths
        return ThemeStore(Path(paths.root) / "themes", Path(paths.durable_dir) / "ui" / "themes")

    def theme_payload(self, user: str | None, name: str | None = None) -> dict[str, Any]:
        """Return the theme for *user* (or the previewed *name*) with every choice."""
        available, problems = self.themes.themes()
        chosen = name or self.prefs.load(user)["settings"].get("theme") or SYSTEM_THEME
        following = chosen == SYSTEM_THEME
        if following:
            theme = available[DEFAULT_THEME]
        elif chosen in available:
            theme = available[chosen]
        else:
            problems.append(f"theme {chosen!r} not found; using {DEFAULT_THEME}")
            chosen, theme = DEFAULT_THEME, available[DEFAULT_THEME]
        choices = theme_choices.choices(available)
        choices.append({"name": SYSTEM_THEME, "source": "builtin", "high_contrast": False})
        return {
            "active": chosen,
            "tokens": theme.tokens,
            "css": css_text(theme),
            "system": {"dark": DEFAULT_THEME, "light": "light"} if following else None,
            "themes": choices,
            "problems": problems,
        }

    def _theme_route(self, request: IpcRequest) -> Any:
        caller = request.caller or current_caller()
        user = caller.name if caller is not None else None
        return self.theme_payload(user, request.query.get("name", [""])[0] or None)

    def _theme_list(self, request: CliRequest) -> int:
        payload = self.theme_payload(prefs_user(request))
        if request.flag("as_json"):
            dump_json(
                {
                    "active": payload["active"],
                    "themes": payload["themes"],
                    "problems": payload["problems"],
                }
            )
            return int(ExitCode.SUCCESS)
        rows = [
            ("*" if t["name"] == payload["active"] else "", t["name"], t["source"])
            for t in payload["themes"]
        ]
        print_table(rows, ("", "Theme", "From"))
        for problem in payload["problems"]:
            write_line(f"{TAG_ERROR} {problem}")
        return int(ExitCode.SUCCESS)

    def _theme_show(self, request: CliRequest) -> int:
        payload = self.theme_payload(prefs_user(request), request.option("name"))
        if request.flag("css"):
            write_line(payload["css"].rstrip("\n"))
        elif request.flag("as_json"):
            dump_json(payload)
        else:
            print_section(payload["active"])
            print_key_values(list(payload["tokens"].items()))
        return int(ExitCode.SUCCESS)

    def _theme_set(self, request: CliRequest) -> int:
        name = str(request.option("name"))
        if name != SYSTEM_THEME:
            try:
                self.themes.get(name)
            except ThemeError as exc:
                write_line(f"{TAG_ERROR} {exc}")
                return int(ExitCode.USAGE_ERROR)
        self.prefs.patch(prefs_user(request), {"settings": {"theme": name}})
        if request.flag("as_json"):
            dump_json({"active": name})
        else:
            write_line(f"{TAG_OK} " + tr("theme: {name}", name=name))
        return int(ExitCode.SUCCESS)

    def _theme_check(self, request: CliRequest) -> int:
        target = str(request.option("target"))
        level = str(request.option("level", "AA"))
        try:
            path = Path(target)
            if path.suffix in (".css", ".json") and path.is_file():
                tokens = complete(
                    parse_theme(path.read_text(encoding="utf-8"), path.suffix, path.name)
                )
            else:
                tokens = self.themes.get(target).tokens
            rows = check_theme(tokens, level)
        except (OSError, ThemeError) as exc:
            write_line(f"{TAG_ERROR} {exc}")
            return int(ExitCode.USAGE_ERROR)
        failed = [row for row in rows if not row["ok"]]
        if request.flag("as_json"):
            dump_json({"target": target, "level": level, "ok": not failed, "pairs": rows})
        else:
            print_table(
                [
                    (r["pair"], f"{r['ratio']}", f"{r['need']}", "ok" if r["ok"] else "FAIL")
                    for r in rows
                ],
                headers=("Pair", "Ratio", "Need", ""),
            )
            ok = tr("every pair meets {level}", level=level)
            bad = tr("{n} pair(s) below {level}", n=len(failed), level=level)
            write_line(f"{TAG_ERROR} {bad}" if failed else f"{TAG_OK} {ok}")
        return int(ExitCode.SUCCESS if not failed else ExitCode.ERROR)

    def catalog(self) -> dict[str, Any]:
        """Return every runnable module command with the arguments it declares."""
        registry = self.context.registry if self.context is not None else None
        commands: list[dict[str, Any]] = []

        def visit(
            command: CliCommand, path: str, remote: bool, danger: bool, role: str, top: str
        ) -> None:
            remote = remote and command.remote
            danger = danger or command.danger
            own = command.role or ("admin" if command.danger else "operator")
            role = max(role, own, key=role_rank)
            if command.handler is not None and command.show_in_wizard:
                commands.append(
                    {
                        "path": path,
                        "help": command.help,
                        "module": command.module_name or top,
                        "remote": remote,
                        "danger": danger,
                        "role": role,
                        "args": [describe_argument(argument) for argument in command.args],
                    }
                )
            for child in command.subcommands:
                visit(child, f"{path} {child.name}", remote, danger, role, top)

        for top in registry.commands() if registry is not None else []:
            visit(top, top.name, True, False, "operator", top.module_name or top.name)
        return {"commands": commands}

    def _catalog_route(self, request: IpcRequest) -> dict[str, Any]:
        return self.catalog()

    # -- manifest and preferences ----------------------------------------------------

    def manifest(self, locale: str | None = None, accept: str = "") -> dict[str, Any]:
        """Return the GUI every active module declares, in the page's language."""
        context = self.require_context()
        view = I18n(page_locale(context, locale, accept))
        for domain, directory in context.i18n.domains().items():
            view.register(domain, directory)
        declarations: list[tuple[str, Any]] = []
        failures: list[dict[str, str]] = []
        registry = context.registry
        for record in registry.active() if registry is not None else []:
            declared = record.spec.metadata.get("ui")
            if declared is None:
                # a module may satisfy the structural ModuleProtocol without subclassing Module
                spec_hook = getattr(record.module, "ui_spec", None)
                if spec_hook is None:
                    continue
                try:
                    declared = spec_hook()
                except Exception as exc:  # a module's bug must not take the GUI down
                    failures.append(
                        {"module": record.spec.name, "message": f"ui_spec() raised: {exc}"}
                    )
                    continue
            declarations.append((record.spec.name, declared))
        known = {entry["path"] for entry in self.catalog()["commands"]}
        manifest = build_manifest(
            declarations,
            known_commands=known,
            translate=lambda message, domain: view.translate(message, domain=domain),
            locale=view.locale,
            messages=view.messages,
        )
        manifest["issues"].extend(failures)
        return technical_fields.annotate(manifest, self.config)

    def _manifest_route(self, request: IpcRequest) -> dict[str, Any]:
        requested = request.query.get("locale", [""])[0]
        caller = request.caller or current_caller()
        manifest = self.manifest(requested or None, accept_language(request))
        return users_screen.visible_to(manifest, caller.role if caller else None)

    @property
    def prefs(self) -> PrefsStore:
        """Return the preference store under ``data/ui/`` (one instance, so one shared lock)."""
        directory = self.require_context().paths.durable_dir / "ui"
        store = self._prefs_store
        if store is None or store.directory != directory:
            store = self._prefs_store = PrefsStore(directory, lambda: self.themes.themes()[0])
        return store

    def _prefs_route(self, request: IpcRequest) -> Any:
        """Read, replace, merge or reset the caller's own preferences."""
        caller = request.caller or current_caller()
        user = caller.name if caller is not None else None
        store = self.prefs
        try:
            if request.method == "GET":
                return store.load(user)
            if request.method == "PUT":
                return store.replace(user, request.payload)
            if request.method == "PATCH":
                return store.patch(user, request.payload)
            sections = request.query.get("section", [])
            return store.reset(user, tuple(sections))
        except PrefsError as exc:
            return 400, {"error": str(exc)}

    def i18n_payload(self, locale: str | None = None, accept: str = "") -> dict[str, Any]:
        """Return the page's messages; see :func:`.page_i18n.page_messages`."""
        return page_messages(self.require_context(), locale, accept)

    def _i18n_route(self, request: IpcRequest) -> dict[str, Any]:
        requested = request.query.get("locale", [""])[0]
        return self.i18n_payload(requested or None, accept_language(request))

    def _logs_route(self, request: IpcRequest) -> dict[str, Any]:
        """Return the newest log lines; '?lines=N' picks how many."""
        try:
            count = int(request.query.get("lines", [DEFAULT_LOG_LINES])[0])
        except (TypeError, ValueError):
            count = DEFAULT_LOG_LINES
        count = max(1, min(MAX_LOG_LINES, count))
        log_file = self.context.logs.log_file if self.context is not None else None
        if log_file is None:
            return {"file": None, "lines": [], "note": "file logging is disabled"}
        return {"file": str(log_file), "lines": tail_lines(Path(log_file), count)}

    def _config_route(self, request: IpcRequest) -> dict[str, Any]:
        """Return every resolved key with its layer; a secret is never sent in clear."""
        config = self.context.config if self.context is not None else None
        entries = config.entries() if config is not None else []
        return {
            "entries": [
                {
                    "key": entry.key,
                    "value": redact_for_display(entry.key, entry.value),
                    "source": entry.source.label(),
                    "secret": is_secret_key(entry.key),
                }
                for entry in entries
            ]
        }

    def _config_schema_route(self, request: IpcRequest) -> Any:
        """Return the declared settings with value and layer, so a form can be typed."""
        chassis = self.context.chassis if self.context is not None else None
        if chassis is None:
            return {"keys": []}
        module = request.query.get("module", [""])[0]
        group = request.query.get("group", [""])[0]
        return {"keys": schema_view(chassis, module=module, group=group)}

    def _config_edit_route(self, request: IpcRequest) -> Any:
        """Apply a validated change to the local layer and reload; admin only, audited."""
        chassis = self.context.chassis if self.context is not None else None
        body = request.payload
        if chassis is None or not isinstance(body, dict):
            return 400, {"error": "expected a JSON object {set: {...}, unset: [...]}"}
        sets, unsets = body.get("set") or {}, body.get("unset") or []
        if not isinstance(sets, dict) or not isinstance(unsets, list):
            return 400, {"error": "'set' must be an object and 'unset' a list of keys"}
        try:
            return apply_edits(
                chassis,
                sets={str(key): value for key, value in sets.items()},
                unsets=[str(key) for key in unsets],
                module=str(body.get("module") or ""),
                reload=True,
                caller=request.caller or current_caller(),
            )
        except ConfigEditError as exc:
            return 400, {"error": str(exc), "key": exc.key, "hint": exc.hint}

    def _audit_route(self, request: IpcRequest) -> Any:
        """Return the newest audit records to an admin; who did what is not for everyone."""
        caller = current_caller()
        if caller is not None and not caller.allows("admin"):
            return 403, {
                "error": f"the audit log needs the admin role; {caller.name} is {caller.role}"
            }
        try:
            limit = int(request.query.get("lines", [DEFAULT_LOG_LINES])[0])
        except (TypeError, ValueError):
            limit = DEFAULT_LOG_LINES
        chassis = self.context.chassis if self.context is not None else None
        audit = getattr(chassis, "audit", None)
        if audit is None:
            return {"entries": []}
        return {"entries": read_audit(audit.path, limit=max(1, min(MAX_LOG_LINES, limit)))}

    def _events_route(self, request: IpcRequest) -> IpcStream:
        """Stream every bus event to one browser until it leaves or the chassis stops."""
        return IpcStream(self.event_feed(who=request.caller))

    def event_feed(self, keepalive: float = KEEPALIVE_SECONDS, who: Any = None) -> Iterator[bytes]:
        """Yield SSE frames (one per event, a comment while idle) as *who* may see them.

        The bus calls the subscriber on the publishing thread, so it only drops the
        event into this feed's bounded queue; a browser that reads too slowly loses
        events instead of slowing the module that published them.
        """
        feed: queue.Queue[Event | None] = queue.Queue(maxsize=EVENT_QUEUE_SIZE)

        def deliver(event: Event) -> None:
            with contextlib.suppress(queue.Full):
                feed.put_nowait(event)

        subscription = self.bus.subscribe("*", deliver, name="web_console.feed")
        with self._feeds_lock:
            self._feeds.add(feed)
        try:
            yield b"retry: 3000\n: connected\n\n"
            while not self._closing.is_set():
                try:
                    event = feed.get(timeout=keepalive)
                except queue.Empty:
                    yield b": keepalive\n\n"
                    continue
                if event is None:
                    return
                frame = {
                    "name": event.name,
                    "source": event.source,
                    "at": round(event.at, 3),
                    "sequence": event.sequence,
                    "payload": shown_to(who, event.payload),
                }
                yield f"data: {json.dumps(frame, default=str)}\n\n".encode()
        finally:
            subscription.unsubscribe(self.bus)
            with self._feeds_lock:
                self._feeds.discard(feed)

    def _ui_command(self, request: CliRequest) -> int:
        """Open the console of the live daemon, or boot one here and open it once ready."""
        refuse_over_rpc(request)
        context = request.context
        open_browser = self.config.get_bool("open_browser", True) and not request.flag("no_browser")
        page = SHELL_PAGE if request.flag("shell") or request.flag("console") else ""
        discovery = IpcDiscovery.load(context.paths.state_dir / DISCOVERY_NAME)
        if discovery is not None and discovery.is_process_alive():
            self._announce(*daemon_link(discovery, page), open_browser, discovery, page)
            return 0
        chassis = request.options.get("chassis") or context.chassis
        if chassis is None:
            write_line(f"{TAG_ERROR} no daemon is running and this command has no chassis")
            write_line(f"{TAG_NOTE} start one with 'kdx run', then run 'kdx ui' again")
            return 1
        if not context.config.get_bool("core.ipc.enabled", True):
            write_line(f"{TAG_ERROR} the control plane is disabled (core.ipc.enabled: false)")
            return 1
        threading.Thread(
            target=self._announce_when_ready,
            args=(chassis, open_browser, page),
            name="kdx-ui-announce",
            daemon=True,
        ).start()
        chassis.ensure_initialized()
        chassis.start(ipc=True)
        try:
            chassis.run_forever()
        except KeyboardInterrupt:  # pragma: no cover - handled by the signal path
            chassis.signals.request_shutdown()
        return int(chassis.shutdown())

    def _announce_when_ready(self, chassis: Any, open_browser: bool, page: str = "") -> None:
        """Wait for the control plane this process is starting, then announce it."""
        deadline = time.monotonic() + READY_WAIT_SECONDS
        while time.monotonic() < deadline:
            server = getattr(chassis, "ipc", None)
            discovery = getattr(server, "discovery", None) if server is not None else None
            if discovery is not None and getattr(server, "running", False):
                self._announce(*local_link(self, discovery, page), open_browser, discovery, page)
                return
            if getattr(getattr(chassis, "state", None), "value", "") == "stopped":
                return
            time.sleep(READY_POLL_SECONDS)
        self.logger.warning("web console never saw the control plane come up")

    def _announce(self, url: str, refusal: str, open_browser: bool, found: Any, page: str) -> None:
        """Print where the console lives and, unless told not to, open it (a one-time link)."""
        opened = bool(open_browser and (self.opener or webbrowser.open)(url))
        announce_link(url, refusal, opened, reachable_for(self.require_context(), found, page))
        if opened:
            write_line(f"{TAG_OK} opened the web console in your browser")
        sys.stdout.flush()


MODULE = WebConsoleModule()
