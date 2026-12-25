"""``kdx insights show|on|off|steps``: the statistics of use in a terminal."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from ...cli.render import dump_json, tr, write_line
from ...constants import TAG_ERROR, TAG_NOTE, TAG_OK, ExitCode
from ...kernel.cli_contract import CliArgument, CliCommand, CliRequest
from ...kernel.i18n import N_
from .places import SWITCHES, places

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .module import InsightsModule

PLACES = ("author", "own")
_JSON = CliArgument(("--json",), dest="as_json", action="store_true", help="Emit JSON.")
_LEVEL = CliArgument(
    ("level",),
    nargs="?",
    default="basic",
    choices=("basic", "full", "debug"),
    help="basic, full or debug.",
)


def _show(module: InsightsModule, request: CliRequest) -> int:
    view = module.live()
    if request.flag("as_json"):
        dump_json(view)
        return int(ExitCode.SUCCESS)
    if view["level"] == "off":
        write_line(f"{TAG_NOTE} " + tr("statistics of use are off, nothing is counted"))
        write_line(f"{TAG_NOTE} kdx insights on")
    for told in view["sentences"]:
        write_line(told["text"], raw=True)
    for row in view["rows"]:
        ended = ", ".join(f"{name} {count}" for name, count in sorted(row["ended"].items()))
        took = "" if row["median"] is None else f"  <= {row['median']:g} s"
        what = " ".join((row["module"], row["event"], *row["words"].values()))
        write_line(f"{row['week']}  {what}  {ended}{took}", raw=True)
    return int(ExitCode.SUCCESS)


def _steps(module: InsightsModule, _request: CliRequest) -> int:
    for step in module.steps():
        write_line(json.dumps(step, ensure_ascii=False), raw=True)
    return int(ExitCode.SUCCESS)


def _on(module: InsightsModule, request: CliRequest) -> int:
    module.turn(str(request.option("level") or "basic"))
    write_line(f"{TAG_OK} " + tr("counting is on; nothing is sent until you choose a place"))
    return int(ExitCode.SUCCESS)


def _share(module: InsightsModule, request: CliRequest) -> int:
    what, on = str(request.option("what")), request.option("state") == "on"
    if on and what in PLACES and what not in {item["id"] for item in places(module.config)}:
        write_line(f"{TAG_ERROR} " + tr("this place has no address"))
        write_line(f"{TAG_NOTE} kdx config set modules.insights.{what}_address https://…")
        return int(ExitCode.ERROR)
    module.switch(what, on)
    write_line(f"{TAG_OK} {what}: {'on' if on else 'off'}", raw=True)
    return int(ExitCode.SUCCESS)


def _log(module: InsightsModule, _request: CliRequest) -> int:
    sent = module.view()["sent"]
    if not sent:
        write_line(f"{TAG_NOTE} " + tr("nothing was ever sent"))
    for item in sent:
        write_line(json.dumps(item, ensure_ascii=False), raw=True)
    return int(ExitCode.SUCCESS)


def _send(module: InsightsModule, request: CliRequest) -> int:
    said = {
        "text": " ".join(request.option("text") or ()),
        "to": request.option("to"),
        "kind": "problem" if request.flag("problem") else "idea",
        "technical": request.flag("technical"),
        "send": request.flag("send"),
    }
    try:
        made = module.message(said)
    except ValueError as exc:
        write_line(f"{TAG_ERROR} {exc}")
        return int(ExitCode.ERROR)
    if "url" in made:
        write_line(f"{TAG_NOTE} " + tr("open this page; the text is public, under your account"))
        write_line(made["url"], raw=True)
        return int(ExitCode.SUCCESS)
    if not said["send"]:
        dump_json(made["body"])
        write_line(f"{TAG_NOTE} " + tr("this is what would be sent; add --send to send it"))
        return int(ExitCode.SUCCESS)
    if not made["sent"]:
        write_line(f"{TAG_ERROR} " + tr("the other side did not take the message"))
        return int(ExitCode.ERROR)
    write_line(f"{TAG_OK} " + tr("the message was sent"))
    return int(ExitCode.SUCCESS)


def _off(module: InsightsModule, _request: CliRequest) -> int:
    module.turn("off")
    write_line(f"{TAG_OK} " + tr("counting is off and what was counted is deleted"))
    return int(ExitCode.SUCCESS)


_MESSAGE = (
    CliArgument(("text",), nargs="+", required=True, help="Your words."),
    CliArgument(("--to",), choices=("app", "core"), default="core", help="To whom."),
    CliArgument(("--problem",), action="store_true", help="A problem, not an idea."),
    CliArgument(("--technical",), action="store_true", help="Add the versions."),
    CliArgument(("--send",), action="store_true", help="Send it, not only show it."),
)
_SWITCH = (
    CliArgument(("what",), choices=SWITCHES, required=True, help="A place or a group."),
    CliArgument(("state",), choices=("on", "off"), required=True, help="on or off."),
)
_Handler = Callable[["InsightsModule", CliRequest], int]
_LEAVES: tuple[tuple[str, str, _Handler, str, tuple[CliArgument, ...]], ...] = (
    (
        "show",
        N_("Show what was used, how long it took and how it ended."),
        _show,
        "admin",
        (_JSON,),
    ),
    (
        "steps",
        N_("Print the debug record as JSON lines; read it before you share it."),
        _steps,
        "admin",
        (),
    ),
    ("on", N_("Start counting."), _on, "admin", (_LEVEL,)),
    (
        "share",
        N_("Allow or forbid one place or one group of the weekly sums."),
        _share,
        "admin",
        _SWITCH,
    ),
    ("log", N_("Print everything that was ever sent, word for word."), _log, "admin", ()),
    (
        "send",
        N_("Write an idea or a problem to the author; shows what would be sent first."),
        _send,
        "operator",
        _MESSAGE,
    ),
    ("off", N_("Stop counting and delete what was counted."), _off, "admin", ()),
)


def insights_command(module: InsightsModule) -> CliCommand:
    """Return the command group of *module*."""

    def leaf(name: str, text: str, run: _Handler, role: str, args: Any) -> CliCommand:
        return CliCommand(
            name=name,
            help=text,
            module_name=module.name,
            handler=lambda request: run(module, request),
            args=args,
            role=role,
        )

    return CliCommand(
        name="insights",
        help="Statistics of use and messages to the author; off until turned on.",
        module_name=module.name,
        subcommands=tuple(leaf(*row) for row in _LEAVES),
    )
