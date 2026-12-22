"""Declarative CLI contract: modules inject commands without touching the core."""

from __future__ import annotations

import argparse
from argparse import SUPPRESS
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from ..config.secret_names import is_secret_key
from ..constants import SIGNAL_EXIT_BASE, ExitCode
from .cli_numbers import finite_number, whole_number
from .i18n import N_
from .typed_secrets import declare_command, declare_flags, known_flags, masked_message, path_word
from .users import ROLES, Caller

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .context import CoreContext

CliHandler = Callable[["CliRequest"], int]
# Outcome codes start above the chassis's own failures (1-3) and stay below the signal codes.
FIRST_OUTCOME_CODE: int = int(ExitCode.CONFIG_ERROR) + 1
_FLAG_ACTIONS: tuple[str, ...] = (
    "store_true",
    "store_false",
    "count",
    "store_const",
    "append_const",
    "none_const",
)
BODY_ONLY = "body_only"
"""An argument ``action`` for a secret the console form sends in the request body: it is hidden
from help, any value typed on a command line (a terminal, or an argv token over the control
plane, ``kdx --remote`` and MCP included) is refused with the argument's help as the hint, and
only a named value of an ``/api/v1/rpc`` body sets it."""

_TYPE_MAP: dict[str, Callable[[Any], Any]] = {
    "str": str,
    "int": whole_number,
    "float": finite_number,
    "path": Path,
}


def _ranged(convert: Callable[[Any], Any], argument: CliArgument) -> Callable[[Any], Any]:
    """Wrap *convert* so a number outside the declared range is refused like a bad type."""
    low, high = argument.minimum, argument.maximum
    if low is None and high is None:
        return convert

    def check(text: Any) -> Any:
        value = convert(text)
        if low is not None and value < low:
            raise argparse.ArgumentTypeError(f"must be at least {low:g}, got {value}")
        if high is not None and value > high:
            raise argparse.ArgumentTypeError(f"must be at most {high:g}, got {value}")
        return value

    return check


_TYPED_REFUSAL = N_("takes no value typed on a command line; {hint}")


