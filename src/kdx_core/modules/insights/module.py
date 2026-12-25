"""Count what is used, how long it takes and how it ends, for the person who runs the project.

Off until somebody turns it on, and then the sums stay on this machine. ``basic`` counts how
commands and declared events end; ``full`` adds how long they took. What may be counted is written
in code: the commands there are, and the ``[events.NAME]`` tables of the modules' manifests.
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ...cli.render import dump_json, tr, write_line
from ...config.schema import ConfigField, ConfigSchema
from ...constants import TAG_NOTE, TAG_OK, ExitCode
from ...kernel.cli_contract import CliArgument, CliCommand, CliRequest, CliSurface
from ...kernel.contract import Module
from ...kernel.ipc import IpcRequest, IpcRoute
from ...kernel.project import project_identity
from .counts import Counts, Event, EventError, declare

INSIGHTS_PATH = "/api/v1/insights"
LEVELS = ("off", "basic", "full")
COMMANDS = "commands"
FILE_NAME = "counts.json"
SAVE_EVERY = 300.0
MAX_OPEN = 256
"""Jobs whose start is remembered; a job that never ended must not be kept for ever."""


class InsightsModule(Module):
    """Keeps weekly sums while the level is not off, and shows them."""

    name = "insights"
    description = "Counts what is used, how long it takes and how it ends."
    version = "0.1.0"

    def __init__(self) -> None:
        super().__init__()
        self._counts: Counts | None = None
        self._texts: dict[tuple[str, str], str] = {}
        self._open: dict[str, float] = {}
        self._warned: set[tuple[str, str]] = set()

    def config_schema(self) -> ConfigSchema:
        """Declare the one key this module reads."""
        return ConfigSchema(
            module=self.name,
            fields=(
                ConfigField(
                    "level",
                    default="off",
                    label="Statistics of use",
                    description="off, basic (how commands end) or full (and how long they take). "
                    "The sums stay on this machine.",
                ),
            ),
        )

    # -- counting ---------------------------------------------------------------------

    def level(self) -> str:
        """Return the level that applies; anything unknown counts as off."""
        said = self.config.get_str("level", "off").strip().lower() if self.context else "off"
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
        else:
            counts, self._counts = self._counts, None
            if counts is not None:
                counts.clear()

    def start(self) -> None:
        """Listen to the commands; the listeners do nothing while the level is off."""
        super().start()
        context = self.require_context()
        scope = context.scope(self.name)
        scope.subscribe("core.job.started", self._job_started)
        scope.subscribe("core.job.finished", self._job_finished)
        scope.schedule(SAVE_EVERY, self._save, name="insights")
        context.count_event = self.count
        self._apply()

    def stop(self) -> None:
        """Keep the sums for the next start."""
        self.require_context().count_event = None
        self._save()
        self._counts = None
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
        timed = seconds if self.level() == "full" else None
        try:
            counts.add(module, name, seconds=timed, ended=ended, words=words)
        except EventError as exc:
            if (module, name) not in self._warned:
                self._warned.add((module, name))
                self.logger.warning("an event was not counted", source=module, reason=str(exc))

    def _job_started(self, event: Any) -> None:
        if self._counts is not None and len(self._open) < MAX_OPEN:
            self._open[str(event.payload["id"])] = time.monotonic()

    def _job_finished(self, event: Any) -> None:
        said, counts = event.payload, self._counts
        began = self._open.pop(str(said["id"]), None)
        if counts is None:
            return
        name = str(said["command"]).replace(" ", ".")
        ended = "cancelled" if said.get("cancelled") else "done" if said.get("ok") else "failed"
        counts.allow([Event(COMMANDS, name, "", {})])  # the path of a command written in code
        seconds = None if began is None else time.monotonic() - began
        self.count(COMMANDS, name, seconds, ended, {})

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

    def view(self) -> dict[str, Any]:
        """Return the level and the sums."""
        dropped = self._counts.dropped if self._counts is not None else 0
        return {"level": self.level(), "rows": self.rows(), "dropped": dropped}

    def ipc_routes(self) -> tuple[IpcRoute, ...]:
        """Answer the console and the terminal."""

        def answer(_request: IpcRequest) -> dict[str, Any]:
            return self.view()

        return (
            IpcRoute(
                path=INSIGHTS_PATH,
                handler=answer,
                module=self.name,
                summary="what was used, how long it took and how it ended, by week",
            ),
        )

    # -- CLI --------------------------------------------------------------------------

    def register_cli(self, surface: CliSurface) -> None:
        """Contribute 'kdx insights show|on|off'."""
        as_json = CliArgument(("--json",), dest="as_json", action="store_true", help="Emit JSON.")
        level = CliArgument(
            ("level",), nargs="?", default="basic", choices=LEVELS[1:], help="basic or full."
        )
        surface.add_command(
            CliCommand(
                name="insights",
                help="Statistics of use, kept on this machine; off until turned on.",
                module_name=self.name,
                subcommands=(
                    CliCommand(
                        name="show",
                        help="Show what was used, how long it took and how it ended.",
                        module_name=self.name,
                        handler=self._show,
                        args=(as_json,),
                    ),
                    CliCommand(
                        name="on",
                        help="Start counting.",
                        module_name=self.name,
                        handler=self._on,
                        args=(level,),
                    ),
                    CliCommand(
                        name="off",
                        help="Stop counting and delete the sums.",
                        module_name=self.name,
                        handler=self._off,
                    ),
                ),
            )
        )

    def _show(self, request: CliRequest) -> int:
        view = self.view()
        if request.flag("as_json"):
            dump_json(view)
            return int(ExitCode.SUCCESS)
        if view["level"] == "off":
            write_line(f"{TAG_NOTE} " + tr("statistics of use are off, nothing is counted"))
            write_line(f"{TAG_NOTE} kdx insights on")
        for row in view["rows"]:
            ended = ", ".join(f"{name} {count}" for name, count in sorted(row["ended"].items()))
            took = "" if row["median"] is None else f"  <= {row['median']:g} s"
            what = " ".join((row["module"], row["event"], *row["words"].values()))
            write_line(f"{row['week']}  {what}  {ended}{took}", raw=True)
        return int(ExitCode.SUCCESS)

    def _on(self, request: CliRequest) -> int:
        level = str(request.option("level") or "basic")
        self.require_context().scope(self.name).save_settings({"level": level})
        write_line(f"{TAG_OK} " + tr("counting is on; the sums stay on this machine"))
        return int(ExitCode.SUCCESS)

    def _off(self, _request: CliRequest) -> int:
        self.require_context().scope(self.name).save_settings(unset=("level",))
        self._path().unlink(missing_ok=True)
        write_line(f"{TAG_OK} " + tr("counting is off and the sums are deleted"))
        return int(ExitCode.SUCCESS)


MODULE = InsightsModule()
