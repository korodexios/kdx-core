"""Demo module "tickets": invented counts per state, for the shell's bubbles."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from korodexios_core.kernel import request_locale, translate
from korodexios_core.kernel.cli_contract import CliArgument, CliCommand, CliRequest, CliSurface
from korodexios_core.kernel.contract import Module
from korodexios_core.kernel.diagnostics import diagnostic_check
from korodexios_core.kernel.ipc import IpcRoute

COUNTS = {"waiting": 3, "error": 1, "done": 9}
OPEN = {"waiting": 3, "error": 1, "running": 2, "warning": 120}
ARCHIVE = {"done": 9, "ok": 4}
# an invented sha256-like digest: the shell folds it away by what it looks like, not by its name
DIGEST = "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"
# (title, state, opened): rows in a mixed order; "opened" is epoch seconds, one is not a time
_ROWS = (
    ("Printer jams", "closed", 1764547200),
    ("Login loop", "failed", 1764979200),
    ("Refund asked", "pending", 1764374400),
    ("New desk", "pending", 1763596800),
    ("Backup slow", "slow", 1764806400),
    ("Report build", "working", 1765152000),
    ("Lost badge", "resolved", 1763424000),
    ("Odd one", "pending", "not a time"),
    ("Digits only", "pending", "20261209"),
)
QUEUE = {
    "tickets": [
        {
            "id": f"t-{number}",
            "title": title,
            "state": state,
            "opened": opened,
            "owner": "ann",
            "token": f"demo-token-{number}",  # a secret-looking name: never pre-filled in a form
            "etag": f'W/"{number * 977:04x}"',
            "revision": number,
            "checksum": DIGEST,
            "size": number * 1536,  # bytes: 3072 is "3.0 KB"
            "waited": number * 3700,  # seconds: 7400 is "2h 3m"
        }
        for number, (title, state, opened) in enumerate(_ROWS, start=1)
    ]
}

# words of the project's own: "new" is mapped to waiting in any case, "parked" is named by nothing
INTAKE = {
    "tickets": [
        {"title": "Desk move", "state": "new"},
        {"title": "Chair swap", "state": "New"},
        {"title": "Lamp later", "state": "parked"},
    ]
}


# cases a person works through in the console (the "Cases" table): a button changes this state
# inside the daemon, so the counts and the table answer differently afterwards; "reset" restores it
CASES = [
    {"id": "c-1", "title": "Cable request", "state": "pending"},
    {"id": "c-2", "title": "Monitor swap", "state": "pending"},
]
_CASES_AT_START = [dict(case) for case in CASES]


def _cases(request: Any) -> dict[str, Any]:
    return {"cases": [dict(case) for case in CASES]}


def _counts(request: Any) -> dict[str, Any]:
    pending = sum(1 for case in CASES if case["state"] == "pending")
    return {**COUNTS, "waiting": COUNTS["waiting"] - len(_CASES_AT_START) + pending}


def _act(request: CliRequest) -> int:
    wanted = request.option("ticket", "")
    if request.command.endswith("close"):
        CASES[:] = [case for case in CASES if case["id"] != wanted]
    elif request.command.endswith("resolve"):
        for case in CASES:
            if case["id"] == wanted:
                case["state"] = "resolved"
    else:
        CASES[:] = [dict(case) for case in _CASES_AT_START]
    return 0


def _ticket(request: Any) -> dict[str, Any]:
    wanted = request.query.get("id", [""])[0]
    return {"ticket": next((row for row in QUEUE["tickets"] if row["id"] == wanted), {})}


# long human text for the "Reviews" table: paragraphs on blank lines, far over six lines
_LONG = "\n\n".join(
    f"Paragraph {n}: the printer on the second floor jams whenever the tray holds thick paper, "
    "so please check the rollers and tell the people who print the monthly report."
    for n in range(1, 6)
)
REVIEWS = {
    "reviews": [
        {
            "id": "r-1",
            "title": "Printer rollers",
            "text": _LONG,
            "opened_at": 1764547200,
            "case": "c-1",
            "ref": "x-1",
        },
        {
            "id": "r-2",
            "title": "Short note",
            "text": "Fine as it is.",
            "opened_at": 1764979200,
            "case": "c-2",
            "ref": "x-2",
        },
        {
            "id": "r-3",
            "title": "Elsewhere",
            "text": "Points nowhere.",
            "opened_at": 1765152000,
            "case": "c-1",
            "ref": "x-3",
        },
    ]
}

STATS = {
    "zero": 0,
    "three": 3,
    "na": "n/a",
    "blank": "",
    "missing": None,
    "size": "12 GB",
    "digits": "3",
    "big": 12,
}


def _reply(request: CliRequest) -> int:
    return 0


class TicketsModule(Module):
    name = "tickets"
    description = "Demo area: counts per state for the bubbles in the shell."
    version = "0.1.0"

    def init(self, context: Any) -> None:
        super().init(context)
        context.i18n.register("tickets", Path(__file__).parent / "locales")  # the module words

    def _greeting(self, request: Any) -> dict[str, Any]:
        # proposal 012: a route answers in the page language, like the manifest does
        context = self.require_context()
        locale = request_locale(context, request, "tickets")
        return {"greeting": translate("Good day", "tickets", locale, context), "locale": locale}

    def register_cli(self, surface: CliSurface) -> None:
        surface.add_command(
            CliCommand(
                name="tickets",
                help="Demo tickets.",
                module_name=self.name,
                subcommands=(
                    CliCommand(
                        name="reply",
                        help="Answer one ticket.",
                        module_name=self.name,
                        handler=_reply,
                        args=(
                            CliArgument(("--ticket",), dest="ticket", help="Which ticket."),
                            CliArgument(("--etag",), dest="etag", help="Version answered."),
                            CliArgument(("--token",), dest="token", help="Access token."),
                            CliArgument(("--note",), dest="note", help="What to tell them."),
                        ),
                    ),
                    CliCommand(
                        name="reject",
                        help="Reject one ticket.",
                        module_name=self.name,
                        handler=_reply,
                        args=(
                            CliArgument(("--ticket",), dest="ticket", help="Which ticket."),
                            CliArgument(("--note",), dest="note", help="Why it is rejected."),
                            CliArgument(
                                ("--actor",), dest="actor", help="Who rejects.", required=True
                            ),
                            CliArgument(
                                ("--json",), dest="as_json", action="store_true", help="Emit JSON."
                            ),
                        ),
                    ),
                    *(
                        CliCommand(
                            name=name,
                            help=f"{name.title()} one case.",
                            module_name=self.name,
                            handler=_act,
                            args=(CliArgument(("--ticket",), dest="ticket", help="Which case."),),
                        )
                        for name in ("close", "resolve", "reset")
                    ),
                ),
            )
        )

    def diagnostics(self) -> tuple[Any, ...]:
        return (
            diagnostic_check(
                "backlog",
                "Three tickets wait over a week",
                severity="warning",
                hint="Answer the oldest ones.",
                module=self.name,
            ),
        )

    def ipc_routes(self) -> tuple[Any, ...]:
        fixed = tuple(
            IpcRoute(path=path, handler=lambda request, body=body: dict(body), module=self.name)
            for path, body in (
                ("/api/v1/tickets/open/counts", OPEN),
                ("/api/v1/tickets/archive/counts", ARCHIVE),
                ("/api/v1/tickets/queue", QUEUE),
                ("/api/v1/tickets/intake", INTAKE),
                ("/api/v1/tickets/stats", STATS),
                ("/api/v1/tickets/reviews", REVIEWS),
            )
        )
        return (
            *fixed,
            IpcRoute(path="/api/v1/tickets/ticket", handler=_ticket, module=self.name),
            IpcRoute(path="/api/v1/tickets/counts", handler=_counts, module=self.name),
            IpcRoute(path="/api/v1/tickets/cases", handler=_cases, module=self.name),
            IpcRoute(path="/api/v1/tickets/greeting", handler=self._greeting, module=self.name),
        )


MODULE = TicketsModule()
