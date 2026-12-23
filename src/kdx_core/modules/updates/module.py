"""Ask now and then for the application's newest version, and say when it is newer.

Off until ``modules.updates.source`` is set. The module only looks and tells: in 'kdx doctor', in
an area of the console, and as the event ``updates.available``. It never downloads or replaces
anything; ``modules.updates.command`` names the application's own command that does.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from ... import jsonio
from ...cli.render import dump_json, print_key_values, tr, write_line
from ...config.schema import ConfigField, ConfigKind, ConfigSchema
from ...constants import PACKAGE_NAME, TAG_ERROR, TAG_NOTE, TAG_OK, ExitCode
from ...fsio import atomic_write_text
from ...kernel.cli_contract import CliArgument, CliCommand, CliRequest, CliSurface
from ...kernel.contract import Module
from ...kernel.diagnostics import DiagnosticCheck, DiagnosticSeverity
from ...kernel.i18n import N_
from ...kernel.ipc import IpcRequest, IpcRoute
from ...kernel.project import PROJECT_VERSION_KEY, project_identity
from ...kernel.ui_overview import event, overview
from ...kernel.version_match import version_satisfies
from ...validate import parse_duration
from ...version import parse_version
from .source import SourceError, address_of, read_newest

UPDATES_PATH = "/api/v1/updates"
COUNTS_PATH = "/api/v1/updates/counts"
SCREEN_PATH = "/api/v1/updates/screen"
AVAILABLE = "updates.available"
STATE_NAME = "last.json"
DEFAULT_EVERY = "1d"
NO_VERSION = N_("this application states no version, so none can be newer")
SET_VERSION = "kdx config set core.project.version 1.0.0"
SET_SOURCE = "kdx config set modules.updates.source owner/name"
TICK = 3600.0
"""How often the clock looks whether a check is due; a failed one is tried again then."""
FIRST = 60.0
_JSON = CliArgument(("--json",), dest="as_json", action="store_true", help="Emit JSON.")


def _own_version(config: Any, root: Path) -> str:
    """Return the version the application states or is installed as, '' when it has none.

    The core's own number, which stands in elsewhere, says nothing about the application.
    """
    stated = str(config.get(PROJECT_VERSION_KEY) or "").strip()
    if not stated and config.get("core.distribution") == PACKAGE_NAME:
        return ""
    version = project_identity(config, root).version
    try:
        parse_version(version)
    except ValueError:
        return ""
    return version


def _actions_panel(command: str) -> dict[str, Any]:
    """Return the buttons: ask now and, when the application has a *command* for it, update."""
    buttons: list[dict[str, Any]] = [
        {"id": "check", "label": N_("Check now"), "command": "updates check"}
    ]
    if command:
        buttons.append(
            {"id": "update", "label": N_("Update now"), "command": command, "danger": True}
        )
    return {"id": "actions", "type": "actions", "title": N_("Actions"), "buttons": buttons}


class UpdatesModule(Module):
    """Compares the project's version with the newest one its source names."""

    name = "updates"
    description = "Says when a newer version of the application exists."
    version = "0.1.0"

    def config_schema(self) -> ConfigSchema:
        """Declare the keys this module reads."""
        text = ConfigKind.STR
        return ConfigSchema(
            module=self.name,
            fields=(
                ConfigField(
                    "source",
                    kind=text,
                    default="",
                    description="Where the newest version is read: a GitHub repository "
                    "(owner/name), or an address that answers {version, notes}.",
                ),
                ConfigField(
                    "every",
                    kind=text,
                    default=DEFAULT_EVERY,
                    description="How often to ask, such as 1d or 12h; off: only on request.",
                ),
                ConfigField(
                    "command",
                    kind=text,
                    default="",
                    description="The application's own command that updates it, such as update.",
                ),
                ConfigField(
                    "token",
                    kind=text,
                    default="",
                    secret=True,
                    description="Token that reads a private GitHub repository.",
                ),
            ),
        )

    # -- what is known ----------------------------------------------------------------

    def _text(self, key: str) -> str:
        return self.config.get_str(key, "").strip() if self.context is not None else ""

    def _state_file(self) -> Path:
        return Path(self.require_context().module_dir(self.name)) / STATE_NAME

    def _last(self) -> dict[str, Any]:
        """Return the last answer kept; an unreadable or foreign one counts as none."""
        try:
            data = jsonio.load_path(self._state_file())
        except (OSError, ValueError):
            return {}
        source = self._text("source")
        return data if isinstance(data, dict) and data.get("source") == source else {}

    def view(self) -> dict[str, Any]:
        """Return what the console, the terminal and an agent are told."""
        context, last = self.require_context(), self._last()
        installed = _own_version(context.config, Path(context.paths.root))
        newest = str(last.get("version") or "")
        return {
            "installed": installed,
            "newest": newest,
            "available": bool(newest and installed) and version_satisfies(newest, f">{installed}"),
            "notes": str(last.get("notes") or ""),
            "checked_at": float(last.get("checked_at") or 0.0),
            "command": self._text("command"),
        }

    # -- asking -----------------------------------------------------------------------

    def _every(self) -> float:
        """Return the seconds between two checks; 0 for never."""
        written = self.config.get_str("every", DEFAULT_EVERY).strip().lower()
        if written in ("off", "false", "0", ""):  # YAML reads a bare off as false
            return 0.0
        return max(TICK, parse_duration(written))

    def check(self) -> dict[str, Any]:
        """Ask the source now and keep the answer; SourceError when it gives none."""
        source, last = self._text("source"), self._last()
        found = read_newest(source, self._text("token"))
        told = str(last.get("told") or "")
        kept = {
            "source": source,
            "version": found.version,
            "notes": found.notes,
            "checked_at": round(time.time(), 3),
            "told": told,
        }
        self._keep(kept)
        view = self.view()
        if view["available"] and told != found.version:
            self.bus.publish(AVAILABLE, dict(view), source=self.name)
            self._keep({**kept, "told": found.version})
        return view

    def _keep(self, state: dict[str, Any]) -> None:
        path = self._state_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(path, jsonio.dumps(state) + "\n")

    def check_when_due(self) -> None:
        """Run a check the clock owes; without an answer say so in the log and try next time."""
        due = float(self._last().get("checked_at") or 0.0) + self._every()
        if time.time() < due:
            return
        try:
            self.check()
        except SourceError as exc:
            self.logger.info("no answer about a newer version", reason=str(exc))

    def start(self) -> None:
        """Put the check on the clock when a source is set and the pace is not off."""
        if not self._text("source") or self._wrong():
            return
        if self._every():
            self.require_context().schedule(
                TICK,
                self.check_when_due,
                name="updates",
                module=self.name,
                first_delay=FIRST,
                jitter=0.2,
            )

    # -- telling ----------------------------------------------------------------------

    def _wrong(self) -> str:
        """Return what is wrong with the settings, or ''."""
        try:
            address_of(self._text("source"))
            self._every()
        except ValueError as exc:
            return str(exc)
        return ""

    def diagnostics(self) -> tuple[DiagnosticCheck, ...]:
        """Note a newer version, and warn about settings that can never find one."""
        if not self._text("source"):
            return ()
        view = self.view()
        problem, hint = self._wrong(), SET_SOURCE
        if not problem and not view["installed"]:
            problem, hint = tr(NO_VERSION), SET_VERSION
        if problem:
            return (
                DiagnosticCheck(
                    name="updates",
                    message=problem,
                    severity=DiagnosticSeverity.WARNING,
                    hint=hint,
                    module=self.name,
                ),
            )
        if not view["available"]:
            return ()
        command, notes = view["command"], view["notes"]
        return (
            DiagnosticCheck(
                name="updates",
                message=f"version {view['newest']} is available, this is {view['installed']}",
                severity=DiagnosticSeverity.INFO,
                hint=f"kdx {command}" if command else notes,
                module=self.name,
            ),
        )

    def screen(self) -> dict[str, Any]:
        """Return the answer of the area's screen: one sentence, and what the newest one brings."""
        view, say = self.view(), self.require_context().translate
        # release notes come from outside: one plain line each, however they are written
        lines = ("".join(filter(str.isprintable, line)) for line in view["notes"].splitlines())
        notes = [event(line.strip()[:160]) for line in lines if line.strip()]
        fields = {"newest": view["newest"], "installed": view["installed"]}
        if not view["installed"]:
            sentence, state = say(NO_VERSION), "warning"
        elif view["available"]:
            told = N_("Version {newest} is available, this is {installed}")
            sentence, state = say(told, **fields), "waiting"
        elif view["newest"]:
            sentence, state = say(N_("Version {installed} is the newest"), **fields), "ok"
        else:
            sentence, state = say(N_("The source was not asked yet")), "ok"
        return overview(sentence, state=state, events=notes, at=view["checked_at"] or None)

    def ui_spec(self) -> Any:
        """Give the console an area once a source is set: the card, the versions, the button."""
        if not self._text("source"):
            return None
        panels: list[dict[str, Any]] = [
            {
                "id": "version",
                "type": "overview",
                "title": N_("Version"),
                "source": SCREEN_PATH,
                "refresh": 60,
                "terminal": "kdx updates show",
            }
        ]
        panels.append(_actions_panel(self._text("command")))
        return {
            "title": N_("Updates"),
            "i18n": "kdx",
            "icon": "bell",
            "help": N_("Whether a newer version of this application exists."),
            "position": "bottom",
            "order": 45,
            "counts": COUNTS_PATH,
            "cards": [
                {
                    "id": "newest",
                    "label": N_("Newer version available"),
                    "source": COUNTS_PATH,
                    "path": "waiting",
                    "states": {">0": "waiting"},
                    "opens": "version",
                }
            ],
            "panels": panels,
        }

    def ipc_routes(self) -> tuple[IpcRoute, ...]:
        """Answer the console: what is known, and the count for the area's bubble."""

        def counts(_request: IpcRequest) -> dict[str, int]:
            return {"waiting": 1 if self.view()["available"] else 0}

        return (
            IpcRoute(
                path=UPDATES_PATH,
                handler=lambda _request: self.view(),
                module=self.name,
                summary="the installed and the newest version of this application",
            ),
            IpcRoute(
                path=SCREEN_PATH,
                handler=lambda _request: self.screen(),
                module=self.name,
                summary="the area's screen: whether a newer version waits, in a sentence",
            ),
            IpcRoute(
                path=COUNTS_PATH,
                handler=counts,
                module=self.name,
                summary="1 waiting while a newer version exists",
            ),
        )

    # -- CLI --------------------------------------------------------------------------

    def register_cli(self, surface: CliSurface) -> None:
        """Contribute 'kdx updates check|show'."""
        surface.add_command(
            CliCommand(
                name="updates",
                help="Say whether a newer version of this application exists.",
                module_name=self.name,
                subcommands=(
                    CliCommand(
                        name="check",
                        help="Ask the source now.",
                        module_name=self.name,
                        handler=self._check_command,
                        args=(_JSON,),
                    ),
                    CliCommand(
                        name="show",
                        help="Show the last answer without asking.",
                        module_name=self.name,
                        handler=lambda request: self._show(request, self.view()),
                        role="viewer",
                        args=(_JSON,),
                    ),
                ),
            )
        )

    def _check_command(self, request: CliRequest) -> int:
        if not self._text("source"):
            write_line(f"{TAG_ERROR} " + tr("no source is set, so there is nobody to ask"))
            write_line(f"{TAG_NOTE} {SET_SOURCE}")
            return int(ExitCode.ERROR)
        try:
            view = self.check()
        except SourceError as exc:
            write_line(f"{TAG_ERROR} {exc}")
            return int(ExitCode.ERROR)
        return self._show(request, view)

    def _show(self, request: CliRequest, view: dict[str, Any]) -> int:
        if request.flag("as_json"):
            dump_json(view)
            return int(ExitCode.SUCCESS)
        rows = [("installed", view["installed"] or "-"), ("newest", view["newest"] or "-")]
        if view["notes"]:
            rows.append(("notes", view["notes"]))
        print_key_values(rows)
        if view["available"]:
            write_line(f"{TAG_NOTE} " + tr("a newer version is available"))
            if view["command"]:
                write_line(f"{TAG_NOTE} kdx {view['command']}")
        elif not view["installed"]:
            write_line(f"{TAG_NOTE} " + tr(NO_VERSION))
            write_line(f"{TAG_NOTE} {SET_VERSION}")
        elif view["newest"]:
            write_line(f"{TAG_OK} " + tr("this is the newest version"))
        else:
            write_line(f"{TAG_NOTE} " + tr("nobody was asked yet: kdx updates check"))
        return int(ExitCode.SUCCESS)


MODULE = UpdatesModule()