class _BodyOnly(argparse.Action):
    """Refuse a value typed on a command line; ``_rpc_namespace`` sets it from a body only."""

    def __init__(self, *args: Any, refusal: str = "", **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.refusal = refusal

    def __call__(self, parser: Any, namespace: Any, values: Any, option: Any = None) -> None:
        raise argparse.ArgumentError(self, self.refusal)


def _body_only(hint: str, translate: Callable[[str], str] | None) -> Any:
    """Return the action for a body_only argument; its refusal is said in the surface's language."""
    refusal = translate(_TYPED_REFUSAL) if translate else _TYPED_REFUSAL
    return partial(_BodyOnly, refusal=refusal.replace("{hint}", hint))


def _is_sensitive(argument: CliArgument) -> bool:
    return argument.action == BODY_ONLY or is_secret_key(argument.destination())


def _declare_sensitive(argument: CliArgument) -> None:
    """Tell ``typed_secrets`` this argument's long flags hide their value, when they do."""
    if _is_sensitive(argument):
        declare_flags(argument.flags)


def declare_secret_commands(command: CliCommand, parent: Sequence[str] = ()) -> None:
    """Tell ``typed_secrets`` which commands below *command* have a secret argument.

    Their argv is masked more strictly (every option they do not declare hides its value),
    in an error answer, in the echoed command and in the audit log.
    """
    path = (*parent, command.name)
    if any(_is_sensitive(argument) for argument in command.args):
        declare_command(path, (flag for argument in command.args for flag in argument.flags))
    for child in command.subcommands:
        declare_secret_commands(child, path)


def rpc_parse_error(
    command: CliCommand, exc: Exception, tokens: Sequence[str], words: Sequence[str] = ()
) -> str:
    """Return the message for delegated arguments that were refused, secret values masked.

    *exc* is argparse's error for tokens that did not parse, or the TypeError of a mapping
    value that failed its check. A command with a secret or body_only argument gets a message
    that quotes nothing at all: either text ("invalid choice: 'V'") carries the values. Any
    other command keeps its useful message (a TypeError's text as it is).
    """
    head = f"the delegated arguments for {command.name!r} did not parse"
    secret = known_flags([*words, *tokens]) is not None  # a dotted word names it too
    if secret or any(_is_sensitive(argument) for argument in command.args):
        return f"{head}; no value is shown for this command, see its help ('kdx ... --help')"
    if isinstance(exc, TypeError):
        return str(exc)
    return f"{head}: " + masked_message(str(exc), tokens)


def add_command_arguments(
    parser: Any,
    arguments: Sequence[CliArgument],
    translate: Callable[[str], str] | None = None,
) -> None:
    """Attach declarative arguments to an argparse parser.

    The surface builds the real CLI this way, and so does the chassis when a one-shot client
    forwards its tokens: one declaration, two consumers, no second parser to keep in sync.
    """
    for argument in arguments:
        _declare_sensitive(argument)
        kwargs: dict[str, Any] = {}
        is_positional = all(not str(flag).startswith("-") for flag in argument.flags)
        if argument.help:
            kwargs["help"] = translate(argument.help) if translate else argument.help
        if argument.metavar:
            kwargs["metavar"] = argument.metavar
        if argument.action == BODY_ONLY:
            kwargs.update(action=_body_only(kwargs.get("help", ""), translate), help=SUPPRESS)
        elif argument.action:
            kwargs["action"] = argument.action
        if argument.nargs is not None:
            kwargs["nargs"] = argument.nargs
        if argument.choices:
            kwargs["choices"] = list(argument.choices)
        if argument.action not in _FLAG_ACTIONS and argument.type != "flag":
            # The named type applies to options, positionals and 'append' lists of values.
            kwargs["type"] = _ranged(_TYPE_MAP.get(argument.type, str), argument)
        if is_positional:
            # A positional is mandatory unless its nargs says otherwise, and argparse refuses
            # 'required' for one; only the default is honoured, and only when it carries a
            # value. So 'kdx backup create' with nargs='?' plus a default lands on that default.
            if argument.default is not None:
                kwargs["default"] = argument.default
            parser.add_argument(*argument.flags, **kwargs)
            continue
        if argument.dest:
            kwargs["dest"] = argument.dest
        if argument.required:
            kwargs["required"] = True
        elif argument.default is not None:
            kwargs["default"] = argument.default
        parser.add_argument(*argument.flags, **kwargs)


@dataclass(frozen=True, slots=True)
class CliArgument:
    """One argparse-style argument declared by a module command."""

    flags: tuple[str, ...]
    dest: str | None = None
    metavar: str | None = None
    help: str = ""
    action: str | None = None
    nargs: str | int | None = None
    choices: tuple[str, ...] = ()
    default: Any = None
    type: str = "str"
    required: bool = False
    minimum: float | None = None
    """Smallest accepted number (type int or float); the parser and a GUI slider both honour it."""
    maximum: float | None = None
    step: float | None = None
    """Increment a GUI slider moves in; a hint only, the parser does not enforce it."""

    def __post_init__(self) -> None:
        if not self.flags:
            raise ValueError("a CLI argument needs at least one flag or positional name")
        if (self.minimum is not None or self.maximum is not None) and self.type not in (
            "int",
            "float",
        ):
            raise ValueError(
                f"argument {self.flags[-1]!r} sets a minimum or maximum, which needs type "
                "'int' or 'float'"
            )
        if self.minimum is not None and self.maximum is not None and self.minimum > self.maximum:
            raise ValueError(f"argument {self.flags[-1]!r} has a minimum above its maximum")
        if self.type not in {"str", "int", "float", "path", "flag"}:
            raise ValueError(f"unsupported CLI argument type {self.type!r}")
        if self.required and self.action in _FLAG_ACTIONS:
            raise ValueError(
                f"argument {self.flags[-1]!r} is a boolean flag; a flag is False when "
                "absent, so it is never required"
            )

    @property
    def is_positional(self) -> bool:
        """Return True when every flag is a bare positional name."""
        return all(not str(flag).startswith("-") for flag in self.flags)

    def destination(self) -> str:
        """Return the namespace attribute this argument writes."""
        if self.dest:
            return str(self.dest)
        text = str(self.flags[-1])
        if text.startswith("--"):
            return text[2:].replace("-", "_")
        if text.startswith("-"):
            return text[1:]
        return text.replace("-", "_")


@dataclass(frozen=True, slots=True)
class CliCommand:
    """A command (or command group) contributed to the root CLI surface.

    Two flags say how far a command may travel, and a group's flag covers every
    command below it. 'remote=False' keeps a command on the operator's own terminal:
    the control plane refuses to run it over RPC (an interactive wizard, or anything
    that must not be triggered from another machine). 'danger=True' marks a command
    that changes things - it still runs remotely, but a GUI asks before it does.
    """

    name: str
    help: str = ""
    handler: CliHandler | None = None
    args: tuple[CliArgument, ...] = ()
    subcommands: tuple[CliCommand, ...] = ()
    module_name: str | None = None
    group: str = "module"
    show_in_wizard: bool = True
    remote: bool = True
    danger: bool = False
    role: str = ""
    """The least role a control-plane caller needs: '' means operator, or admin when
    'danger' is set. A group's role covers its children; the strongest one wins."""
    outcome_codes: Mapping[int, str] = field(default_factory=dict, hash=False)
    """Non-zero exit codes that are a normal result, not a failure, with their names:
    ``{10: "NO_WORK", 30: "HELD"}``, each 4-127. An MCP tool reports such a code without
    isError and names it as ``outcome``. A group's codes cover its children; a child may add
    or rename."""

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("a CLI command needs a name")
        if not isinstance(self.outcome_codes, Mapping):
            raise ValueError(
                f"command {self.name!r} gives outcome_codes as "
                f"{type(self.outcome_codes).__name__}; use a mapping of exit code to name"
            )
        for code, label in self.outcome_codes.items():
            if (
                isinstance(code, bool)
                or not isinstance(code, int)
                or not FIRST_OUTCOME_CODE <= code < SIGNAL_EXIT_BASE
            ):
                raise ValueError(
                    f"command {self.name!r} lists outcome code {code!r}; use an exit code "
                    f"{FIRST_OUTCOME_CODE}-{SIGNAL_EXIT_BASE - 1} (1-3 are the chassis's own "
                    f"failures, {SIGNAL_EXIT_BASE} and above a signal)"
                )
            if not isinstance(label, str) or not label.strip():
                raise ValueError(f"command {self.name!r} gives outcome code {code} no name")
        object.__setattr__(self, "outcome_codes", dict(self.outcome_codes))
        if self.role and self.role not in ROLES:
            raise ValueError(
                f"command {self.name!r} asks for role {self.role!r}; use one of {', '.join(ROLES)}"
            )
        if self.handler is None and not self.subcommands:
            raise ValueError(
                f"command {self.name!r} needs either a handler or subcommands to be useful"
            )
        names = [str(child.name) for child in self.subcommands]
        duplicates = sorted({name for name in names if names.count(name) > 1})
        if duplicates:
            raise ValueError(
                f"command {self.name!r} lists duplicate subcommands: {', '.join(duplicates)}"
            )
        for child in self.subcommands:
            if not str(child.name).strip():
                raise ValueError(f"command {self.name!r} has a subcommand with no name")

    @property
    def is_group(self) -> bool:
        """Return True when this command only groups subcommands."""
        return self.handler is None and bool(self.subcommands)

    def declare_secrets(self) -> None:
        """Tell ``typed_secrets`` which of this command's descendants have a secret argument."""
        declare_secret_commands(self)

    def find(self, name: str) -> CliCommand | None:
        """Return the direct child named *name*, or None."""
        cleaned = path_word(name)  # the masking reads a path word the same way
        for child in self.subcommands:
            if child.name == cleaned:
                return child
        return None

    @property
    def depth(self) -> int:
        """Return how deep this command tree goes: a leaf is 1, a group is deeper."""
        if not self.subcommands:
            return 1
        return 1 + max(child.depth for child in self.subcommands)

    @property
    def leaves(self) -> tuple[CliCommand, ...]:
        """Return every runnable command at or below this one, in declaration order."""
        found: list[CliCommand] = []
        for _path, command in self.walk():
            if command.handler is not None:
                found.append(command)
        return tuple(found)

    def walk(self, prefix: str = "") -> Iterator[tuple[str, CliCommand]]:
        """Yield (space-joined path, command) for this node and every node below it."""
        path = f"{prefix} {self.name}".strip()
        yield path, self
        for child in self.subcommands:
            yield from child.walk(path)


@dataclass(slots=True)
class CliRequest:
    """Everything a command handler needs: context, parsed namespace, options."""

    context: CoreContext
    command: str
    namespace: Any = None
    options: Mapping[str, Any] = field(default_factory=dict)
    caller: Caller | None = None
    """The authenticated control-plane identity of an rpc call; None on a local terminal."""

    def option(self, name: str, default: Any = None) -> Any:
        """Return a parsed option value from the namespace, then from *options*."""
        value = getattr(self.namespace, name, None) if self.namespace is not None else None
        if value is None:
            value = self.options.get(name, default)
        return default if value is None else value

    def cancelled(self) -> bool:
        """Return True once the caller asked this command to stop early.

        Only a background job can be cancelled ('kdx jobs cancel', the GUI); everywhere
        else this stays False. A long-running handler checks it between units of work
        and returns as soon as it is safe, saying what was left undone.
        """
        event = self.options.get("cancel") if self.options else None
        return bool(event is not None and event.is_set())

    def flag(self, name: str) -> bool:
        """Return True when a boolean flag was supplied."""
        value = self.option(name, False)
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "y", "on"}
        return bool(value)


@runtime_checkable
class CliSurface(Protocol):
    """Anything that can receive declarative commands: argparse, rich menus, docs."""

    def add_command(self, command: CliCommand) -> None:
        """Attach *command* to this surface."""
        ...


def command_path(prefix: str, command: CliCommand) -> str:
    """Join a rendering prefix with a command name for dotted command labels."""
    return f"{prefix} {command.name}".strip()
