"""Exit codes a command declares as results: how an MCP tool and a job report them."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import TYPE_CHECKING, Any

from .cli_contract import CliCommand

if TYPE_CHECKING:
    from .mcp import ToolCall, ToolResult


def outcomes_by_path(commands: Iterable[CliCommand]) -> dict[str, dict[int, str]]:
    """Return each command path's outcome codes, a group's codes merged into its children.

    When two modules declare the same top-level name, the first one is the command that
    runs (the registry shadows the rest), so only its codes count.
    """
    found: dict[str, dict[int, str]] = {}
    seen: set[str] = set()

    def visit(command: CliCommand, path: str, inherited: Mapping[int, str]) -> None:
        codes = {**inherited, **command.outcome_codes}
        found[path] = codes
        for child in command.subcommands:
            visit(child, f"{path} {child.name}", codes)

    for top in commands:
        if top.name in seen:
            continue
        seen.add(top.name)
        visit(top, top.name, {})
    return found


def outcomes_on_path(top: CliCommand, words: Sequence[str]) -> dict[int, str]:
    """Return the outcome codes of the command *words* name, *words[0]* being *top* itself."""
    command: CliCommand | None = top
    codes = dict(top.outcome_codes)
    for word in words[1:]:
        command = command.find(word) if command is not None else None
        codes.update(command.outcome_codes if command is not None else {})
    return codes


def describe_outcomes(outcomes: Mapping[int, str]) -> str:
    """Return the description fragment that lists a command's outcome codes."""
    if not outcomes:
        return ""
    listed = ", ".join(f"{code} {outcomes[code]}" for code in sorted(outcomes))
    return f"; exit codes that are results, not errors: {listed}"


def with_outcome(result: ToolResult, outcomes: Mapping[int, str]) -> ToolResult:
    """Return *result* with a declared outcome code named and not reported as an error.

    Only a result that carries the command's ``exit_code`` qualifies: a call the chassis
    refused, or one the daemon never answered, stays an error whatever its number.
    """
    text, structured, _is_error = result
    if not outcomes or not isinstance(structured, Mapping):
        return result
    code = structured.get("exit_code")
    if isinstance(code, bool) or not isinstance(code, int) or code not in outcomes:
        return result
    return (text, {**structured, "outcome": outcomes[code]}, False)


def reporting_outcomes(call: ToolCall, outcomes: Mapping[int, str]) -> ToolCall:
    """Return *call* reporting the declared *outcomes* as results; unchanged without any."""
    if not outcomes:
        return call

    def wrapped(values: Mapping[str, Any]) -> ToolResult:
        return with_outcome(call(values), outcomes)

    return wrapped
