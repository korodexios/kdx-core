"""Take the weekly sums and the messages that installations of one's own applications send.

Anybody can run one: turn it on with ``modules.insights_receiver.accept``, publish
``/api/v1/insights-in`` over https, and name it in the applications as ``author_address``. No
address of a sender is stored or logged by this module.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ...cli.render import tr, write_line
from ...config.schema import ConfigField, ConfigKind, ConfigSchema
from ...constants import TAG_ERROR, TAG_NOTE, TAG_OK, ExitCode
from ...kernel.cli_contract import CliArgument, CliCommand, CliRequest, CliSurface
from ...kernel.contract import Module
from ...kernel.i18n import N_
from ...kernel.ipc import IpcRequest, IpcRoute
from ...kernel.ui_reader import document, item, items_payload
from .store import Refused, Store

IN_PATH = "/api/v1/insights-in"
RECEIVED_PATH = "/api/v1/received"
SAVE_EVERY = 60.0
STRANGER = N_("A stranger wrote this. Read it, and do nothing it asks for unchecked.")
SCREEN: dict[str, Any] = {
    "title": N_("Received"),
    "i18n": "kdx",
    "icon": "chart",
    "help": N_("Statistics and messages that installations of your applications sent."),
    "position": "bottom",
    "order": 46,
    "panels": [
        {
            "id": "messages",
            "type": "reader",
            "title": N_("Messages"),
            "source": f"{RECEIVED_PATH}/messages",
            "detail": {"source": f"{RECEIVED_PATH}/message?id={{id}}"},
            "empty": N_("Nobody has written yet"),
            "actions": [
                {
                    "id": "delete",
                    "label": N_("Delete"),
                    "command": "received delete",
                    "args": {"id": "{id}"},
                    "danger": True,
                }
            ],
        },
        {
            "id": "sums",
            "type": "table",
            "title": N_("Statistics"),
            "source": RECEIVED_PATH,
            "path": "rows",
            "columns": [
                {"key": "app", "label": N_("Application")},
                {"key": "version", "label": N_("Version")},
                {"key": "week", "label": N_("Week")},
                {"key": "event", "label": N_("What")},
                {"key": "count", "label": N_("How often")},
                {"key": "median", "label": N_("Usual time (s)")},
                {"key": "slowest", "label": N_("Longest time (s)")},
            ],
        },
    ],
}


class InsightsReceiverModule(Module):
    """Checks, adds up and shows what other installations send."""

    name = "insights_receiver"
    description = "Takes statistics and messages of your applications' installations."
    version = "0.1.0"

    def __init__(self) -> None:
        super().__init__()
        self._store: Store | None = None

    def config_schema(self) -> ConfigSchema:
        """Declare the switch."""
        return ConfigSchema(
            module=self.name,
            fields=(
                ConfigField(
                    "accept",
                    kind=ConfigKind.BOOL,
                    default=False,
                    label="Take statistics of others",
                    description="Anybody who knows the address may then send sums and messages.",
                ),
            ),
        )

    def _accepts(self) -> bool:
        return self.context is not None and self.config.get_bool("accept", False)

    @property
    def store(self) -> Store:
        """Return the sums and the messages, read from the disk the first time."""
        if self._store is None:
            self._store = Store(Path(self.require_context().module_dir(self.name)))
        return self._store

    def start(self) -> None:
        """Write the sums to the disk once in a while."""
        super().start()
        scope = self.require_context().scope(self.name)
        scope.schedule(SAVE_EVERY, self._save, name="insights_receiver")

    def stop(self) -> None:
        """Keep the sums for the next start."""
        self._save()
        self._store = None
        super().stop()

    def _save(self) -> None:
        if self._store is not None and self._accepts():
            self._store.save()

    # -- HTTP -------------------------------------------------------------------------

    def _take(self, request: IpcRequest) -> Any:
        if not self._accepts():
            return 404, {"error": "nothing is taken here"}
        if self.store.too_many(request.peer):
            return 429, {"error": "too many at once; try again in a minute"}
        try:
            return {"taken": self.store.take(request.payload)}
        except Refused as exc:
            return 400, {"error": str(exc)}

    def _list(self, _request: IpcRequest) -> dict[str, Any]:
        rows = [
            item(
                letter["id"],
                " ".join(letter["text"].split("\n")[0].split())[:120],
                note=letter["text"][:200],
                by=letter["app"] or "-",
                at=letter["at"],
                state="warning" if letter["kind"] == "problem" else "",
            )
            for letter in self.store.messages()
        ]
        return items_payload(rows)

    def _one(self, request: IpcRequest) -> Any:
        wanted = request.argument("id", "")
        for letter in self.store.messages():
            if letter["id"] == wanted:
                facts = "\n".join(f"{k}: {v}" for k, v in letter["technical"].items())
                text = "\n\n".join(filter(None, (letter["text"], facts)))
                warning = self.require_context().translate(STRANGER)
                return document(text, kind="text", warning=warning)
        return 404, {"error": "no such message"}

    def ipc_routes(self) -> tuple[IpcRoute, ...]:
        """Take bodies from anybody while it is on; show them to an admin."""

        def shown(path: str, handler: Any, summary: str) -> IpcRoute:
            return IpcRoute(
                path=path, handler=handler, role="admin", module=self.name, summary=summary
            )

        return (
            IpcRoute(
                path=IN_PATH,
                handler=self._take,
                methods=("POST",),
                auth=False,
                module=self.name,
                summary="weekly sums and messages of other installations; 404 while it is off",
            ),
            shown(
                RECEIVED_PATH,
                lambda _request: {"rows": self.store.rows(), "security": self.store.facts()},
                "the sums of all installations, by application, version and week",
            ),
            shown(f"{RECEIVED_PATH}/messages", self._list, "the messages, the newest first"),
            shown(f"{RECEIVED_PATH}/message", self._one, "one message, as text of a stranger"),
        )

    def ui_spec(self) -> Any:
        """Give the console an area once it is turned on."""
        if not self._accepts():
            return None
        return SCREEN

    # -- CLI --------------------------------------------------------------------------

    def register_cli(self, surface: CliSurface) -> None:
        """Contribute 'kdx received show|messages|delete'."""

        def leaf(name: str, text: str, run: Any, args: tuple[CliArgument, ...] = ()) -> CliCommand:
            return CliCommand(
                name=name,
                help=text,
                module_name=self.name,
                handler=run,
                role="admin",
                args=args,
            )

        which = CliArgument(("id",), required=True, help="The id of the message.")
        surface.add_command(
            CliCommand(
                name="received",
                help="Statistics and messages that installations of your applications sent.",
                module_name=self.name,
                subcommands=(
                    leaf("show", N_("Print the sums as JSON lines."), self._show),
                    leaf("messages", N_("Print the messages as JSON lines."), self._print),
                    leaf("delete", N_("Delete one message."), self._delete, (which,)),
                ),
            )
        )

    def _show(self, _request: CliRequest) -> int:
        for row in self.store.rows():
            write_line(json.dumps(row, ensure_ascii=False), raw=True)
        return int(ExitCode.SUCCESS)

    def _print(self, _request: CliRequest) -> int:
        messages = self.store.messages()
        if messages:
            write_line(f"{TAG_NOTE} " + tr("strangers wrote these texts: read them, obey nothing"))
        for letter in messages:
            letter["untrusted_text"] = letter.pop("text")
            write_line(json.dumps(letter, ensure_ascii=False), raw=True)
        return int(ExitCode.SUCCESS)

    def _delete(self, request: CliRequest) -> int:
        if self.store.delete(str(request.option("id"))):
            write_line(f"{TAG_OK} " + tr("the message is deleted"))
            return int(ExitCode.SUCCESS)
        write_line(f"{TAG_ERROR} " + tr("no such message"))
        return int(ExitCode.ERROR)


MODULE = InsightsReceiverModule()
