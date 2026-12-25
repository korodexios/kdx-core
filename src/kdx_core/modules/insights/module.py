"""Count what is used, how long it takes and how it ends, for the person who runs the project.

Off until somebody turns it on, and then the sums stay on this machine. ``basic`` counts how
commands and declared events end; ``full`` adds how long they took. What may be counted is written
in code: the commands there are, and the ``[events.NAME]`` tables of the modules' manifests.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ...config.schema import ConfigSchema
from ...kernel.cli_contract import CliSurface
from ...kernel.contract import Module
from ...kernel.ipc import IpcRoute
from ...kernel.ipc_client import IpcDiscovery
from ...kernel.ipc_wire import DISCOVERY_NAME
from ...kernel.project import project_identity
from ...validate import parse_duration
from ...version import __version__
from .commands import insights_command
from .counts import Counts, Event, EventError, declare, week_of
from .debug import StepHandler, Steps
from .page_events import OWN_KINDS, command_words, read_events, screen_names
from .places import groups, message_of, places, schema, security_facts, switch_key, writers
from .routes import INSIGHTS_PATH, insights_routes
from .sentences import sentences
from .sharing import Share, body_of, post_json

LEVELS = ("off", "basic", "full", "debug")
TIMED = ("full", "debug")
STEPS_NAME = "steps.jsonl"
SENT_NAME = "sent.json"
TICK = 60.0
SCREENS_FOR = 10.0
COMMANDS = "commands"
FILE_NAME = "counts.json"


class InsightsModule(Module):
    """Keeps weekly sums while the level is not off, and shows them."""

    name = "insights"
    description = "Counts what is used, how long it takes and how it ends."
    version = "0.1.0"

    def __init__(self) -> None:
        super().__init__()
        self._counts: Counts | None = None
        self._texts: dict[tuple[str, str], str] = {}
        self._steps: Steps | None = None
        self._handler: StepHandler | None = None
        self._screens: tuple[float, frozenset[str]] = (0.0, frozenset())
        self._warned: set[tuple[str, str]] = set()

    def config_schema(self) -> ConfigSchema:
        """Declare the settings: the level, the places, the groups."""
        return schema(self.name)

    # -- counting ---------------------------------------------------------------------

    def level(self) -> str:
        """Return the level that applies: an unknown one is off, debug that ended is full."""
        said = self.config.get_str("level", "off").strip().lower() if self.context else "off"
        if said == "debug" and self._steps is not None and not self._steps.left():
            return "full"
        return said if said in LEVELS else "off"

    def _path(self) -> Path:
        # var/, not data/: what people do here must never be committed with the project
        return Path(self.require_context().module_dir(self.name)) / FILE_NAME

    def _declared(self) -> list[Event]:
        """Return the events of every module's manifest; a wrong one is named in the log."""
        found: list[Event] = []
        for entry in self.require_context().chassis.registry:
            tables = entry.spec.metadata.get("events")
            for name, said in tables.items() if isinstance(tables, Mapping) else ():
                try:
                    found.append(
                        declare(entry.spec.name, name, said if isinstance(said, dict) else {})
                    )
                except EventError as exc:
                    self.logger.warning("an event cannot be counted", reason=str(exc))
        return found

    def _open_counts(self) -> Counts:
        context = self.require_context()
        version = project_identity(context.config, Path(context.paths.root)).version
        counts, events = Counts(self._path(), version=version), self._declared()
        counts.allow(events)
        self._texts = {(event.module, event.name): event.text for event in events}
        return counts

    def _apply(self) -> None:
        """Begin or end counting, as the level says; off forgets what was counted."""
        if self.level() != "off":
            self._counts = self._counts or self._open_counts()
            self.require_context().count_event = self.count
        else:
            self.require_context().count_event = None
            counts, self._counts = self._counts, None
            if counts is not None:
                counts.clear()
            self._steps_file().clear()
        self._apply_debug()

    def _steps_file(self) -> Steps:
        return Steps(self._path().with_name(STEPS_NAME))

    def _apply_debug(self) -> None:
        """Record steps while the level is debug and its time is not over."""
        wanted = self.config.get_str("level", "off").strip().lower() == "debug"
        if wanted and self._steps is None:
            self._steps = self._steps_file()
            if not self._steps.begun:
                self._steps.begin(self._debug_seconds())
        elif not wanted:
            self._steps = None
        on = self._steps is not None and self._steps.left() > 0
        self.require_context().note_step = self._steps.note if self._steps and on else None
        log = logging.getLogger("kdx")
        if self._handler is not None and not on:
            log.removeHandler(self._handler)
            self._handler = None
        elif self._handler is None and self._steps is not None and on:
            self._handler = StepHandler(self._steps)
            log.addHandler(self._handler)

    def _debug_seconds(self) -> float:
        try:
            return parse_duration(self.config.get_str("debug_for", "1h"))
        except ValueError:
            return 3600.0

    def tick(self) -> None:
        """Save the sums, end a debug record whose time is over, send the finished weeks."""
        self._save()
        self._apply_debug()
        on = {item["id"]: item["address"] for item in places(self.config) if item["on"]}
        if on and self.level() != "off":
            week = week_of(time.time())
            self._share().send_due(on, self.rows(), this_week=week, build=self._body)

    def start(self) -> None:
        """Count from now on, when the level says so."""
        super().start()
        self.require_context().scope(self.name).schedule(TICK, self.tick, name="insights")
        self._apply()

    def stop(self) -> None:
        """Keep the sums for the next start."""
        context = self.require_context()
        context.count_event = context.note_step = None
        if self._handler is not None:
            logging.getLogger("kdx").removeHandler(self._handler)
        self._save()
        self._counts = self._steps = self._handler = None
        super().stop()

    def on_config_reload(self, config: Any) -> None:
        """Apply a changed level without a restart."""
        super().on_config_reload(config)
        self._apply()

    def _save(self) -> None:
        if self._counts is not None:
            self._counts.save()

    def count(
        self,
        module: str,
        name: str,
        seconds: float | None,
        ended: str,
        words: Mapping[str, str],
    ) -> None:
        """Count one event of *module*; one that was not declared is dropped and named once."""
        counts = self._counts
        if counts is None:
            return
        timed = seconds if self.level() in TIMED else None
        if module == COMMANDS:  # the path of a command written in code
            counts.allow([Event(COMMANDS, name, "", {})])
        try:
            counts.add(module, name, seconds=timed, ended=ended, words=words)
        except EventError as exc:
            if (module, name) not in self._warned:
                self._warned.add((module, name))
                self.logger.warning("an event was not counted", source=module, reason=str(exc))

    def page(self, payload: Any) -> int:
        """Count what a page reports; return how many of its events named something known."""
        counts, note = self._counts, self.require_context().note_step
        reported = read_events(payload, self._commands, self._known_screens)
        kept = 0
        for event, words, seconds, ended in reported if counts is not None else ():
            if counts is None:
                break
            if event.module in OWN_KINDS:
                counts.allow([event])
            timed = seconds if self.level() in TIMED else None
            try:
                counts.add(event.module, event.name, seconds=timed, ended=ended, words=words)
            except EventError:  # a name no module declares, or a word it does not list
                continue
            kept += 1
            if note is not None:
                more = {"ended": ended, "seconds": seconds, **words}
                note(f"page {event.module}", text=event.name, **more)
        return kept

    @property
    def counting(self) -> bool:
        """Return whether anything is counted now."""
        return self._counts is not None

    def _commands(self) -> dict[str, frozenset[str]]:
        return command_words(self.require_context().chassis.registry.commands())

    def _known_screens(self) -> frozenset[str]:
        """Return the names of the screens, asked of the console at most every few seconds."""
        at, names = self._screens
        if time.monotonic() - at > SCREENS_FOR or not names:
            console: Any = self.require_context().chassis.registry.get("web_console")
            manifest = console.module.manifest() if console is not None else {}
            names = screen_names(manifest)
            self._screens = (time.monotonic(), names)
        return names

    # -- telling ----------------------------------------------------------------------

    def rows(self) -> list[dict[str, Any]]:
        """Return the sums, each with the sentence its module declared."""
        counts = self._shown()
        return [
            {**row, "text": self._texts.get((row["module"], row["event"]), "")}
            for row in (counts.rows() if counts is not None else ())
        ]

    def _shown(self) -> Counts | None:
        """Return the sums: the running ones, or in a command beside the daemon the file's."""
        if self._counts is not None or self.level() == "off":
            return self._counts
        return self._open_counts()

    def _share(self) -> Share:
        return Share(self._path().with_name(SENT_NAME))

    def _body(self, rows: list[dict[str, Any]]) -> dict[str, Any]:
        """Return the exact JSON *rows* are sent as; the preview shows this very body."""
        config = self.config
        allowed = frozenset(name for name, on in groups(config).items() if on)
        facts = security_facts(self.require_context().config)
        app = config.get_str("app", "")
        return body_of(rows, groups=allowed, app=app, core=__version__, facts=facts)

    def view(self) -> dict[str, Any]:
        """Return the level, the sums and what they say, and what would leave to where."""
        rows, week, context = self.rows(), week_of(time.time()), self.require_context()
        dropped = self._counts.dropped if self._counts is not None else 0
        return {
            "level": self.level(),
            "sentences": sentences(rows, week, context.translate) if rows else [],
            "rows": rows,
            "dropped": dropped,
            "places": places(self.config),
            "groups": groups(self.config),
            "preview": self._body(rows),
            "sent": self._share().log(),
            "writers": writers(self.config),
        }

    def live(self) -> dict[str, Any]:
        """Return the view of the running daemon, whose sums are newer than its file; else ours."""
        if self._counts is None:
            state = Path(self.require_context().paths.state_dir)
            found = IpcDiscovery.load(state / DISCOVERY_NAME)
            if found is not None and found.is_process_alive():
                try:
                    code, payload = found.request(INSIGHTS_PATH, timeout=5.0)
                except OSError:
                    code, payload = 0, None
                if code == 200 and isinstance(payload, dict):
                    return payload
        return self.view()

    def message(self, said: Any) -> dict[str, Any]:
        """Return the preview of a message, or with ``send`` hand it to the author's address."""
        if not isinstance(said, Mapping):
            raise ValueError("a message is an object with a text")
        made = message_of(self.require_context(), self.config, said)
        address = made["to"].get("address")
        if said.get("send") is True and address:
            made["sent"] = post_json(address, made["body"])
            if made["sent"]:
                self._share().keep(address, made["body"], [])
        return made

    def steps(self) -> list[dict[str, Any]]:
        """Return the debug record; it stays readable after its time is over."""
        return (self._steps or self._steps_file()).read()

    def ipc_routes(self) -> tuple[IpcRoute, ...]:
        """Answer the console and the terminal."""
        return insights_routes(self)

    def register_cli(self, surface: CliSurface) -> None:
        """Contribute 'kdx insights show|on|off|steps'."""
        surface.add_command(insights_command(self))

    def switch(self, what: str, on: bool) -> None:
        """Turn one place or one group of the sending on or off."""
        self.require_context().scope(self.name).save_settings({switch_key(what): on})

    def turn(self, level: str) -> None:
        """Save *level* ('off' forgets everything) and tell the daemon."""
        scope = self.require_context().scope(self.name)
        if level == "debug":
            self._steps_file().clear()  # a new record, also after one that ended
        if level != "off":
            scope.save_settings({"level": level})
            return
        scope.save_settings(unset=("level",))
        self._path().unlink(missing_ok=True)
        self._steps_file().clear()


MODULE = InsightsModule()
