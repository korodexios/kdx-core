"""Calling a module's optional hooks, and its diagnostics only when someone reads them."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from ..exceptions import ModuleContractError, part_failures
from .diagnostics import DiagnosticCheck


def call_hook(module: Any, name: str, logger: Any) -> Any:
    """Call an optional module hook, isolating a broken one from the boot.

    The chassis collects the declarative hooks when a module registers, which is before
    `init(context)` has run: a module that reads its configuration, paths, or logger in
    `ipc_routes()` or `diagnostics()` therefore raises `ModuleContractError` on the first
    pass. That is not a boot failure - the hooks are collected again once `init()` ran - so
    the expected case is logged at debug level and the module keeps its baseline report.
    """
    hook = getattr(module, name, None)
    if not callable(hook):
        return None
    try:
        return hook()
    except ModuleContractError as exc:
        logger.debug(
            f"module hook {name} ran before init(context): {exc}",
            module=getattr(module, "name", "?"),
        )
        return None
    except part_failures() as exc:
        logger.error(
            f"module hook {name} failed: {type(exc).__name__}: {exc}",
            module=getattr(module, "name", "?"),
        )
        return None


def collect_diagnostics(module: Any, name: str, logger: Any) -> tuple[DiagnosticCheck, ...]:
    """Return the diagnostic checks a module contributes to 'kdx doctor'.

    A module queried before `init(context)` that raised `ModuleContractError` contributes no
    checks on that pass; the chassis asks again after `init()` ran.
    """
    declared = call_hook(module, "diagnostics", logger)
    if declared is None:
        return ()
    if isinstance(declared, DiagnosticCheck):
        declared = (declared,)
    checks: list[DiagnosticCheck] = []
    try:
        # A generator runs the module's code while it is iterated, and a hook may return
        # something that is not iterable at all: neither may break a status read.
        for candidate in declared:
            if isinstance(candidate, DiagnosticCheck):
                checks.append(candidate if candidate.module else replace(candidate, module=name))
            else:
                logger.error(
                    f"module {name} reported {candidate!r}, which is not a diagnostic check",
                    module=name,
                )
    except part_failures() as exc:
        logger.error(
            f"module hook diagnostics failed: {type(exc).__name__}: {exc}",
            module=name,
        )
        return ()
    return tuple(checks)


class _Unlogged:
    """The logger of a record built outside a registry: it keeps nothing."""

    def debug(self, message: str, **fields: Any) -> None:
        """Drop a debug line."""

    def error(self, message: str, **fields: Any) -> None:
        """Drop an error line."""


CHECKS_MAX_AGE: float = 30.0
"""Seconds collected checks stay current; a later reader collects them again."""


class CheckCache:
    """One module's diagnostic checks, collected when someone reads them.

    A module's checks may read files, a database or the network, and most commands never
    show them, so the chassis does not run them while it loads: the first reader pays
    ('kdx doctor', 'kdx status', 'kdx modules', the status route, MCP kdx_health). The
    answer is kept for *max_age* seconds, so a daemon polled every second runs them at most
    that often and still sees a state that changed later; `forget()` makes the next reader
    collect them at once (a configuration reload calls it). A reader that passes the
    module's state has them collected again as soon as that state changes: a lifecycle
    step or a failure.

    The hook runs outside the lock: a slow check holds up only the readers that wait for
    its answer, never `forget()`. A hook that reads its own module's checks while they are
    collected gets none instead of waiting for itself, and checks collected across a
    `forget()` are handed to their reader but not kept.
    """

    def __init__(
        self,
        logger: Any = None,
        *,
        max_age: float = CHECKS_MAX_AGE,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._logger = logger if logger is not None else _Unlogged()
        self._max_age = max_age
        self._clock = clock
        self._collected_at = 0.0
        self._state: Any = None
        self._changed = threading.Condition(threading.Lock())
        self._checks: tuple[DiagnosticCheck, ...] | None = None
        self._collector: int | None = None
        self._generation = 0

    def read(self, module: Any, name: str, state: Any = None) -> tuple[DiagnosticCheck, ...]:
        """Return the checks of *module*, running its `diagnostics()` hook when needed.

        They are collected again once older than the cache's age, or when *state* (the
        module's lifecycle state and error) differs from the one they were collected in.
        """
        me = threading.get_ident()
        with self._changed:
            if self._checks is not None and (
                self._clock() - self._collected_at > self._max_age or state != self._state
            ):
                self._checks = None
            while self._checks is None and self._collector is not None:
                if self._collector == me:
                    return ()
                self._changed.wait()
            if self._checks is not None:
                return self._checks
            self._collector = me
            generation = self._generation
        checks: tuple[DiagnosticCheck, ...] = ()
        try:
            checks = collect_diagnostics(module, name, self._logger)
        finally:
            with self._changed:
                self._collector = None
                if generation == self._generation:
                    self._checks = checks
                    self._collected_at = self._clock()
                    self._state = state
                self._changed.notify_all()
        return checks

    def forget(self) -> None:
        """Drop the collected checks; the next `read()` runs the hook again."""
        with self._changed:
            self._checks = None
            self._generation += 1
