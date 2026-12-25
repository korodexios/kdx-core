# kdx Chassis - Agent Guide

Dense, contract-first reference for autonomous coding agents and LLMs working on
kdx-core or any project seeded from it. Read this before editing: every
section is a contract, not a suggestion. Human-oriented narrative lives in
[ARCHITECTURE.md](ARCHITECTURE.md), [CLI_REFERENCE.md](CLI_REFERENCE.md), and
[TUTORIAL.md](TUTORIAL.md).

## 0. Facts

| Fact | Value |
| --- | --- |
| Distribution | `kdx-core` |
| Import root | `kdx_core` |
| Console script | `kdx` |
| Version | `0.24.0` (beta while 0.x), core API frozen at `v2` (additive changes only inside v2) |
| Runtime | CPython 3.11+, stdlib first (PyYAML for config, rich for the CLI surface, cryptography for sealed secrets and backups) |
| Config file | `kdx.yml` / `kdx.yaml` / `kdx.json` |
| Env prefix | `KDX_` |
| Mapping defaults | a mapping-valued chassis key is a namespace: `core.env.aliases.NAME` is a valid chassis path |
| Env aliases | both shapes are read at load: the mapping `core.env.aliases.NAME` a project writes in `kdx.yml` and the `NAME=key` list an operator exports as `<PREFIX>_CORE__ENV__ALIASES`; `kdx doctor` prints the effective map |
| Discovery gate | `core.modules.strict_discovery` (default `false`): with `true`, one discovery failure refuses the boot with exit `3` and `kdx doctor` reports it as an error |
| Foreign roots | `core.modules.foreign_roots: []` names the import roots a project ships as an installed distribution (`llmwiki_ext`), so a missing import under one stays an installation hint |

| Project identity | `core.project.name`, `core.project.version`, `core.project.contract_dir` (default `contracts` under the home): one triple, answered from keys the chassis already reads when a project stays silent, and printed identically by `kdx doctor`, `kdx status --json`, and `kdx contracts check` |
| Sentinels | `core.config.sentinels` (default `[]`) and a module's `ConfigField(key=..., sentinel=...)`: a layer carrying a declared token has no opinion, so the value falls through to the layer below and its source reads `inherit sentinel`; `kdx config show` prints `(unset)`, never the token as a value |
| Contracts | the optional `contracts()` hook and `ChassisOptions.project_contracts` declare `path`/`sha256`/`classification`/`merge_policy` rows; `kdx contracts check` hashes them and exits `3` on drift or a missing file, and the chassis rewrites nothing |
| Bootstrap | uv (Astral) first: `uv venv`, `uv sync --extra dev`, `uv run kdx ...`, `uv tool install kdx-core`; `python3 -m venv` + `pip` is the documented fallback |
| Layout | `kernel/` infrastructure, `modules/` pure discovery root, `cli/` thin clients |
| State dir | `var/` (logs, `chassis.ipc`, `chassis.lock`); never committed |
| Instance lock | `var/chassis.lock` in the state dir; a second daemon on the same root exits `1` |
| Named locks | `var/locks/<name>.lock` via `Chassis.acquire_lock(name)` or `context.paths.lock(name)`; released as one unit at shutdown |
| Durable dir | `data/` (`core.paths.durable_dir`): project state that outlives a moved `state_dir` |
| Periodic tasks | `context.schedule(interval_seconds, callback)`: the chassis clock runs them and stops them inside `stop_timeout`; a stop that overruns names the task it is still waiting for |
| Hook ordering | the declarative hooks are read at registration and collected again after `init(context)`; inspection commands initialize discovered modules first |
| Public surface | the package root `__all__`; anything deeper is importable but internal |

### 0.1 Installing and setting up (the agent that does it)

You are expected to install and configure this chassis yourself, so decide from facts, not guesses:
`kdx doctor --json` (environment), `kdx ui doctor --json` (Node, Bun, browsers, display, container
engines), `kdx ui guide --json` (tiers, limits, where each kind of state belongs) and, when
containers are wanted, `kdx container doctor --json`. Then `kdx init NAME --ui none|static|react|vue
[--pm ...] [--container]` (an existing project adopts a tier with `kdx ui add <tier>`). Anything that changes the system outside the project (installing
packages, `/etc/subuid`, sudo) needs an explicit answer from the person: show them the command and
why, let `kdx container fix` ask, never run it for them, and never handle their password. Say what
was skipped or could not be verified. `AGENTS.md` in a repository is the working agreement for the
people and agents *editing* that repository; this guide is the contract for *using* the chassis.

## 1. Golden Rules of the Chassis

1. **Headless first.** The chassis owns lifecycle, discovery, configuration, and
   shutdown. The CLI and any other front end are thin clients of that core: if a
   capability exists only in the GUI or only over HTTP, it is a bug (the terminal comes
   first; the web console is an add-on).
2. **Zero stubs.** No TODO bodies, no `pass` placeholders, no mock returns. If a
   branch exists, it runs - and a test runs it.
3. **Stdlib first.** A new dependency needs a paragraph of justification, not a line.
4. **Precedence is sacred.** CLI > environment (`KDX_*`) >
   `kdx.local.yml` > `kdx.yml` > built-in defaults. Read
   configuration through `LayeredConfig` / `ScopedConfig`, never `os.environ`.
5. **Diagnostics to stderr, UI to stdout.** Modules never write to stdout; the CLI
   owns stdout. Log records, warnings, and tracebacks go to stderr.
6. **Clean shutdown.** Whatever `start()` acquires, `stop()` releases inside
   `core.lifecycle.stop_timeout`. SIGINT exits 130, SIGTERM 143, an operator stop
   (including `POST /api/v1/shutdown`) exits 0. Never surface a `KeyboardInterrupt`
   traceback.
7. **Crash-proof CLI.** Numbered menus, `[default]` in brackets, `while True`
   validation loops, `[✓] [?] [!] [i]` tags, `--yes` plus automatic non-TTY detection.
8. **Discovery is the extension point.** Adding a directory under a module root is the
   intended way to grow the system; `kernel/` never learns a product name.
9. **Verification before claims.** Quote the failing command before and after a fix.
   `make check` is the bar.
10. **uv and ruff are the standard tools.** uv owns Python, the virtualenv, and
    dependencies (`uv sync`, `uv add`, `uv run ...`; commit `uv.lock`); never bare `pip`
    or `python -m venv` when uv is available. ruff is the only linter and formatter
    (`uv run ruff check src tests`, `uv run ruff format src tests`); do not add black,
    flake8, isort, or pylint. The same applies to every project seeded by `kdx init`.
11. **Do not break what works.** Never weaken a check to make it pass (no deleted or
    skipped tests, no blanket `noqa`/`type: ignore`); a bug fix starts with a failing
    regression test; old code is pinned by a test before it changes. One core, many doors:
    logic lives in a module and the CLI, GUI and `/api/v1` all reach it (see
    `kdx conventions`, sections 13, 14 and 16 for a larger GUI).
12. **Park bugs, keep the goal.** A bug that does not block the task goes into
    `docs/BACKLOG.md`, not into the current change. A blocking bug gets its own small fix
    (failing test first, at most three attempts, then ask). Progress lives in
    `docs/STATUS.md`, so a fresh session resumes the original task instead of the detour
    (`kdx conventions`, section 15).

## 2. The Module Contract

A module is any object exposing these seven members (`REQUIRED_MEMBERS`):

| Member | Kind | When the chassis uses it | Notes |
| --- | --- | --- | --- |
| `name` | `str` attribute | discovery, config scope, logger scope | `^[a-z][a-z0-9_]*$`, must equal the directory name |
| `description` | `str` attribute | `kdx modules list` | one sentence |
| `version` | `str` attribute | reports, gating | `^\d+\.\d+\.\d+[A-Za-z0-9._+-]*$` |
| `init(context)` | method | after discovery, before any other hook | receive `CoreContext`; read config here |
| `register_cli(surface)` | method | once, right after `init` | declarative only; no argparse in modules |
| `start()` | method | dependency order, then ascending `priority` | launch background work; return promptly |
| `stop()` | method | reverse order, bounded by `stop_timeout` | release everything `start()` took |

- Subclass `kdx_core.Module` and you inherit real defaults for all seven plus
  `state`, `context`, `started_at`, `stop_timeout`, `require_context()`, `config`,
  `logger`, `bus`, `paths`, `health()`, and `__repr__`.
- Identity is validated at construction: a missing or malformed `name`,
  `description`, or `version` raises `ModuleContractError` immediately.
- `check_contract(candidate) -> list[str]` returns human-readable violations (empty
  when valid); `as_module(candidate)` raises the same information as an exception.
- A foreign object that satisfies the seven members structurally is accepted
  (`ModuleProtocol`); no base class is required.
- `register_cli` runs exactly once per module, during `Chassis.initialize()`, into a
  headless surface: the command tree is kernel state, not argparse state. `kdx` later
  replays those same `CliCommand` objects into its own surface, so an embedded daemon
  (`rag serve` and friends) answers `POST /api/v1/rpc` without importing `cli/entry.py`.
- Lifecycle states: `new` -> `initialized` -> `running` -> `stopped`, with `failed`
  and `disabled` as terminal side doors. A module that raises during a phase is marked
  `failed`, logged, and the chassis keeps booting - one bad plugin never kills the boot.

### 2.1 Optional hooks (Core API v2)

The seven members above are the whole contract. These extra methods are duck-typed
opportunities, never requirements - the chassis `getattr`s them and moves on:

| Hook | Returns | What the chassis does with it |
| --- | --- | --- |
| `config_schema()` | `ConfigSchema`, fields, or a mapping | `kdx config check` and boot validate the module's scoped keys |
| `ipc_routes()` | `IpcRoute` sequence | the control plane answers the module's paths, token-gated per route |
| `diagnostics()` | `DiagnosticCheck` sequence | run when first read (`kdx doctor`, `kdx status`, `kdx modules`, `/api/v1/status`, MCP `kdx_health`), kept 30 s and forgotten on a lifecycle step or a configuration reload; `kdx doctor` prints them and exits `1` when one is an error |
| `workers()` | name -> `Thread` mapping or pairs | supervision watches them; a dead worker marks the module `failed` |
| `check_config_reload(config)` | accept | phase 1 of a reload: return a reason (or raise) to refuse the new scoped config; nothing switches |
| `on_config_reload(config)` | nothing | phase 2: runs with the module's scoped config after `kdx reload` or SIGHUP; raising undoes the reload for every module |

| `contracts()` | `ContractRow` sequence, or mappings of `path`/`sha256`/`classification`/`merge_policy` | `kdx contracts check` hashes each declared file; drift exits `3`, and the chassis never rewrites one |

- `contracts()` answers with rows the chassis can only read: a module that owns no files
  returns `()`, and a row that declares no hash states only that the file must exist.
- A hook that raises is logged and skipped: a broken `diagnostics()` never stops a boot,
  a doctor run, or a reload.
- The chassis reads the declarative hooks when a module registers, which is before
  `init(context)` has run, and collects them again once it has. A hook that needs
  configuration, paths, or its logger therefore answers with an empty or baseline report on
  the first pass - `()`, never an exception - and its real findings appear in `kdx doctor`,
  `kdx config check`, and the control plane after initialization. Registration-time failures
  are logged at debug level for exactly that reason.
- `diagnostics()` is not run while the chassis loads: the first reader of the checks runs it
  and the answer is kept 30 seconds (forgotten at once on a lifecycle step, a failure or a
  configuration reload), so a command that never shows them never pays for them. A check
  may read files or a database; a failure in it is logged when it is read, not at boot.
- `kdx doctor` and `kdx modules show` initialize the discovered modules before asking for
  `diagnostics()` or `health()`: an inspection command never queries a module that has only
  been discovered. `kdx modules show` still records a hook failure as `health_error` rather than
  letting it end the report.
- `kdx doctor` also reports the chassis' own checks (log file, state dirs, stale lock,
  control-plane errors, failing scheduled tasks, abandoned named locks, a declared contract
  file that drifted or went missing, and a module whose own schema declares `enabled` or
  `priority` - keys the chassis owns per module), so a module only contributes what the core
  cannot know.
- Since `v0.2.4` the built-ins report their runtime habits as well as their declarations:
  `system_info` starts a load sampler thread when `modules.system_info.watch_load` is on - the
  default wherever the platform can answer a load average - and hands that thread to
  supervision through `workers()`, so a shipped module's thread is what `kdx doctor` and
  `core.worker.lost` are pointed at. `heartbeat` schedules its ticker instead and reports no
  thread at all: the two hooks answer two different questions and neither is a formality.
- The base class hands over two chassis services without any plumbing: the read-only
  `scheduler` property (declare recurring work in `start()`, see section 16) and
  `context.paths.durable_dir` for files that must survive a moved state directory.
- Since `v0.2.2` the three built-in proof modules declare these hooks themselves -
  `backup_engine` (a seven-key schema, a source-and-destination check, `/api/v1/backup/plan`),
  `heartbeat` (an interval schema and a ticker liveness check), and `system_info` (a two-key
  schema and `/api/v1/system/snapshot`). A new module therefore has three working examples
  inside the package, and `kdx config check` validates three module schemas before a project
  runs its first command.

## 3. Canonical Module Blueprint

Copy this class into `src/<package>/modules/<name>/module.py`. It is executable code,
not pseudocode: a test in the chassis suite boots it against a real `CoreContext`.

```python
"""metrics: the canonical chassis module - config, logging, CLI, threads, events."""

from __future__ import annotations

import json
import threading
import time
from typing import Any

from kdx_core import (
    TAG_NOTE,
    TAG_OK,
    CliArgument,
    CliCommand,
    CliRequest,
    CliSurface,
    CoreContext,
    Event,
    Module,
    Subscription,
)
from kdx_core.cli.render import print_key_values, write_line

METRIC_EVENT = "metrics.sampled"
DEFAULT_INTERVAL = 5.0


class MetricsModule(Module):
    """Samples a counter on a timer and answers 'kdx metrics status'."""

    name = "metrics"
    description = "Samples a counter on a timer and answers 'kdx metrics status'."
    version = "0.1.0"

    def __init__(self) -> None:
        super().__init__()
        self._stop = threading.Event()
        self._worker: threading.Thread | None = None
        self._samples: list[float] = []
        self._beats: list[int] = []
        self._subscription: Subscription | None = None
        self._interval = DEFAULT_INTERVAL

    def init(self, context: CoreContext) -> None:
        """Read scoped config and subscribe before any background work starts."""
        super().init(context)  # stores the context; state -> INITIALIZED
        self._interval = max(0.05, self.config.get_float("interval", DEFAULT_INTERVAL))
        self._subscription = self.bus.subscribe(
            "core.heartbeat", self._on_beat, name="metrics"
        )
        self.logger.debug("metrics configured", interval_seconds=round(self._interval, 3))

    def register_cli(self, surface: CliSurface) -> None:
        """Contribute 'kdx metrics status' to whatever surface is being built."""
        surface.add_command(
            CliCommand(
                name="metrics",
                help="Metrics module utilities.",
                module_name=self.name,
                subcommands=(
                    CliCommand(
                        name="status",
                        help="Print sample counters and the configured interval.",
                        module_name=self.name,
                        handler=_status_command,
                        args=(
                            CliArgument(
                                ("--json",),
                                dest="as_json",
                                action="store_true",
                                help="Emit machine-readable JSON.",
                            ),
                        ),
                    ),
                ),
            )
        )

    def start(self) -> None:
        """Launch the sampler thread; the chassis already marked us RUNNING."""
        super().start()
        self._stop.clear()
        self._worker = threading.Thread(
            target=self._sample_loop, name="kdx-metrics", daemon=True
        )
        self._worker.start()
        self.logger.info(
            "metrics sampler started", interval_seconds=round(self._interval, 3)
        )

    def stop(self) -> None:
        """Release what start() acquired: thread first, then the subscription."""
        self._stop.set()
        worker = self._worker
        self._worker = None
        if worker is not None and worker.is_alive():
            worker.join(timeout=max(0.5, self._interval + 0.5))
        if self._subscription is not None:
            self.bus.unsubscribe(self._subscription)
            self._subscription = None
        super().stop()
        self.logger.info("metrics sampler stopped", samples=len(self._samples))

    def health(self) -> dict[str, Any]:
        """Extend the standard lifecycle block with what an operator cares about."""
        data = super().health()
        data.update(
            {
                "interval_seconds": round(self._interval, 3),
                "samples": len(self._samples),
                "heartbeats_seen": len(self._beats),
                "thread_alive": bool(self._worker and self._worker.is_alive()),
            }
        )
        return data

    def _on_beat(self, event: Event) -> None:
        payload = event.payload if isinstance(event.payload, dict) else {}
        self._beats.append(int(payload.get("tick", 0)))

    def _sample_loop(self) -> None:
        while not self._stop.wait(self._interval):
            self._samples.append(time.monotonic())
            self.bus.publish(
                METRIC_EVENT,
                {"count": len(self._samples), "interval": round(self._interval, 3)},
                source=self.name,
            )


def _status_command(request: CliRequest) -> int:
    """Render counters from the registered instance; return a process exit code."""
    registry = request.context.registry
    record = registry.get("metrics") if registry is not None else None
    if record is None:
        write_line(f"{TAG_NOTE} metrics module is not registered")
        return 0
    health = (
        record.module.health()
        if hasattr(record.module, "health")
        else {"state": record.state.value}
    )
    if request.flag("as_json"):
        write_line(json.dumps(health, sort_keys=True, default=str))
        return 0
    print_key_values(
        [
            ("state", health.get("state", record.state.value)),
            ("interval seconds", health.get("interval_seconds", "-")),
            ("samples", health.get("samples", 0)),
            ("heartbeats seen", health.get("heartbeats_seen", 0)),
            ("thread alive", health.get("thread_alive", False)),
        ]
    )
    write_line(f"{TAG_OK} metrics {record.spec.version} is {record.state.value}")
    return 0


MODULE = MetricsModule()  # the manifest entrypoint: discovery imports this instance
```

What the blueprint proves:

- **Scoped configuration** - `self.config` is rooted at `modules.metrics` and falls
  back to global keys, so `interval` means `modules.metrics.interval`.
- **Namespaced logging** - `self.logger` is namespaced to the module; every record
  carries the module name, and structured kwargs become log fields.
- **Declarative CLI** - `register_cli` adds a command tree; the same data builds
  argparse flags and the interactive wizard menus. Handlers are plain functions
  `CliRequest -> int`.
- **Background execution** - a daemon thread driven by `threading.Event.wait`, so
  `stop()` is a set-then-join with a bounded timeout, never a bare `join()`.
- **Event bus** - subscribes in `init`, publishes from its own thread, and
  unsubscribes in `stop` (a module that outlives its subscription leaks handlers).
- **Health reporting** - `health()` returns a JSON-friendly dict; `kdx modules show`
  and `kdx status` render it verbatim.
- **Discovery handle** - the module-level `MODULE` instance is what the manifest's
  `entrypoint` names.

## 4. Scoped Configuration

`ScopedConfig` getters take a default as the second argument and raise
`ConfigValueError` naming key, value, and source when coercion fails:

| Getter | Accepts | Returns |
| --- | --- | --- |
| `get_str(key, default)` | any scalar | `str` |
| `get_int(key, default)` | digits, `"12"` | `int` |
| `get_float(key, default)` | numeric strings | `float` |
| `get_bool(key, default)` | `true/false`, `yes/no`, `on/off`, `1/0` (case-insensitive) | `bool` |
| `get_bool_opt(key)` | as `get_bool`, but `None` when no layer sets the key | `bool \| None` |
| `get_int_opt` / `get_float_opt` / `get_str_opt` | same tri-state for the other scalars | `T \| None` |
| `get_path(key, default)` | string | resolved `Path` |
| `get_list(key, default)` | list, or comma/newline separated string | `list[str]` |
| `get_mapping(key, default)` | nested block, or a JSON object in one value | `dict[str, Any]` |

- `has(key)`, `keys()`, `child("prefix")`, `source_of(key)`, `origin_of(key)`, and
  `as_dict(redact=True)` are available on the layered view.
- Provenance is per key: `ConfigSource.DEFAULT < FILE < LOCAL < ENV < CLI`.
- Secret-shaped keys (`token`, `secret`, `password`, `api_key`, `access_token`, `dsn`, ...)
  are masked as `***redacted***` by `as_dict(redact=True)` and by `kdx config show`;
  `kdx config show --reveal` is the operator's way to see the real value.
- `core.env.aliases` (plus `kdx --env-alias NAME=core.key`) maps a legacy environment
  variable onto a dotted key. The alias appears in provenance as
  `environment alias NAME`, and a real `KDX_` variable always outranks it.
- A mapping-valued default is a namespace, not a leaf: `core.env.aliases.LEGACY_RUN_MODE` is a
  chassis path, so `kdx config check` accepts the subkeys a project declares under it. Its
  `did you mean` answer stays inside the namespace the typo named - a module's own sibling key
  for a module-scoped typo, and never an unrelated loaded module.
- Module code never sees the `modules.<name>.` prefix; the chassis strips it.

## 5. Namespaced Logging

- `self.logger.info(msg, **fields)` - `debug`, `info`, `warning`, `error`,
  `exception` follow the same shape. Fields are structured kwargs, never f-stringed
  into the message.
- Levels and files: `core.log.level` (console and file),
  `core.log.file_enabled`, `core.log.dir`, `core.log.file`,
  `core.log.max_bytes`, `core.log.backup_count`, `core.log.json`.
- Records go to **stderr**; the CLI owns stdout. `--log-json` emits machine-readable
  lines for shipping.
- A JSON line keeps the types the module passed: a count stays a number, a flag stays a
  boolean, a nested mapping stays a mapping, a list or tuple stays a list. Only what JSON
  cannot hold - a `Path`, an exception, a custom object - is shortened to text, so a shipper
  filters on data instead of parsing strings (`v0.2.3`).

## 6. Event Bus

```python
sub = self.bus.subscribe("core.*.stopped", handler, name="metrics", once=False)
count = self.bus.publish("metrics.sampled", {"count": 1}, source=self.name)
event = self.bus.wait_for("core.heartbeat", timeout=2.0)   # None on timeout
self.bus.unsubscribe(sub)
```

- Patterns are dot-segmented: `*` matches exactly one segment, `**` matches any
  number. `publish` returns how many handlers ran successfully.
- Handlers run **outside** the bus lock, so a handler may subscribe, unsubscribe, or
  publish. Nested publishing is bounded by `max_depth` (default 16).
- Every handler is timed; anything slower than the slow-handler budget shows up in
  `bus.stats()` so a blocking subscriber is visible.
- `history(limit)` returns the ring buffer of recent events; `clear()` empties it.
- `once=True` fires the subscription at most one time. `Subscription.unsubscribe(bus)`
  is the cancel handle.
- Event fields: `name`, `payload`, `source`, `at`, `sequence`, and `age(now=None)`.

## 7. Declarative CLI

**Reserved top-level names.** The chassis owns these verbs: `version`, `doctor`, `logs`,
`init`, `status`, `reload`, `rpc`, `modules`, `module`, `config`, `run`, `contracts`, `wizard`,
`tls`, `users`, `audit`, `jobs`, `events`, `stop`, `service`, `locale`, `playbook`,
`conventions`, `brief`, `proposal`, `reset`, `txn`, `limiter`, `agents`. The built-in modules
own `system`, `queue`, `heartbeat`, `backup`, `ui`, `metrics`, `mcp`, `updates`, `webhooks`, `wiki`. A module that claims any of them (or a name
another module already claimed) is a **collision**: every `kdx` command except `kdx doctor`
fails at once, naming both owners, and `kdx doctor` lists them under `cli-collision` (the report
key is `cli.collisions`). Pick another name; the full current list is `kdx --help`.

`CliCommand` fields: `name`, `help`, `args` (tuple of `CliArgument`), `handler`
(`CliRequest -> int`), `subcommands` (tuple), `module_name`, `group`, `show_in_wizard`,
`remote`, `danger`, `role`, `outcome_codes`.

- `outcome_codes={10: "NO_WORK", 30: "HELD"}` names the non-zero exit codes that are a
  normal result, not a failure. The MCP tool for the command lists them in its description,
  reports such a code without `isError`, and adds `outcome: "HELD"` to the structured
  result. A group's codes cover its children; a child may add or rename one. Codes are
  1-255; a call the chassis refused stays an error.

- `remote=False` keeps a command on the daemon's own terminal: `POST /api/v1/rpc` answers
  `403` and the web console shows it as "terminal" only. Use it for interactive wizards and
  anything that must not be triggered from another machine.
- `danger=True` marks a command that changes files or state. It still runs remotely, but the
  web console asks for a second click first. Both flags set on a group cover every command
  below it.
- A command that reads or writes a path given by the caller must confine it to the project
  when `request.caller` is set (the call came over the control plane); a local terminal call is
  the user's own. `wiki ingest` does so in `modules/wiki/sources.py`, and answers "missing" and
  "not allowed" alike.

`CliArgument` fields: positional `flags` tuple (e.g. `("--json",)` or
`("-n", "--lines")`), `dest`, `metavar`, `type` (`str|int|float|path|flag`),
`action` (`store_true`, `append`), `choices`, `default`, `required`, `help`.
An argument whose `dest` names a secret (`password`, `token`, `api_key` ... - what
`is_secret_key` matches) is a masked field in the console's Commands form: its value travels
only as a named value in the request body, never in `argv`, the preview, saved form values or
a Home button. Make such an argument an optional flag (`--password`), not a positional or a
`required` one, and point people at a `--password-stdin` twin for the terminal. With
`action="body_only"` it is hidden from `--help` and a value typed on a command line (a terminal,
`kdx --remote`, an MCP call) is refused with the argument's `help` as the hint; only the
console form (a named value in the `/api/v1/rpc` body) sets it.

`CliRequest` gives handlers `context` (the `CoreContext`), `command`, `namespace`,
`options`, plus `option(name, default=None)` and `flag(name)` readers, and `cancelled()`,
which turns True once a background job was asked to stop - check it between units of work
and return early (exit `130` is the convention). A handler returns a process exit code;
`0` means success.

- Modules call `surface.add_command(...)` once per command; the chassis builds
  argparse and the wizard from the same tree, so a module command is automatically
  documented and menu-driven.
- `subcommands` nests to any depth, and one tree drives everything: the argparse surface,
  the wizard menus, and `POST /api/v1/rpc` all walk `kdx nestdb index rebuild` the same way and
  report a `LookupError` naming the group that has no such child.
- `CliCommand` refuses a blank name, a duplicate subcommand, and a tree with neither a
  handler nor subcommands - all at construction, not at parse time.
- `CliArgument.required=True` is honoured for options: argparse insists, and the missing
  option exits `2`. It is refused for `store_true`, `count`, and `*_const` actions, because a
  flag is `False` when absent and so is never required.
- A positional argument receives its `default` only when that default is not `None`, so
  `nargs="?"` plus `default="."` lands on `"."` instead of on `None`.

## 8. Module Manifest Reference - `kdx_module.toml`

Optional metadata file inside the module directory. Discovery reads the `[module]`
table and passes `[metadata]` through untouched.

```toml
# kdx_module.toml - read by kdx_core.kernel.discovery
[module]
name = "metrics"              # must equal the directory name; ^[a-z][a-z0-9_]*$
description = "Samples a counter on a timer."   # shown by 'kdx modules list'
version = "0.1.0"             # ^\d+\.\d+\.\d+[A-Za-z0-9._+-]*$
entrypoint = "MODULE"         # dotted path to the instance inside the package
enabled = true                # false => state 'disabled', never started
priority = 100                # int >= 0; lower starts earlier, ties broken by name
depends_on = ["heartbeat"]    # these names must start before this module
requires_core = ">=0.1"       # chassis version gate; unmet => skipped with a reason

[metadata]
tags = ["metrics", "proof-of-concept"]
owner = "kdx"
```

| Key | Type | Default | Effect when wrong |
| --- | --- | --- | --- |
| `name` | str | directory name | mismatch with the directory is a discovery failure |
| `description` | str | "" | blank column in listings |
| `version` | str | `0.0.0` | malformed version is a contract violation |
| `entrypoint` | dotted str | `MODULE` | missing attribute is reported with the file path |
| `enabled` | bool | `true` | `false` records "disabled by manifest or configuration" |
| `priority` | int | `100` | negative raises a manifest error |
| `depends_on` | list[str] | `[]` | a module that names an unknown, failed or cyclic one is not started (`failed`, an error in `kdx doctor`) |
| `requires_core` | specifier | none | unmet gate records "needs core ..." and skips |
| `owner`, `tags` | str, list[str] | none | for people; nothing reads them |
| `[metadata]` | table | `{}` | free-form; never validated, never required |

`kdx doctor` names any other key of `[module]`: a warning when it looks like a misspelled one
(`depend_on`), else a note that data of your own belongs in `[metadata]`.

- No manifest is legal: discovery falls back to the directory name and `MODULE`.
- A manifest that fails to parse, a package that fails to import, and a class that
  breaks the contract all become logged discovery failures - the boot continues.
- `kdx modules list` shows origin (`builtin`, `project`, `path`) and state; `kdx
  modules show <name>` prints the spec plus `health()`.

### 8.1 The module's GUI - the `[ui]` table

A module describes its GUI as **data**; it writes no HTML or JavaScript. Declare a `[ui]`
table in `kdx_module.toml` (or return the same shape from `Module.ui_spec()` when the
declaration depends on code). The chassis validates it and serves one manifest at
`GET /api/v1/ui/manifest` (`kdx ui manifest --json` prints exactly that). The web console, or a
project's own React app, draws a tab for every *loaded* module that declares panels; a module
that is disabled has no tab.

```toml
[ui]
title = "Queue"              # tab label; translated when 'i18n' names a registered domain
order = 40                   # lower comes first; ties by module name
# i18n = "my_domain"         # optional: translate title/help/labels with this domain
# nav = false                # optional: keep the module out of the navigation

[[ui.panels]]
id = "tasks"                 # ^[a-z][a-z0-9_-]*$, unique inside the module
type = "table"              # table | keyvalue | log | text | form | actions | settings | embed | reader
                            # | pages | search | overview | run
title = "Latest tasks"
source = "/api/v1/queue"    # a control-plane route under /api/v1/ (GET)
path = "tasks"              # dotted key into the JSON answer
columns = ["id", "kind", "state"]   # table only; strings or { key, label }
refresh = 5                  # seconds; 0 (default) loads once
# refresh_on = ["queue."]   # bus event name prefixes ("*" = all) that load it again at once
```

**What the module adds to the shell.** Optional keys make the module look like it belongs
there without any front-end code; the built-in shell and both app tiers draw all of them:

```toml
[ui]
icon = "folder"              # home list document folder search task shield chip pulse chart
                             # database bell user play system settings module star help
help = "Your books: search, borrow, return."   # one line: the area's purpose (Home, tooltips)

[[ui.cards]]                 # a Home card: one value from a route; at most 8 per module
id = "overdue"
label = "Books overdue"
source = "/api/v1/library/stats"
path = "overdue"             # dotted key into the answer
kind = "number"              # text | number | bytes | duration | time
states = { "0" = "done", ">0" = "waiting" }  # value or range -> error|waiting|warning|running|ok|done
opens = "loans"              # a panel of this module; a click on the card opens it

[[ui.panels]]
id = "loans"
heading = "Reports"          # panels with one heading are listed together in the side list
terminal = "kdx library loans --json"   # shown under the panel: the same screen in a terminal
```

Write `terminal` on every panel that has a CLI twin: the GUI is an add-on to the terminal, and
this line teaches the person the command. The validator names every mistake with its fix: an
unknown key gets the nearest known one (`'titel' ... did you mean 'title'?`), an unknown icon
falls back to `module` and lists the drawn names, a card without a source, with a duplicate
id or opening a panel the module does not have is dropped and explained. A project seeded with
`kdx init` already declares an icon, help, a Home card, a `keyvalue` panel with its terminal line
and a button, so its own module shows on Home from the first run.

| Panel type | Fields | Draws |
| --- | --- | --- |
| `table` | `source`, `path`, `columns`, `actions`, `detail` | rows of an array of objects, typed cells, per-row buttons |
| `keyvalue` | `source`, `path` | one object as label/value pairs |
| `log` | `source`, `path` | lines of text |
| `overview` | `source`, `path` | is everything all right: one sentence, bars drawn to one scale, the latest events (see below) |
| `run` | `source`, `path`, `cancel`, `retry` | work somebody waits for: a sentence, a bar, the steps in words, the log folded (see below) |
| `text` | `text` | static text |
| `form` | `command`, `args`, `fields` | a form built from the command's declared `CliArgument`s |
| `actions` | `buttons = [{ id, label, command, args, confirm, danger }]` | buttons that run commands |
| `settings` | `module = "name"` or `group = "core.log"` | a typed form of the declared config keys (see 8.2) |
| `embed` | `src = "/player/"`, `height` (120-2000, default 360, or `"fill"`), `bare = true` with `"fill"`: no title bar | a page of a static mount of yours, in a sandboxed same-origin iframe (see below) |
| `reader` | `source`, `path` (default `items`), `item`, `detail`, `empty`, `actions` | a list beside the whole text of the chosen item, its answers in a bar that stays in sight (see below) |
| `pages` | as `reader`; `item.parent` (default `parent`) | a reader whose list is pages under pages, with the path above the text and previous and next below it |
| `search` | as `reader`; the route is asked with `?q=` | one field, results with the matching passage, the chosen one beside them |

An `overview` route answers what `kernel/ui_overview.py` builds; a wrong part raises `OverviewError`
with its name. Bars of one kind share one scale, so 24 GB is twice as long as 12, and every state
is drawn as a word too:

```python
from kdx_core.kernel.ui_overview import bar, event, overview, part

return overview(
    "Card A is nearly full",             # what a person reads first
    state="warning",                     # error | waiting | warning | running | ok | done
    bars=[bar("Card A", 24 * GIB, [part("Model", 18 * GIB, state="running")], kind="bytes")],
    events=[event("Scans waited for memory", at=time.time(), state="waiting")],
)                                        # at=... when the numbers were read, now by default
```

A `run` panel shows one job. Its route answers what `kernel/ui_run.py` builds; `cancel` and `retry`
are commands of yours, and their arguments may name the job (`{id}`) and the failed step (`{step}`).
The screen reads again every 3 s unless `refresh` says otherwise:

```toml
[[ui.panels]]
id = "work"
type = "run"
source = "/api/v1/scans/run"
cancel = { command = "scans cancel", args = { job = "{id}" } }
retry = { command = "scans retry", args = { job = "{id}", step = "{step}" } }
```

```python
from kdx_core.kernel.ui_run import progress, run, step

return run(
    "Reading page 7 of 12",
    [step("load", "Load 12 pages", state="done"),
     step("ocr", "Read the text", state="running", note="page 7 of 12"),   # state="error", reason="..."
     step("build", "Build the document")],                                 # no state: not yet
    job="job-12",
    bar=progress(6, 12, left=300, keeps="Six finished pages stay.", log=last_lines),
)
```

Cancel asks first and says `keeps`; a step in the state `error` stays open with its `reason` and
offers "Try again from here". Give `left` only when there is something to count it from.

**Home** starts with what needs a person, worst first: modules that failed, failed checks and
scheduled tasks, cards in the states `error`, `waiting` or `warning`, cards whose route failed,
areas with such counts. With none it says "Nothing needs you". So give a card `states`: a number
without them never asks for anybody. Cards with 0 or no value are folded, and so are the program's
own numbers; the table of modules is in System. `core.ui.console_home: library/loans`
(`area/panel`, live) puts a screen of yours first on Home, in the console and in the `react` and
`vue` tiers; Home's own overview stays the second screen.

An `embed` panel needs a mount registered with `context.register_static_dir(prefix, dir,
embeddable=True)`; without it the browser refuses to frame the page. A mount that holds files
people upload or export (anything your own code did not write) takes `untrusted=True`: an `.html`
or `.svg` there would otherwise run script with the console's rights. `height = "fill"` gives the page the
whole main area, without a card, and it follows the window; use it for a whole application (the
`vue`, `react` and `static` seeds declare their page this way). Beside the panel's title the
shell draws *Open on its own*, a link to `src` in a new tab. The embedded page gets the
session by message, never in its URL - **embed protocol v1** (`kernel/ui_embed.py`, also in
`kdx ui guide --json` under `embed`):

```text
frame -> host   {type: "kdx-embed-ready"}
host  -> frame  {type: "kdx-embed-token", version: 1, token: "<string>", cookie: <bool>}
```

- `token` non-empty: send it as `X-Kdx-Token`.
- `token` empty and `cookie: true`: the HttpOnly session cookie (`core.ipc.ui_token_cookie`)
  already authenticates same-origin requests; send no header.
- `token` empty and `cookie: false`: nobody is signed in; show a signed-out state.
- Both sides check `event.source` and `event.origin`. Ask once, keep at most one ask open, and
  never retry a token the server already refused (a 401 to it). A page that reads only `token`
  keeps working: `version` and `cookie` are additive.

```js
let asked = false;
window.addEventListener("message", (event) => {
  if (event.source !== window.parent || event.origin !== location.origin) return;
  const data = event.data || {};
  if (data.type !== "kdx-embed-token") return;
  if (data.token) start({ header: data.token });
  else if (data.cookie) start({ header: "" });        // the cookie answers; send no header
  else showSignedOut();
});
if (!asked) { asked = true; window.parent.postMessage({ type: "kdx-embed-ready" }, location.origin); }
```

The app tiers ship this as `askHost()` / `serveEmbed()` in `web/src/kdx/auth.ts`; a static page
can copy the snippet above.

**Signing in from an app.** The same `auth.ts` also signs a person in with a password:
`signInInfo()` reads `GET /api/v1/ui/sign-in` (which ways are allowed, whether the first account
is still to be made and needs the setup code, whether the connection is secure),
`signInWithPassword(name, password, remember)` sets the session cookie,
`createFirstAccount(name, password, code?)` makes the first admin and returns its token once,
and `changePassword(old, next)` changes the person's own password. Each throws a
`SignInError` with the server's message (a `429` carries the wait). The three `POST` routes
take only a JSON body (`Content-Type: application/json`, else `415`); the helpers send it so.
The seeded sign-in screens of the `vue` and `react` tiers use them.

**The words of a `vue` or `react` app.** `t("text")` reads the daemon's catalogue, the words of the
project's modules (they come with the manifest) and the app's own: `src/locales/<language>/app.json`,
`{"Welcome to the shelf": "Vitajte pri poličke"}`. The app's own come first and are there before
anybody signs in, in the browser's language until the daemon says which one the person chose.

**Live panels.** `refresh_on = ["queue.", "player.track"]` on any panel names bus event prefixes;
a renderer reloads the panel when a matching event arrives on `GET /api/v1/ui/events` (the shell
and both app tiers share one stream for all such panels). It works beside `refresh`, needs no
polling, and older renderers ignore it.

Rules the validator enforces (a broken panel is dropped and listed under `issues`; it never
takes the GUI down): a `command` must be a runnable command path (`queue purge`), a `source`
must live under `/api/v1/`, ids are unique, and everything is plain data. Check your work with
`kdx ui manifest` - an empty `issues` list means every panel was accepted.

**The `/ui/` prefix is reserved for the UI.** The console's files are served under `/ui/` and its
own routes under `/api/v1/ui/`; a module that mounts a static directory or a single-page app must
pick another prefix (the `react` and `vue` tiers use `/app/`), so its client routes can never collide with
`/api/v1/` or with the console.

**Typed cells, row actions and detail (table).** A column is a string or a table
`{ key, label, kind, states }`; `kind` is `text` (default), `chip`, `bytes`, `duration` (seconds),
`time` (epoch seconds or an ISO string), `link` (only `http(s)` or a path of the same host is ever
followed), `code` or `media` (a path under a static mount of this daemon, such as
`/takes/a.mp3`: audio and video play, images show, anything else is a link; with the session
cookie the element loads the path itself with Range requests, with a header token the file is
fetched once and played from a blob; another host or an `/api/` path is shown as text), `prose` (human text: wrapped, paragraphs kept at blank lines, clipped at six lines with a keyboard-reachable "more"/"less" button) or `open` (needs `opens = "panel"` or `"module:panel"`: the cell is a button that jumps to that panel; an own-module panel that does not exist is an issue, a target in another module that the shell does not know is drawn as plain text). `bar` draws a number with its length beside the others of the column, `dots` a list of numbers (single runs) as dots on the column's scale with the middle one in digits. A click on a header sorts by that column, up, down and back; that order lasts as long as the window. The inspector names a field by its column `label` when a column names the key (`{ key = "opened_at", label = "Opened" }`); the technical-field fold still goes by the raw key. A card or a `chip` column may colour a number by range: a key `">0"`, `">=5"`, `"<0"` or `"<=-1.5"` (an operator and a number, nothing else) is a range; any other key is an exact value as always. The exact key is tried first (`"0"` wins over `">=0"`), then the first range in the order written that holds; a value that is no number (`"n/a"`, `""`, null, `"12 GB"`) matches no range and has no colour, and a card shows the state's word and icon beside its colour. A `chip` takes `states = { pending = "waiting", failed = "error" }` with the six states, most severe
first: `error`, `waiting`, `warning`, `running`, `ok`, `done` (the same words every project uses, so the
console can count and colour them; a state is never shown by colour alone); common words (`done`,
`failed`, `queued`) get a state without any declaration, and the colours are the renderer's business. `actions = [{ id, label, command, args,
confirm, danger }]` puts buttons in every row; an `args` value may hold `{column}` placeholders
(`args = { id = "{id}" }`, dotted names reach into nested rows) that are filled from that row, and
the command must be a runnable command path like any button. An action with `form = true` opens
the command's form under the table instead of running it: each argument written as `{column}` is
filled from the row and put under the form's "Technical details", the form is titled with the
row's first column, and a person fills only what is left. A secret argument is never filled from a
row, and an argument whose column the row lacks stays visible and empty (`form` and `secret` cannot
be combined). `when = { status = ["open", "stale"] }` on an action draws its button only on rows
whose column holds one of the listed values (compared as text, case matters; at most 8 columns of
16 values; every named column must match). A row that lacks a named column does not get the button;
that is not an error. The row's actions cell is always drawn, so the columns keep their place. A
`when` of another shape is reported and dropped (the button then shows on every row). `detail = { source =
"/api/v1/queue?id={id}", path = "task" }` opens a key/value view of a route from a row. The view draws a long text (over 200 characters or with a line break) as a wrapped, scrolling block and folds a list or object away; `kinds = { body = "text", title = "line" }` in `detail` forces one field either way.

`kinds = { body = "markdown" }` draws that field as Markdown, `time` and `code` draw it as such a
column does (`kinds = { at = "time" }`).

**Texts to read and answer (`reader`).** Notes, proposals, messages or translated pages do not fit a
table: use a `reader`. The list stands on the left, the text beside it; where the screen has under
700 px of its own (a phone, a narrow pane) they are two screens with a way back. The module sends data only:

```toml
[[ui.panels]]
id = "review"
type = "reader"
title = "Review"
source = "/api/v1/desk/notes"
detail = { source = "/api/v1/desk/note?id={id}" }   # required: the text of one item
empty = "Nothing waits for you"                     # the sentence of an empty list

[[ui.panels.actions]]        # the keys of a row action (when, form, fields), plus ask and done
id = "approve"
label = "Approve"
command = "desk decide"
args = { id = "{id}", answer = "yes" }
confirm = true
ask = "Write it to the wiki?"        # the question, asked in the bar
done = "The note is in the wiki."    # said once the command succeeded
```

A command with `outcome_codes` ends as done for each of them, also as a background job (`outcome` in its
answer names the code). `done` may then be a table by that name, `SUCCESS` for a plain end:
`done = { SUCCESS = "The note is in the wiki.", HELD = "It waits for a second person." }`.

A link in the text to another item needs its place said by the module:
`document(text, links={"seal.md": "desk/library/7", "Seal": "desk/library/7"})` makes a Markdown link to `seal.md`
and `[[Seal]]` open that item (`area/panel` or `area/panel/item` of this console). An address that is
not named stays words, so a text nobody checked cannot send a person anywhere by itself.

```python
from kdx_core.kernel.ui_reader import document, item, items_payload

def notes(self, request):            # GET /api/v1/desk/notes
    return items_payload(
        item(n.id, n.title, note=n.first_line, by=n.author, at=n.epoch, state="waiting")
        for n in self.waiting()
    )

def note(self, request):             # GET /api/v1/desk/note?id=
    return document(self.text(request.argument("id")), warning="")   # kind="text": as written
```

- The helpers raise `ReaderError` on two items with one id, an unknown state, more than 2000 items or a
  text over 2,000,000 characters. `state` is `error`, `waiting`, `warning`, `running`, `ok` or `done`
  and is always drawn with its word.
- A route that answers in another shape needs no change: `item = { key = "ref", title = "name",
  state = "status", states = { open = "waiting" } }` names its columns, `path` the list, and `detail`
  takes `path` and `kind` (`markdown`, the default, or `text`).
- The first action without `danger` is the one coloured button. A `danger` action stands apart and
  always asks. `secret` is not read here; use `form = true`. After an answer the screen says what
  happened and offers the next item; a refusal is shown in the command's own words.
- The open item is in the address (`#/desk/review/<id>`), so a link opens it and Back returns. `J` and
  `K` move through the list; the filter ignores case and accents.
- Markdown is drawn from DOM nodes: HTML in the text stays text, no picture is loaded, only `http(s)`
  links work.

**Pages in a structure (`pages`).** A handbook, a wiki, the documents of a project: a reader whose items
name the page they are under. The list folds like a tree, the path stands above the text, previous and
next below it in reading order. Everything said about the `reader` holds, `actions` may be left out:

```toml
[[ui.panels]]
id = "handbook"
type = "pages"
source = "/api/v1/shop/pages"
detail = { source = "/api/v1/shop/page?id={id}" }
```

```python
from kdx_core.kernel.ui_pages import document, page, pages_payload

def pages(self, request):            # GET /api/v1/shop/pages, in reading order
    return pages_payload([
        page("pumps", "Pumps"),
        page("seal", "Change the seal", parent="pumps"),
    ])
```

`pages_payload` refuses a parent that is not there and a page under itself. Another column than
`parent` is named by `item = { parent = "above" }`. Up to 60 pages start unfolded, more start folded.
This is not the tree of `[[ui.sections]]`: that one belongs to the side list and is read branch by branch.

**One field and results (`search`).** A reader whose list answers a question. The route is asked with
`?q=` while a person writes, the words are marked in the results, and a result opens beside them:

```toml
[[ui.panels]]
id = "find"
type = "search"
source = "/api/v1/shop/find"                        # asked with ?q=<what the person wrote>
detail = { source = "/api/v1/shop/page?id={id}" }
empty = "Write what you look for"                   # before a question
```

```python
from kdx_core.kernel.ui_search import find_in

def find(self, request):             # GET /api/v1/shop/find?q=
    return find_in(str(request.argument("q") or ""), self.texts())   # {"id", "title", "text"}
```

- `find_in` wants every word, ignores case and accents, puts matches in the title first and answers the
  passage around the match, at most 50 results. It reads every text on every question: with thousands of long
  ones answer from an index of your own, with `items_payload` and the passage in `note`.
- A link to a result works before anything was asked. `document(text, title="Pumps")` gives it its name.
- In all three a first Markdown heading that repeats the title is not shown twice.

**A page of your own without a build.** `/api/v1/ui/client.js` is an ES module with what such a page
needs from the daemon; inside an `embed` panel it does the handshake by itself:

```js
import { connect, api, file, run, signIn, signOut, markdown, count, timed } from "/api/v1/ui/client.js";
const me = await connect();                       // { name, role }, or null: show a sign-in form
const { items } = await api("/api/v1/desk/notes");           // throws an ApiError with .status
const said = await run("desk decide", ["n1", "yes"]);        // { ok, output }, a refusal too
const { blob, name } = await file("/api/v1/desk/report");    // a picture or a PDF behind the sign-in
document.querySelector("main").replaceChildren(markdown("# Hello"));   // DOM nodes, never HTML
count("desk", "export", { words: { format: "pdf" } });       // a declared event, see 8.3
const list = await timed("desk", "load", () => api("/api/v1/desk/notes"));   // how long, and how it ended
```

`/api/v1/ui/markdown.js` is the Markdown part alone, a plain script that sets `kdxMarkdown.draw(text, title)`.

**The selected node.** A panel `source` (and a `detail` source, form `args` or button `args`) may hold `{node}`: the shell fills it with the id of the tree node chosen in the side list (URL-encoded in a route, empty until one is chosen) and draws the panel again when the choice changes, so `source = "/api/v1/kb/list?under={node}"` filters a table by the folder that was clicked. It is the only placeholder a panel `source` may hold.

**Choices and widgets (form).** `[ui.panels.fields.<argument>]` says how one argument of the
command is drawn: `choices_from = "/api/v1/models"` with `path`, `value`, `text` fills a select
from a route (`value` and `text` name the keys of each item that give the option's value and its
visible text; `text` is required, `label` is only the field's caption); `kind = "textarea"` (with `rows`), `"number"`, `"slider"` or `"select"`. A number's
`min`, `max` and `step` come from the command's own `CliArgument(minimum=, maximum=, step=)`,
which the parser enforces too, so the terminal and the form refuse the same values. A field without `label` is headed by its argument name in words (`note_text` becomes "Note text"), in the module's messages first; the flag shows only in "Same in a terminal". The words come from the argument name, so a module translates them in its own catalogue (`msgid "Note text"`); the console's catalogue only knows the words of the core's own forms. `as_json` is headed "JSON output". Password inputs take up to 1024 characters, as the server does. File upload
is not part of this release.

**Forms for people (`hidden`, `label`).** Commands are made for terminals and agents; a form is
for a person. In `[ui.panels.fields.<argument>]`, and in a row action's own `fields` (an action
with `form = true`), `label = "Why"` replaces the flag as the field's name (translated with the
module's `i18n` domain, like every visible string) and `hidden = true` folds the argument under
"Technical details", where it stays reachable. `--json` (`as_json`) is folded in every form unless
the panel says `hidden = false`. A required argument that is hidden and left empty is named when
the person presses Run ("--actor is required."), its fold opens and nothing runs. "Same in a
terminal" always shows every flag that has a value. Example:
`actions = [{ id = "reject", label = "Reject", command = "tickets reject", form = true,
args = { ticket = "{id}" }, fields = { note = { kind = "textarea", label = "Why" },
actor = { hidden = true } } }]`. Unknown keys of a field table are reported with a hint.

**Module words in the page language (`messages`, `request_locale`).** With an `i18n` domain the
module's manifest entry carries `messages` (`{msgid: msgstr}` of the page language, only when the
domain has a catalogue for it). The shell reads the module's chip values, the keys of a details
view and the help of a command argument in that module's forms from it first, then from its own
catalogue; a word nobody translated stays as written. A module route learns the page's language
with `request_locale(context, request, domain)` from `kdx_core.kernel`: `?locale=`, else the
request's `Accept-Language` matched against the locales of *domain* (the shell sends the person's
page language on every call), else a `core.locale` that someone set (the default for people who
chose nothing), else the chassis language;
`translate(message, domain, locale, context)` answers in it (the source text when missing). In a
command, `ntr(one, many, n)` counts and `said()` marks the text of an error
(`from kdx_core.said import said`): docs/TRANSLATING.md.
Called outside the shell's `api()` (`fetch`, `curl`), a module route gets the caller's own
browser `Accept-Language` before `core.locale`; the page routes put `core.locale` above the raw
header.

### 8.2 Settings: `kdx config set|unset|schema` and the `settings` panel

A project that wants a Settings tab declares nothing but `type = "settings"` and `module = "name"`
(or `group = "core.log"`); the console draws a switch, select or number per declared key from
`GET /api/v1/ui/config/schema` and saves through `POST /api/v1/ui/config/edit` (role `admin`,
written to the audit log). What a person changed is listed first, old value and new, and nothing is
written before Save. The terminal does the same without a browser:

```bash
kdx config schema --module heartbeat --json   # type, default, choices, secret, live, value, layer
kdx config set modules.heartbeat.interval 2   # or: kdx config set interval 2 --module heartbeat
kdx config unset modules.heartbeat.interval   # the layer below applies again
```

Rules: only the **local layer** (`kdx.local.yml`) is written - never `kdx.yml`, never `.env`; a
**secret** (declared `secret=True`, or named like one) is refused, secrets keep the `.env` recipe;
a key must be declared (by the chassis or a module's `ConfigField`) and the value must pass that
declaration - type, `choices`, and `minimum`/`maximum` - or nothing is written, and the error
names the field's description and choices. A running daemon reloads at once and reports per key
`live` (the module handled `on_config_reload`, or declared `ConfigField(live=True)`), `restart`
(read at boot; `ConfigField(live=False)`, or a module without a reload hook) or `shadowed` (the
environment or the command line still wins over the file). Comments in a hand-edited
`kdx.local.yml` do not survive a rewrite, which is why only that machine-local file is touched.

A `ConfigField` may carry a `label`: what a person calls the setting, shown instead of the key.
`label` and `description` are translated through the module's `[ui] i18n` domain, and
`kdx locale extract` collects both. **Settings made of stored rows** (an address or a secret per
row of the module's database): `config_schema()` may read the rows, it is asked again whenever
settings are listed or edited, so a row added a moment ago has its keys without a restart. Before
the module has its context it must answer with the fixed keys only. **A module changes its own
settings** with its scope, from a route or a command alike:

```python
scope.save_settings({"pace": 5}, unset=("old",), caller=request.caller)   # {"reloaded": True, "keys": [...]}
```

The same checks, sealing, audit and reload as `kdx config set`; a wrong value raises
`ConfigEditError` and nothing is written; keys of the core or of another module are refused.

**Choosing a GUI tier.** Start with no GUI files: the built-in console already draws every
module's `[ui]` panels. Run `kdx ui guide --json` for the tiers and when to pick each, and
`kdx ui doctor --json` for what this machine can run (Node, Bun, browsers, a display). Create a
project with `kdx init NAME --ui none|static|react|vue [--pm npm|bun|pnpm]`, or give an existing
project a tier with `kdx ui add static|react|vue [--pm ...] [--dry-run]` (the same files, never
overwriting one). Record the choice in `docs/BRIEF.md`, and test headless first: assert `kdx ui
manifest --json` and the HTTP answers (`static`), or run Vitest and Playwright headless (`react`,
`vue`); run a headed check only when `doctor` reports a display. The app tiers draw the same
manifest as the built-in console, so a module's `[ui]` table needs no framework code; override a
single panel with `overridePanel()`.

**The app tiers share one client.** `web/src/kdx/` is identical in `react` and `vue` (only the
panel drawing differs): `api()`, `manifest()`, `prefs()`; the auth rules (the token header only
while a token is held; a 401 to a request that carried it drops that token and retries once on
the session cookie; `#token=` read once and removed from the address; the embed handshake);
`events()` / `onTopics()` for `refresh_on`; media cells; and the console's own rules for bubbles
(`counts.ts`), rows by state (`states.ts`), row buttons and forms filled from a row (`rowactions.ts`),
technical details (`technical.ts`) and status colours (`statelook.ts`). The tiers read the same manifest
keys (`counts`, `status`, `actions`, `detail`, `technical`, `technical_fields`) and the same preferences
(`layout.views`, `settings.states`, `settings.technical`), so a table declared once looks and works the
same in both. `testing.ts` is a made-up daemon for your component tests. Keep project code out of
`web/src/kdx/`. After a route changes, `kdx ui types --out web/src/kdx/schema.ts` regenerates the route types from the
daemon's `/api/v1/schema`; name routes with `route("/api/v1/...")` and a removed route fails the
type check (`--check` exits 1 on a stale file, for CI).

**Run `kdx ui test` before you say a GUI change is done.** It runs the manifest check, the web
app's type check, component tests and headless e2e, and with `--headed` a visible-window run when
`kdx ui doctor` reports a display; steps that cannot run here come back `skipped` with the reason,
so say so in your report instead of claiming they passed. `--json` gives you every step.

**Containers.** `kdx init NAME --container` adds a Dockerfile, `compose.yaml` and `.dockerignore`
(Docker and Podman). Rules an agent must not break: the control plane must stay token-protected
whenever it listens beyond the loopback (`KDX_TOKEN` is required by compose), the host port is
published on `127.0.0.1` only, durable state lives in the `/app/data` volume, and the project's
modules are found through `src/<package>/modules`, so the image keeps `src/`. Build and run the
image on a machine with Docker before you say the container works; `kdx ui doctor` lists the
engines found. Verified: Docker with Linux containers on a Debian host and Docker Desktop on Windows
(Linux engine), and rootless Podman 5.4 on Debian 13 inside an LXC (build and run with `--network=host`
when `/dev/net/tun` is missing). Podman compose providers were not tried; Windows containers (the Windows
engine) are not supported - the image is Linux. `docker compose down -v` deletes the state volumes.
Verify portability with `scripts/distro-check.sh` (see `docs/CLI_REFERENCE.md`).

**User ids are read, never assumed, and never changed for you.** Run `kdx container doctor --json`
before touching container or rootless-engine setup: it reports the uid/gid, the id mapping of the
namespace, `/etc/subuid` ranges and engines. Do not hard-code uid 1000, do not edit `/etc/subuid`,
`/etc/passwd` or an existing account, and do not reuse an id another user or service owns; if the
doctor proposes a range, show the command to the person and let them run it. `kdx container fix` is the only way the chassis changes system ids: it explains why sudo is needed, shows
the commands and asks first - never run it for the person, let them answer. `kdx container env
--write` adds `KDX_UID`/`KDX_GID` to `.env` without overwriting existing keys.

**Known limits - read before you build.** `kdx ui guide --json` lists them under `notes`; they are
also in the seeded `web/README.md`. In short: an app tier only *reads* the saved layout
(renaming, hiding and shortcut buttons are edited in the built-in console or with `kdx ui prefs
patch`); npm, pnpm 12 and bun 1.4 were verified by hand on Linux, but the chassis tests run none
of them (run typecheck and tests first; with pnpm the seeded `web/pnpm-workspace.yaml` allows
esbuild's build script); a newer npm may
block esbuild's install script (`npm install-scripts approve esbuild`); `<pm> run e2e` starts the
project's daemon with `uv run`, so run `uv sync --extra dev` first; and the browser setting for
Playwright comes from `kdx ui doctor` (`recommended`: `PW_CHANNEL=chrome|msedge`, or `npx
playwright install chromium`, plus `PW_HEADED=1` only when a display exists). The `static` tier's
`web/` is served at `/app/` by the seeded `web_app` module on the daemon's own port; the page
calls `/api/v1/*` on that origin (another origin, such as a separate dev server, is refused).

**What the person using the GUI can change** is stored per user on the daemon
(`data/ui/prefs-<user>.json`, `GET/PUT/PATCH/DELETE /api/v1/ui/prefs`, `kdx ui prefs
show|patch|reset`): relabel, hide or reorder a tab or panel (`nav`, `panels`), their own
buttons (`buttons`: a label that runs a known command), the last values typed into each form
(`values`, restored next time), values they pinned on purpose (`defaults`, restored by
"Restore defaults" and kept by `kdx ui prefs reset`), and interface `settings` (`locale`,
`theme`, `last_tab`, `density`). The manifest is only the default; never put per-person
state in a module's `[ui]`.

**Row status, counts and technical fields** (table panels; the shell draws them):
`status = { column = "state", map = { pending = "waiting" }, since = "created" }` names the
column that holds a row's state (`map` turns your words into the six states; `since` is an
optional time column); `counts = "/api/v1/library/loans/counts"` is a route answering
`{"<state>": <int>}` (also allowed on `[ui]`); `technical = ["checksum", "*_key"]` and
`show = ["owner_id"]` (table, keyvalue and `detail`) list field names or globs folded under
"Technical details" or kept visible; `id`, `*_id`, `hash`, `*_hash`, `etag`, `rev`,
`revision` and `sha*` are technical by default, and so is any value that looks like a hash (hex
or base64, 32 or more characters). `show` always wins over those defaults, so
show = ["id"] keeps a default-technical field visible
(on a table, a keyvalue or a `detail`). Names match without regard to case. The manifest carries the
default patterns and the chosen fields as `technical_fields = { patterns, show }`, so a renderer
never keeps its own list. An admin can show one field to everyone from the fold ("Show to
everyone"), which appends `area/panel:field` to `core.ui.show_fields`; a person can keep every
technical field open for themselves (Settings, Look: `settings.technical = "shown"`). A person may recolour each state, choose which of `error`, `waiting`, `warning`, `running` show as bubbles
(never `ok` or `done`) and whether a bubble shows a number or a dot (Settings, Look, Status colours:
`settings.states = { colors, bubbles, bubble_style }`, `kdx ui look --state-color`; a colour needs 3:1
on the panel of the theme the person uses - a light and a dark one when it follows the system - and
is refused naming the ratio; after a theme switch a colour too faint on the new theme is not applied
and the core's default shows (an installed custom theme counts with its own panel, a theme name
that is not installed counts as the system, in the daemon and in the browser alike); the icon of each state stays, so colour is never the only sign). The fold is
a native `<details>`: nothing is lost, every value in it can be selected or copied. A column or
state that does not exist, a name in both lists or a counts route outside `/api/v1/` is listed
under `issues`.

A table that declares `status` gets a small **View** menu above it. Rows are drawn exactly as
the module declared them until a person asks otherwise there: "Colour rows by state" and an
order (`original`; `waiting_first`: most severe state first; `oldest_first`: rows not yet
`ok` or `done`, oldest `since` first - offered only when `status` names `since`). The choice is that person's alone, kept per panel in prefs `layout.views`, and the
terminal twin is `kdx ui layout set --panel AREA/PANEL --highlight on --sort waiting_first`.
Sorting reorders only the rows already loaded; it never changes the route's order or paging.
The personal look - status colours, bubbles, number or dot, technical fields always open - is
`kdx ui look` (`--state-color`, `--bubbles`, `--bubble-style`, `--states-reset`,
`--technical always|fold`).

**For a window with a ribbon, side list, bottom panel and inspector** (a shell), a module's
`[ui]` may also say `position = "bottom"` and `counts = "/api/v1/..."` (its ribbon entry;
the route answers `{"<state>": <int>}`),
declare `[[ui.sections]]` (`id`, `title`, `tree` route, `empty` text: one collapsible tree each
in the side list), and mark a panel `dock = "bottom"` or `locked = true`. A tree route answers
`{"nodes": [...]}` built with `kernel/ui_tree.py` (`id`, `label`, `meta`, `state`,
`has_children`, `opens`); a node with `has_children` is asked again with `?parent=<id>`. A long list ends with a marker node `{"id": "more.100", "label": "Load more (40)", "more": true, "next": "100"}`; the shell shows it as a button and asks the same route again with `?after=<next>`, appending the answer (`page_nodes(items, after=..., size=...)` builds a page and its marker; a page still holds at most 500 nodes). Below 700 px the shell is a phone layout: the areas are one row above the content (System and Settings included), the side list slides over the screen and has a back button, theme and language are under Settings, targets are at least 40 px high. The
person's window shape lives in prefs `layout` (`sizes`, `hidden`, `ribbon`, `split`, `tabs` - off unless set to `on`, `side_list`, `open`, `area`;
`kdx ui layout show|set|reset`). Colours are one token set: `GET /api/v1/ui/theme` returns the
active theme's tokens and a `:root` rule with `--kdx-*` variables plus the older aliases
(`--fg`, `--muted`, `--acc` ...); a theme is a `.css` or `.json` file in `<root>/themes/` or
`data/ui/themes/` (`kdx ui theme list|show|set|check`, contrast AA 4.5:1 or AAA 7:1). See
"Themes for your own page" below. The ribbon
icon is a name from a general set a module puts in `[ui] icon` (`home`, `list`, `document`,
`folder`, `search`, `task`, `shield`, `chip`, `pulse`, `chart`, `database`, `bell`, `user`,
`play`; an unknown name draws a neutral one). The shell has a command palette (`Ctrl+K`), a
shortcut sheet (`?`), a split main surface (the backslash key with `Ctrl`) and a language selector; its texts come
from the `kdx-web` catalogue, in the person's chosen language, else a `core.locale`
someone set, else the browser's language (`docs/TRANSLATING.md`). The core names no project: a project adapts the shell
through its own `[ui]`, themes and layout.

**How many menus.** `core.ui.frame` is the project's choice, for the console and for the `react` and
`vue` tiers alike (the manifest carries it as `frame`; `menusOf()` in `web/src/kdx/frame.ts` holds
the rules). It applies without a restart:

| `core.ui.frame` | Areas | Items of the area | Good for |
| --- | --- | --- | --- |
| `two` (default) | a menu on the left | a second menu beside it | many areas with many screens |
| `one` | a menu on the left | chips above the content | a few screens in each area |
| `tabs` | a row above the content | chips under it | few areas, wide tables |
| `none` | - | - | one screen over the whole window, a wall display; the button in the corner opens the search, which leads everywhere |

- The second menu hides by itself while it would hold one item and returns with the second one, also
  when a module brings it while the page is open. `core.ui.side_list: always` keeps it for the
  project; a person decides for themselves in the View menu, in Settings or with
  `kdx ui layout set --side-list always|auto`.
- In `one` and `tabs` an area with trees (`[[ui.sections]]`) or more than ten screens keeps the list.
- On a phone every frame has the row of areas above the content, `none` too.
- With `none` the page of the `react` and `vue` tiers has no corner button: Home lists the areas, and an
  address such as `#/orders/open` opens one screen.
- `bare = true` on an `embed` panel with `height = "fill"` drops the title bar above a page that names
  itself; its buttons move to the View menu.

**Three layers, each usable alone.** 1. The data: routes, commands, events, sign-in. 2. The look:
`theme.css` and `ui.css`, plain stylesheets for any page. 3. The console, the window drawn from the
manifest. `core.ui.console: false` turns off the third: `/ui/` answers `404`, `kdx ui` and the sign-in
links open the page of `core.ui.home`, and themes, sign-in, preferences, routes and commands stay as
they are. The templates of `kdx init --ui` sign people in by themselves; a page of yours trades the
code of a `#login=<code>` address with `POST /api/v1/ui/login`. The first account comes from
`kdx users add NAME --role admin --password`. It is a switch for the page, not a lock: who may read the
status, the logs and the configuration is `core.ui.console_role`.

**Themes for your own page.** A page follows the theme with one line in its `<head>`, no script,
colours before the first paint, also before anybody signed in:

```html
<link rel="stylesheet" href="/api/v1/ui/theme.css">
```

`GET /api/v1/ui/theme.css` is the signed-in person's theme, else the project's. It holds the
tokens only and is never kept by a shared cache. Built in are `graphite`, `light`, `contrast`, `amber` and
`amber-light` (neutral grey that does not tint pictures, amber accent).

- The project's own pair: `modules.web_console.theme` (dark systems, default `graphite`) and
  `modules.web_console.theme_light` (default `light`). A person's own choice wins.
- Tokens: `bg`, `panel`, `sel`, `text`, `muted`, `line`, `accent`, `on-accent`, `ok`, `waiting`,
  `warning`, `error`, `running`. Optional in a theme file, always present in the stylesheet:
  `raise` (a surface above a panel), `love` (a favourite), `veil` (behind a dialog, may be
  see-through), `radius` (a length up to `48px` or `3rem`), `font`, `font-size`, `btn-radius`,
  `btn-weight`, `btn-border` and `shadow`. The console, the templates and `ui.css` take every corner,
  text size and shadow from these, so one theme file changes the whole look.
- `<link rel="stylesheet" href="/api/v1/ui/ui.css">` after it brings ready parts for any page, no script:
  `kdx-page`, `kdx-btn` (`-main`, `-danger`), `kdx-chip` (`-ok`, `-waiting`, `-warning`, `-error`,
  `-running`), `kdx-card`, `kdx-raised`, `kdx-list` with `kdx-row`, `kdx-bar` with `kdx-grow`,
  `kdx-field`, `kdx-muted`.
- Write `var(--kdx-accent, #a78bfa)`, with a fallback, never a colour of your own. A page with its
  own names maps them once: `--accent: var(--kdx-accent, #f2a950)`.
- `kdx ui theme check --page web/src` lists the colours, corners, text sizes and fonts a page still
  writes by hand. It is a note,
  not an error: a chart or a print sheet may need its own.

### 8.3 Statistics of use: `[events.NAME]` and `scope.count`

`insights` counts for the person who runs the application, and only after they turned it on. Commands, areas, forms
and searches of the console are counted without any work of yours. Declare what else is worth knowing:

```toml
[events.export]
text = "A list was exported"             # the sentence a person reads; needed
words = { format = ["pdf", "csv"] }      # at most 4 properties, each with 1-24 listed words
```

```python
scope.count("export", seconds=2.4, ended="done", format="pdf")
```

- `ended` is `done`, `refused`, `failed`, `cancelled` or `left`. While the statistics are off the call does nothing,
  so never ask first. An event nobody declared, or a word that is not listed, is not counted.
- There is no field for free text. Never work a name, a path, an id or an error message into a listed word.
- A page uses `count()` and `timed()` of `client.js`, the Vue and React templates the same two of `./kdx`.
- To let people send you their sums and messages, put your own values into the project's `kdx.yml`. Sending stays off;
  the person sees the exact JSON and turns it on:

```yaml
modules:
  insights:
    app: desk                                              # the name your sums are sent under
    author_address: https://stats.example.org/api/v1/insights-in   # a daemon with insights_receiver.accept
    issues: owner/name                                     # or a GitHub repository, for messages only
```

- Never turn `level`, `to_author` or `to_own` on for the person, in a template, an installer or a script. If you
  receive sums, say in your application's privacy notice what comes, for what, how long you keep it and who to ask.

## 9. Configuration Precedence and Discovery

Five layers, lowest to highest: **defaults -> `kdx.yml` -> `kdx.local.yml` ->
environment (`.env` then process env) -> CLI overrides**.

- Candidate order at the root: `kdx.yml`, `kdx.yaml`, `kdx.json`.
  The first hit wins; the rest are ignored.
- Local override candidates: `kdx.local.yml`, `kdx.local.yaml`, `kdx.local.json`.
  Gitignored by the seed template.
- Environment mapping: strip the prefix, split nesting on `__`, lower-case, map `-`
  to `_`. The prefix is `KDX_`. A custom `core.env.prefix` (e.g. `MYAPP`) means exactly `MYAPP_`.
- Root discovery walks upward from the current directory looking for
  `pyproject.toml` with a `[project]` table, `pyproject.toml`, `kdx_module.toml`,
  or any config candidate; `.kdx-root` stops the walk explicitly.
- Environment overrides: `KDX_HOME`, `KDX_CONFIG`, `KDX_ENV_FILE`, `KDX_TRACEBACK`.
- Secrets: never read `os.environ` in a module; a value that came from the
  environment must be visible in `kdx config show` provenance.
- Secrets outside the repository: keep keys in a `.env` file that is not versioned and
  point the chassis at it with `kdx --env-file /path/to/.env ...` or
  `KDX_ENV_FILE=/path/to/.env` (an absolute path may live anywhere, e.g. in the
  operator's home directory; a relative one is anchored at the project root). A line
  `KDX_MODULES__RESEARCH__API_KEY=...` becomes `modules.research.api_key`, so the module
  reads it with `self.config.get_str("api_key")`; `kdx config show` masks any key
  named like `token`, `secret`, `password` or `api_key` and names the file it came
  from. Nothing reaches `kdx.local.yml`, and `kdx init` seeds `.env.example` with the
  same recipe.
- Environment aliases: `core.env.aliases` maps a legacy variable name to the canonical
  key it feeds, and both shapes are read at load - the mapping a project writes in
  `kdx.yml` (which the loader flattens to `core.env.aliases.NAME` leaves) and the
  `NAME=key` list an operator exports as `<PREFIX>_CORE__ENV__ALIASES`. Provenance names
  the variable that carried the value (`environment alias LEGACY_RUN_MODE`), and a
  properly prefixed variable still outranks an alias mapped to the same key.
- Foreign import roots: `core.modules.foreign_roots` (default `[]`) names the roots a
  project ships as installed packages, so a missing import under `llmwiki_ext.plugins.x`
  stays an optional-dependency hint instead of a hard discovery failure. A root is only
  foreign when the project says so: the chassis' own roots stay hard failures.
- Project identity: `core.project.name`, `core.project.version`, and
  `core.project.contract_dir` (default `contracts` under the home) let a project state the
  one triple the chassis reports. A silent project is answered from keys the chassis already
  reads - `core.name`, the version of `core.distribution` (the chassis reads its own number
  from the chassis, never from stale metadata), and the home - so `kdx doctor`, `kdx status
  --json`, and `kdx contracts check` print the same identity.
- Sentinels: `core.config.sentinels` (default `[]`) declares the tokens that mean
  *no opinion here*, and a module schema states its own per key with
  `ConfigField(key=..., sentinel=...)`. A layer whose value equals a declared token is
  skipped on the way down, the answer comes from the layer below, and provenance reads
  `inherit sentinel 'inherit' from kdx.local.yml falls through to kdx.yml`; `kdx config show`
  prints `(unset)` rather than presenting the token as a set value. The vocabulary belongs to
  the project - the chassis invents no token of its own - and validation never calls a
  declared sentinel a bad value.
- Contracts: the optional `contracts()` hook and `ChassisOptions.project_contracts` give the
  project a verified file set - rows of `path`, `sha256`, `classification`, `merge_policy`,
  where the last two words are the project's own and the chassis carries them unread.
  `kdx contracts check` hashes each declared file under `core.project.contract_dir`, exits
  `3` when one drifted or was never installed, and rewrites nothing: the chassis verifies,
  the project decides what to do about it.
- `core.proposals.dir` (string, default empty) names the folder `kdx proposal` writes to, used as
  is (`~` expanded, no project suffix); empty means the user's data folder
  (`$XDG_DATA_HOME/kdx/proposals/<project>/`, the platform's equivalent on Windows and
  macOS). A folder equal to or inside the project root, also through a symlink, is refused with
  exit code 3: proposals are handed to the owner and never committed.
- `core.paths.state_dir` and `core.paths.data_dir` move the writable roles off `var/`;
  `Chassis.create()` creates both before any module starts, so a module never `mkdir`s
  its own home.
- `Chassis.create()` accepts an already-built `LayeredConfig` (`ChassisOptions.config`):
  an embedder that resolved configuration itself hands it over and the chassis does not
  read the disk again.

## 10. Lifecycle, Signals, Exit Codes

Boot order: discover paths -> load config -> build logger -> create bus -> discover
modules -> validate contracts -> `init()` -> `register_cli()` -> `start()` in
dependency order -> lifecycle loop -> `stop()` in reverse -> close logging.

| Situation | Exit code |
| --- | --- |
| Clean run or operator stop (`kdx stop`, `request_clean_stop`) | `0` |
| Handled chassis or CLI failure, and the verdict of a `--check` on seeded documents (`kdx docs check`, `kdx conventions --check`, `kdx playbook --check`, `kdx agents sync --check`) | `1` |
| Usage error (bad flags) | `2` |
| Configuration error (an unloadable `kdx.yml`, `kdx config check`, a refused strict boot), and the verdicts `kdx contracts check`, `kdx locale check`, `kdx locale extract --check`, `kdx reload` (refused configuration), `kdx webhooks list` (invalid target), `kdx reset` (refused plan) | `3` |
| A command's own verdict code (`4`-`125`) | passed through unchanged |
| SIGINT, and Windows `SIGBREAK` on the same gate | `130` |
| SIGTERM | `143` |

- A command handler returns an integer and `kdx` returns it verbatim: a module command may
  report a domain verdict (`4`, `42`, `77`) and a deployment script branches on it. Only the
  chassis' own failures are mapped to the codes above.
- The chassis installs signal handlers; a module must never call `signal.signal`.
- `stop()` always runs, including after a failed `start()`, and is bounded by
  `core.lifecycle.stop_timeout`.
- `kdx run --once` publishes a single tick and stops: the CI-safe smoke test.
- `core.modules.strict_discovery` (default `false`) turns any discovery failure into a boot
  refusal: `Chassis.start()` raises a configuration error, so `kdx run --once` exits `3`
  naming the module and the spec it required, while `kdx doctor` and `kdx status` still run
  and report the same finding as an `error` (`kdx doctor` then exits `1`). The `requires_core`
  grammar is unchanged: `==`, `>=`, `<=`, `!=`, `>`, `<` and comma-separated sets.
- A module the chassis did not load is announced at boot - one line naming each with the
  reason it decided on (its manifest, `core.modules.enabled`, `core.modules.disabled`, or
  `modules.<name>.enabled`) - and `kdx modules list` repeats the same rows below the table.
- SIGHUP (POSIX) asks for a configuration reload without exiting: the layers are
  re-read, the diff is published as `core.config.reloaded`, and each module's
  `on_config_reload` runs. `core.reload.sighup` (default `true`) turns that off;
  `kdx reload` asks the same thing of a running daemon over IPC.
- Before any module starts, the daemon claims `var/chassis.lock`. A second daemon on the
  same root raises `InstanceLockError` naming the live holder instead of binding a
  fallback port nobody asked for. `--no-instance-lock` (or `core.instance.lock: false`) is
  for a one-shot command that must not disturb the daemon.

## 11. IPC Control Plane

### Security: what the core does, what a module must do

`core.security.level` (`basic` | `standard` default | `strict`) is the only setting. The core
alone decides session lifetimes, when idle user tokens sleep, the rotation grace, and what it
encrypts (config secrets, queued secrets, backups). `docs/SECURITY.md` has the table and the
recovery steps. A module gets all of it by following these rules:

1. **Secrets come from config, declared.** Name the key so `is_secret_key` sees it (`token`,
   `password`, `api_key`, `secret` ...) or declare `ConfigField(..., secret=True)`. Read it
   with `self.config.get_str(...)`: it may come from the vault, and the module cannot tell.
   Never decrypt, open or write `kdx.local.vault`; never keep a secret in `kdx.yml`.
2. **Set secrets with the CLI, not by editing files:** `kdx config set modules.x.api_key V`
   seals it at standard/strict. Found one in clear text? `kdx secrets seal`.
3. **Queue payloads:** put a secret under a secret key (`{"smtp": {"password": ...}}`); at
   strict it is sealed at rest and the handler still receives the real value.
4. **Never log or return a secret,** and never put a token in a URL (`?token=`, `#token=`).
   Machines send `Authorization: Bearer`; people sign in with `kdx ui` / `kdx ui link`, or
   with a name and password on the console's sign-in page (`docs/SECURITY.md`).
5. **One named token per tool, least role:** `kdx users add n8n --role operator`. A program that
   needs one module gets `--only /api/v1/NAME` as well: its token opens that path and what is
   below it, and nothing else (no status, no rpc, no events, no MCP unless listed). One that only
   watches stays a `viewer` and gets one right: `kdx users grant NAME logs` (or `status`,
   `metrics`, `config`). Rotate with
   `kdx users rotate NAME` (old token keeps working for the grace; `--now` after a leak).
   A user change refused with "holds N record(s) that cannot be read": never edit or delete
   `data/users.json` yourself; run `kdx users repair` (it shows what it keeps, asks, keeps the
   original as `users.json.bad-<UTC time>`; with no readable record it writes nothing) and tell
   the person what it could not read.
6. **Pages a module serves follow the browser rules** the daemon sends with every answer:
   scripts only from files on the daemon (`<script src="x.js">`; no inline `<script>`, no
   `onclick=` attributes, no `eval`), no plugins, frames only from the daemon itself. Inline
   styles are fine. Files people upload go to a mount with `untrusted=True`.
   Camera, microphone, location, screen capture, MIDI, payment, USB, serial, Bluetooth and
   HID are off. A module that needs one asks in its manifest, `[ui] permissions =
   ["microphone"]` (speech to text): the daemon then allows exactly that for its own pages
   (never for other sites or untrusted mounts), the browser still asks the person, and the
   console shows a red dot naming the device while it is in use (a click stops it). A page
   of its own shows the same dot with `<script src="/ui/device-indicator.js"></script>`.
   Ask only for what the module really uses; `kdx status` lists who asked for what.
7. **Files a module writes** under `data/` use `owner_only.private_file` / `private_dir`;
   SQLite through `private_database`. Do not loosen permissions.
8. **After changing anything security-related run `kdx doctor`** and fix every
   `security`/`secret-vault`/`token-*`/`backup-key` finding before you report success.

| Route | Method | Needs token |
| --- | --- | --- |
| `/health` | GET | never |
| `/api/v1/schema` | GET | never |
| `/api/v1/status` | GET | when `core.ipc.auth` is on |
| `/api/v1/shutdown` | POST | when auth is on, or when anonymous shutdown is disallowed |
| `/api/v1/reload` | POST | always (`core.ipc.auth: false` opens reads, never actions) |
| `/api/v1/rpc` | POST | always (`core.ipc.auth: false` opens reads, never actions) |
| `/api/v1/jobs` | GET | always |
| `/api/v1/whoami` | GET | never (answers `anonymous` without a token) |

- Tokens: the shared `core.ipc.token` is the admin `owner`; `kdx users add NAME --role R`
  issues personal tokens. Roles `viewer` < `contributor` < `operator` < `admin`: reads need
  viewer, module routes that accept a write need operator unless they declare
  `IpcRoute(..., role="contributor")` (a drop-box: the client hands something in and
  operates nothing; `role` is checked at registration and applies to every verb of the
  route), `rpc` and jobs need operator, reload and shutdown need admin. A command needs operator, admin when
  `danger=True`, or what `CliCommand(role=...)` names; a group's role covers its children.
  A weak role gets `403`, a missing or wrong token `401`. Every action and refusal is
  audited in `data/audit.jsonl` (`kdx audit`). `UserStore.add(name, role, paths=[...])` is the
  limited token of `kdx users add --only`. In a handler, `current_caller()` from
  `kdx_core.kernel.users` says who asked (None in-process).

- **The console and the application.** `core.ui.console_role` (default `viewer`) is the least
  role that reads the console. Below it the server answers `403` to the status, the job list,
  the metrics, the logs, the configuration, the manifest and every other route of a chassis
  module, to commands of chassis modules over rpc, WebSocket and MCP, and the event feeds carry
  only what your modules publish. Your modules' routes and commands keep their own roles, and
  `whoami`, preferences, themes, translations and signing in stay open, so build your page on
  those: `whoami` says `console` (may this person see it) and `home`. A route or mount of yours
  that belongs to the console takes `IpcRoute(..., console=True)`.
  `core.ui.port` / `core.ui.host` serve the console on a port of its own; the main port then
  answers `404` to all of the above, for everybody. `core.ui.home: /app/` is where `/` leads.
- `POST /api/v1/rpc` with `"background": true` answers `202` with a job (`job-N`) at once;
  `GET /api/v1/jobs?id=job-N` returns its state and the output written so far, and
  `GET /api/v1/jobs` lists jobs without output. At most 4 run at once (`429` beyond that);
  the newest 50 finished jobs are remembered. The bus hears `core.job.started` and
  `core.job.finished`. A running job cannot be cancelled.
- Modules can stream: a route handler returns `IpcStream(chunks)` (an iterator of bytes,
  `text/event-stream` by default) and the chassis writes each chunk as it is yielded.
- `core.ipc.tls: true` (`kdx run --tls`) serves https with the pair `kdx tls init` writes
  to `var/tls/`, or with `core.ipc.tls_cert` / `core.ipc.tls_key`. The discovery file then
  records `scheme: https` and `cafile`, so local clients verify the self-signed certificate
  on their own; remote clients trust it with `core.ipc.tls_ca` (`--tls-ca FILE`).

- Bind address and port come from `core.ipc.host` / `core.ipc.port` (CLI
  `--ipc-host` / `--ipc-port`, or `kdx run --host/--port`). `0.0.0.0` means LAN
  accessible and is announced as `127.0.0.1` in the discovery file.
- The discovery file is `var/chassis.ipc`, mode `0600`, holding `pid`, `host`, `port`,
  `token`, `started_at` (with a console port, `port` is the console's and `application_port`
  the main one). Read it with `IpcDiscovery.load(path)` or reach a remote
  daemon with `IpcDiscovery.remote("http://host:port")`. The chassis writes the file to a
  `0600` sibling and renames it into place, so a reader never finds it empty and mistakes a
  healthy daemon for a dead one (`v0.2.5`).
- The shared secret is `core.ipc.token` (`KDX_CORE__IPC__TOKEN`). When it is empty the
  chassis mints an ephemeral token at boot (`token_source: ephemeral`); set it to make
  the secret stable across restarts (`token_source: static`).
- `core.ipc.allow_anonymous_shutdown` (default `false`) is the only way to let an
  unauthenticated client stop the daemon.
- Browsers cannot drive the daemon: a request whose `Origin` is not the daemon's own, or
  (on a loopback bind) whose `Host` is not a loopback name, is refused with `403`. This
  stops cross-site POSTs and DNS rebinding; the CLI, curl, and a page the daemon serves
  itself are unaffected. A daemon that knows it is reached over `https` (its own TLS, a trusted
  proxy, `core.ui.public_url`) also refuses an `http` page of the same name, and a write that a
  browser marks `Sec-Fetch-Site: cross-site` without an `Origin`. An empty token matches nothing. On a LAN bind, list the names
  clients dial (addresses too) in `core.ipc.allowed_hosts` and any other `Host` is refused as well;
  a browser is then shown `kdx ui domain NAME [--proxy ADDRESS]`, the command that allows it. Every
  response carries `X-Frame-Options: DENY`, `frame-ancestors 'none'`, `nosniff` and
  `Referrer-Policy: no-referrer` unless the handler set its own.
- A body over the payload limit is `413` on every route, module routes included; the
  handler never sees it. Arguments sent as a mapping (`{"count": 5}`) pass the same
  declared checks as tokens - known argument, type, choices - or the call is `400`.
- A job's output is for the user who started it and for admins; shutdown cancels running
  jobs and waits `core.lifecycle.stop_timeout` before the modules stop. Audit records
  mask secret-looking arguments (`--token`, `password`, ...).
- `POST /api/v1/rpc` returns what the command wrote to stdout as `result.output`, and a
  delegated command never prompts (its `UserExperience` is non-interactive), so
  `kdx --remote` prints the real answer and never hangs on the daemon's keyboard.
  The capture follows the request's context, so a thread the handler starts itself
  writes to the daemon's own stdout; write the answer from the handler thread.
- With `--json` a module command answers with `dump_json`, a refusal too, or says why with
  `write_line`: the CLI makes that sentence the JSON answer. A command that ends with an error
  code and says nothing leaves stdout empty.
- `kdx status --target http://host:port [--token SECRET]` queries any reachable
  daemon; `--json` is the machine contract.
- Every answer ends the connection: the handler sends `Connection: close` and sets its own
  `close_connection` flag, so a client that offered HTTP/1.1 keep-alive gets one response and
  a closed socket instead of waiting for a second answer (`v0.2.4`).
- A socket that closes while the control plane is stopping is an ending, not a fault: the
  handler records one quiet line - debug while the chassis stops, warning while it runs - and
  answers the next client. A fault that is not a socket is never swallowed (`v0.2.5`).
- `POST /api/v1/reload` re-reads the configuration in the running daemon; the reply
  carries `reloaded` and the list of `changed` keys.
- `POST /api/v1/rpc` with `{"command": "heartbeat status", "args": {...}}` runs one
  registered module command inside the daemon: `200` with `result`, `404` for an unknown
  command, `400` for arguments that do not parse, `501` when the daemon takes no rpc.
- `kdx rpc COMMAND` and `kdx --remote COMMAND` are thin clients of that route: they read
  the discovery file, post once, and print the daemon's answer - no second chassis loop.
  With `--json` on the delegated command, `--remote` prints that command's JSON and nothing else.
- `IpcRoute(path, handler, methods, auth, module)` is how a module joins the control
  plane, declared from `ipc_routes()` or registered live with
  `chassis.register_ipc_route(route)`. Core paths are reserved: a module that asks for
  `/health` is told so at registration, not at request time. The declaration is validated in
  `__post_init__` (`v0.2.7`): a path carrying whitespace, a CR, an LF, NUL, or DEL is refused,
  as is a `methods` entry that trims to nothing or is not one of `GET`, `POST`, `PUT`,
  `DELETE`, `PATCH`, `HEAD`, `OPTIONS` (`HTTP_METHODS`). A CR welded onto a path is a
  header-splitting hazard and a verb no server can answer; both arrive as `IpcError` with a
  hint instead of as an ambiguous request line. An empty `methods` tuple keeps the documented
  `DEFAULT_ROUTE_METHODS` default of `GET`; entries are trimmed, upper-cased, and deduplicated.
- A route answers JSON unless the handler says otherwise. It may return `bytes` (labelled
  from the route's `content_type`, else guessed from the route path's extension), a `str`
  with a declared non-JSON type, or an `IpcResponse` that owns its body, media type, status,
  and headers. `IpcResponse.text()`, `.html()`, and `.file()` cover the common shapes, and
  `guess_content_type(name)` is the same labelling function the chassis uses. `.file()` reads
  the file into memory: for media, exports or anything large return `IpcFile(path)` instead,
  which is sent in chunks with `Range` (206/416) and `304` handled by the chassis.
- `chassis.register_static_dir(route_prefix, directory_path)` - or a `static_dirs()` hook -
  serves a directory on the control plane's port: index names, `Cache-Control`, weak `ETag`
  with `304`, `HEAD` without a body, `405` for a write, `401` for an `auth=True` mount, and a
  traversal guard that refuses to read above the mounted directory. That guard is
  path-normalisation strict on purpose: the subpath is unquoted first (a client's `%5c` is a
  separator, not a filename), `/` and `\\` are folded to one separator, and a drive letter, an
  alternate data stream (`report.txt:Zone.Identifier`), or a reserved device name (`NUL`,
  `com1.log`) is refused; containment is verified on the resolved path and case-folded on a
  case-insensitive filesystem, so a real file never answers 404 on a case mismatch. Static
  mounts default to `auth=False` because a browser cannot send the token header.
- `core.ipc.static` (default `true`) gates whether module mounts are published at all.
- `IPC_SCHEMA_VERSION` stays `1`: `/api/v1/schema` only gained `content_type` per route and a
  `static_mounts` list.
- The token compare is constant-time (`hmac.compare_digest`): a wrong-length guess costs
  the same as a right-length one.

## 12. Verification Loop

Run this sequence, in this order, before claiming any change works. The bootstrap is
uv (Astral): it owns the virtualenv, so a PEP 668 `EXTERNALLY-MANAGED` interpreter with
no `pip` and no `ensurepip` is still a working chassis checkout.

```bash
uv venv --python 3.13   # one time; or: python3 -m venv .venv && pip install -e '.[dev]'
uv sync --extra dev     # resolve and install the dev extra into that environment
uv run make check       # ruff check src tests, then mypy --strict, then pytest -q
uv run kdx run --once   # boot, one lifecycle tick, clean stop; must exit 0
uv run kdx status       # live report from a running daemon over the control plane
```

- After bumping the core pin or any dependency, run `uv sync --extra dev` again. A bare
  `uv sync`, `uv lock` or `uv add` drops the dev extra, so ruff, mypy and pytest vanish and the
  gate fails with `No module named ruff`.
- `make check` proves style, types, and behaviour in one shot; the bar is 100% green.
- `kdx run --once` proves the chassis boots from real config and shuts down cleanly.
- `kdx status` proves the control plane answers and the registry reports live state.
- In a seeded project the same bar is `uv run make check`; without uv it is
  `make check PYTHON=<venv>/bin/python`. `make` resolves itself: with `uv` on `PATH` it runs
  under `uv run`, otherwise under `.venv/bin/`.
- A new capability is not done until it has a test that fails without it.
- `kdx guide` prints this guide as the installed version has it, without a network (`--contents`,
  `--section 8`, `--search refresh_on`), and `kdx guide cli` the command reference; over MCP they
  are `kdx://core/guide` and `kdx://core/cli`.
- `kdx playbook` prints the agent playbook and `kdx conventions` the project rules (both take
  `--write FILE`); `kdx init` seeds them as `AGENT_PLAYBOOK.md`, `docs/CONVENTIONS.md` and
  `docs/specs/TEMPLATE.md`, `docs/BRIEF.md`.
- `kdx brief` interviews the owner and writes `docs/BRIEF.md` (the goal); `kdx brief --check`
  exits 1 while a required answer is missing. A project never edits the core: `kdx proposal
  new "<title>"` writes `NNN-title.md` in this machine's proposal folder (`core.proposals.dir`, default
  `$XDG_DATA_HOME/kdx/proposals/<project>/`, never inside the project: the note is handed to
  the owner, not committed), `kdx proposal list` lists them.

## 13. Agent Do / Don't

- **Do** keep `kernel/` free of product knowledge; put new behaviour in a module.
- **Do** raise `KdxError` subclasses with a `hint=` - the CLI prints it.
- **Do** make every command safe for non-TTY runs (`--yes`, no prompts, no menus).
- **Do** add a test with every change; tests use no network and no sleeps longer than
  one lifecycle tick.
- **Don't** read `os.environ` outside the config layer.
- **Don't** write to stdout from a module or from library code.
- **Don't** spawn a thread without a `stop()` path that joins it.
- **Don't** add a dependency without a paragraph of justification.
- **Don't** rename public API names: the core API is frozen at `v2`.
- **Don't** commit `var/`, `.env`, or `kdx.local.yml`.
- **Do** write a module command's `help=` and argument `help=` as if for an AI agent: every
  command is an MCP tool (`kdx mcp tools`), and that text is its description. Mark a
  state-changing command `danger=True` and a local-only one `remote=False`.
- **Do** edit `AGENTS.md` and run `kdx agents sync`; never hand-edit the generated
  CLAUDE.md, GEMINI.md, Cursor, Copilot, Windsurf or Cline rule files.
- **Do** declare a secret whose key name does not say so with `ConfigField(secret=True)`.
- **Do** record measurements through `context.metrics` (Prometheus names, bounded labels);
  an optional `mcp_resources()` hook returning `McpResource` items offers documents to agents
  (`role=`, default `viewer`: the least role that may list and read one).
- **Do** keep project knowledge in the wiki (`kdx wiki`), and turn a gap in the core into a
  proposal (`kdx proposal new`, MCP `kdx_proposal_draft`); only the owner sends it.

## 14. Error Taxonomy

`KdxError` is the base; every subclass carries an optional operator `hint`.

| Exception | Raised by | Typical cause |
| --- | --- | --- |
| `PathDiscoveryError` | `AppPaths.discover` | no chassis root found, bad `KDX_HOME` |
| `ConfigFileError` | config loaders | unreadable or malformed config file |
| `ConfigurationError` | `LayeredConfig` | invalid key type or unknown option |
| `ConfigValueError` | `ScopedConfig` getters | value cannot be coerced to the asked type |
| `ModuleContractError` | contract checks | identity or hook violations |
| `ModuleDiscoveryError` | discovery | import failure, bad manifest, cycle |
| `ModuleLifecycleError` | registry | `start` or `stop` raised or timed out |
| `ChassisError` | chassis | lifecycle misuse |
| `IpcError` | control plane | no daemon answering, refused bind, 401, a bad static mount |
| `LockTimeoutError` | named locks | another holder owns the name (`acquire_lock`, `context.lock`) |
| `CliError` | CLI | bad usage, wizard abort |
| `ProjectError` | `kdx init` | busy target directory, bad project name |

## 15. Recipes

- **Add a module**: create `src/<pkg>/modules/<name>/` with `__init__.py`,
  `module.py` (blueprint shape, `MODULE` at the bottom), and `kdx_module.toml`;
  run `kdx modules list`, then `kdx <name> status`.
- **Declare a config schema**: return `ConfigSchema(module=self.name, fields=(...))` from
  `config_schema()`, then gate it in CI with `kdx config check` (exit `3` on a violation,
  machine-readable with `--json`).
- **Expose an endpoint**: add `ipc_routes()` returning `IpcRoute` objects and answer
  `curl -H "X-Kdx-Token: $TOKEN" http://127.0.0.1:PORT/api/v1/<name>`.
- **Delegate to the daemon**: `kdx --remote heartbeat status` from a client checkout - the
  daemon does the work and the client exits with the daemon's code.
- **Add a config key**: put the default in `CORE_DEFAULTS`, document it in the config
  file, and read it with a typed getter - never a bare string compare.
- **Add a CLI command**: extend the module's `register_cli`; argparse and the wizard
  update themselves.
- **Schedule recurring work**: call `context.schedule(300.0, self.sweep, name="sweep")` in
  `start()`; the chassis clock runs it and `make check` needs no sleeps.
- **Guard a coordination point**: `with chassis.lock("index"): ...` - released with the
  chassis, even when the block raises.
- **Serve a dashboard**: return `IpcStaticMount("/ui", self.assets_dir)` from `static_dirs()`
  and answer `GET /ui/index.html` on the control plane's port.
- **Add a test**: build the smallest chassis root in `tmp_path`, call the public API,
  assert on behaviour and provenance - not on log text.
- **Release**: bump `version.py`, run `make check`, tag `vX.Y.Z` annotated.

## 16. Chassis Primitives: Durable Paths, Named Locks, Periodic Tasks

Three primitives a module used to hand-roll: a directory that survives a moved state
directory, a coordination point that is shed at shutdown, and a recurring task that stops
with the process. All three are chassis-owned, so the module declares, never manages.

### 16.1 Path roles

```python
paths.durable_dir                 # <root>/data - committed databases, ledgers, indexes
paths.with_durable_dir("keep")    # project-relative, resolved under the root
paths.durable_module_dir("ops")   # <durable>/modules/ops, created on demand
paths.locks_dir                   # <state_dir>/locks - one file per named lock
paths.lock_path("index")          # <locks_dir>/index.lock
paths.lock("index", timeout=0.5, blocking=True, metadata={"label": "reindex"})
paths.named_lock_files()          # lock files present on disk, sorted
```

`state_dir` is the runtime role: logs, `chassis.ipc`, `chassis.lock`, and the locks directory -
safe to delete between runs. `durable_dir` is the project role: it never moves when an
operator moves `state_dir`, and it is not the same as `data_dir` (module *data* caches). The
default is `data/` under the root, so a project's committed database stays put. An explicit
project file is anchored before the filesystem is asked about it: a relative `--config` or
`--env-file` is resolved under the chassis root, so `kdx --home /srv/app --config kdx.yml`
reads `/srv/app/kdx.yml` while the operator stands somewhere else, and a missing file is named
under the root in the error.

### 16.2 Named locks

```python
handle = chassis.acquire_lock("index", timeout=0.5, blocking=True, metadata={"job": "nightly"})
with chassis.lock("reindex", timeout=0.0) as held:   # context manager, released on exit
    ...
chassis.release_lock("index")        # False when this chassis never held it
chassis.named_lock("index")          # the handle this process holds, or None
chassis.locks.names()                # every name this chassis holds, sorted
chassis.locks.stale_names()          # lock files whose recorded process is gone
```

The same names are reachable from a module as `context.acquire_lock(...)`,
`context.release_lock(...)`, and `context.paths.lock(name)`. Acquisition is either
non-blocking (`timeout=0.0`, the default: try once, raise `LockTimeoutError`) or bounded
(`timeout=2.0`, retrying every 20 ms), and `blocking=False` means one attempt. The lock file
carries `pid`, `label`, `name`, `started_at`, `host`, and `port`, so `holder()` and `is_stale()`
answer who owns it and whether that owner is gone - the same honesty as the instance lock,
one name at a time. Which call takes that lock - `fcntl.flock` on POSIX, `msvcrt.locking` on
Windows - is chosen once at import, so no acquisition pays a function-level import and no
type checker meets a POSIX-only attribute on Windows (`v0.2.8`). Shutdown releases every name the chassis took (`release_all()`), so a
crashed run leaves a *stale* file, not a permanent lock: `kdx doctor` reports it as `info`.
`chassis.lock(name)` inspects the registry and reserves the name in one guarded step, so two
threads that claim the same name at the same moment never both pass a check: the loser
raises `LockTimeoutError` immediately instead of waiting out a timeout it had already lost.
A lock that cannot write its owner payload withdraws the claim: `acquire()` releases the
descriptor it just took and re-raises, so `held` is never true over a lock file that says
nothing (`v0.2.3`). `backup_engine` takes this lock for every copy, which is why a scheduled
sweep and a manual `kdx backup run` never write one destination at the same moment - the
refused run comes back as a `BackupError` with a hint, and the lock file stays behind for
`kdx doctor` to read.

Names are validated at the call site: 1-64 characters of letters, digits, `_`, `.`, `-`, and
spaces, no leading dot and no `..`. `../escape` and `a/b` are refused, so a lock name can
never name a file outside `var/locks/`.

### 16.3 Periodic tasks

```python
task = context.schedule(300.0, self.sweep, name="sweep", module=self.name)
task = context.schedule(60.0, self.flush, first_delay=10.0, repeat=True, run_now=False)
context.scheduler.unschedule("sweep")     # or cancel(name)
context.scheduler.stats()                 # runs, failures, and one row per task
context.scheduler.run_due()               # the chassis tick calls this; returns names run
context.scheduler.run_task("sweep")       # run now: a route or CLI command triggers it
```

By default the scheduler is **tick-driven**: the chassis clock calls `run_due()` on every
tick, so nothing runs on its own thread and `make check` needs no sleeps. Set
`core.scheduler.threaded: true` (or `start(threaded=True)`) for a chassis that blocks in a
loop of its own; the thread is named `kdx-scheduler` and is joined inside
`core.lifecycle.stop_timeout`. `core.scheduler.enabled: false` parks every task.

Shutdown is cooperative in both modes (`v0.2.7`). Once `stop()` has set its flag, `run_due()`
checks it again immediately before it launches each callback, so a task queued behind a slow
one is skipped rather than started past the shutdown budget - and skipped, not lost: it keeps
its schedule and runs the next time the clock is open. The scheduler also knows which callback
is on a worker: `active_task` and `active_seconds()` name it and time it, `scheduler.stats()`
carries `active_task`, and a `stop(timeout)` whose join times out reports the stuck task by
name with `task` and `running_seconds`, or says plainly that a live thread holds no task.

A callback takes no arguments and its exceptions are contained: a task that raises is
counted (`failures`, `last_error`), logged to stderr once per failure, published as
`core.task.failed`, and stays scheduled - `kdx doctor` shows a `warning` per failing task.
A successful run publishes `core.task.run` with the task's own `as_dict()` payload.
`repeat=False` parks the task after one run; `first_delay` separates the first fire from the
interval; duplicate names get `-2`, `-3` suffixes instead of clobbering each other.
Two bounds keep a long-lived chassis honest: `last_error` is capped at `MAX_ERROR_LENGTH`
characters (the traceback is in the log, not in every status snapshot), and `unschedule()`
drops the task, its place in the declaration order, and its suffix bookkeeping, so
`sweep-2` in an old log line is never a different task tomorrow. `heartbeat` is the shipped
dogfood for the primitive (`v0.2.3`): its ticker is one `ticker` task on the chassis clock, so
the module owns no thread, supervision has no worker to join, and a stopped module leaves no
task behind. A callback may take scheduler decisions of its own - schedule another task,
unschedule a neighbour, or withdraw its own name mid-run - because a sweep works from a
snapshot of what was due, taken with the guard held, and calls each task with the guard
released: self-cancellation is a decision, not a missed beat (`v0.2.4`).
`backup_engine` is the shipped pairing of the two primitives (`v0.2.5`): when `schedule_interval` is
positive the module declares an `auto_sweep` task, and the copy that task starts takes the same
named lock a manual `kdx backup run` takes, so a sweep that arrives mid-copy steps aside, counts
the refusal, and says so in `kdx doctor` instead of reporting a failing task.

`backup_engine` pairs the same two primitives for retention (`v0.2.7`):
`modules.backup_engine.prune_interval` above `0` with `auto_prune_days` above `0` declares an
independent `auto_prune` maintenance task that ages stamped copies out of the destination on its
own beat, under the same named lock a copy takes, so an archive is never deleted beside a copy
that is still landing and a refusal is counted rather than raised. Retention is then a decision
the chassis clock makes for its own reasons - weekly copies, manual copies, and copies that never
happen at all still shed archives - and what the sweep took back is reported by `health()`
(`prune_reclaimed_bytes`, `prune_reclaimed`) and by the `retention` diagnostic row. At the
default `0.0` there is no extra task and a copy prunes inline, exactly as before.

Spreading and calendar slots (`v0.5.0`, additive):

```python
context.schedule(60.0, self.poll, jitter=0.4)                 # every 36-84 s, never in lockstep
context.schedule(86400.0, self.sweep, window=("02:00", "05:00"), days=("mon",))
context.schedule_at("mon 02:00-05:00", self.weekly)           # a random instant in the window
context.schedule_at("1st 04:30", self.monthly)                # day of month, exact time
context.schedule_at("weekdays 06:00", self.morning)
```

`jitter` (0..1) stretches or shortens every wait by up to that share of the interval, so a
fleet of instances does not call a shared service in the same second. `window` and `days`
confine an interval task to local-time slots: a due moment outside them moves to a random
instant of the next slot. `schedule_at(spec, ...)` is purely calendar-driven - days
(`mon`..`sun`, `daily`, `weekdays`, `weekends`, `1st`, `15th`) plus a time or a window
`HH:MM-HH:MM` - and is computed from the wall clock, so a restart never shifts it; a slot that
passed while the daemon was down is not replayed. `ScheduledTask.as_dict()` and
`kdx doctor` show `jitter`, `calendar` and `constraint`.

### 16.4 Configuration and public surface

| Key | Default | Meaning |
| --- | --- | --- |
| `core.paths.durable_dir` | `data` | project-relative durable role |
| `core.scheduler.enabled` | `true` | the tick loop runs declared tasks |
| `core.scheduler.threaded` | `false` | run the scheduler on its own thread instead |
| `core.ipc.static` | `true` | publish module `static_dirs()` mounts on the control plane |

### 16.5 Outbound limits, child processes, durable queue (`v0.5.0`)

```python
api = context.limiter("external-api", min_interval=4.0, jitter=0.5, daily_budget=6000)
api.acquire()                          # waits out the gap; raises LimiterBlocked past the budget
try:
    response = call_the_api()
except TooManyRequests:
    api.cooldown(hours=24, reason="HTTP 429")   # every acquire() now refuses, in every process

result = context.run_process(["ffmpeg", "-i", src, dst], timeout=3600, cwd=work, name="encode")
result.ok, result.returncode, result.stdout, result.stderr   # the last 200 lines of each

queue = context.job_queue()
queue.handle("render", handler)        # handler(task) -> JSON-able result; raise to retry
task = queue.submit("render", {"id": 7}, max_attempts=3)
```

- **Limiter.** One JSON state file per name under `data/limiters/`, guarded by a named lock, so
  a daemon and a one-shot `kdx` command share it and a restart keeps it. `min_interval` is the
  gap between calls (`jitter` only lengthens it), `daily_budget` resets at local midnight,
  `cooldown()` never shortens a running cooldown. `acquire()` raises `LimiterBlocked`
  (`reason`: `budget`, `cooldown`, `timeout`; `retry_after` in seconds). `kdx doctor` warns
  about a cooling or spent limiter; `kdx limiter list|cooldown|clear` is the terminal view.
- **Limits are declared once.** `context.limiter("api", daily_budget=6000)` stores the limits;
  a later `context.limiter("api")` with no limit is a read-only handle that never rewrites them
  and still enforces the stored ones (use it in status commands); a partial call changes only
  what it names, and `daily_budget=None` means no budget. `limiter.finish()` counts the gap from
  the end of a long call, `limiter.refund()` returns the budget of a call that never reached the
  service (not for a 429: cool down instead). `LimiterBlocked`, `RateLimiter`, `ProcessResult`,
  `ProcessError`, `JobQueue`, `QueueTask` and `PermanentJobError` import from `kdx_core`.
- **Processes.** `run_process` takes an argument list (never a shell string), runs the child in
  its own process group, sends every output line to the logger (`process=` and `stream=`
  fields, never stdout), kills the whole group on timeout or at chassis stop, and publishes
  `core.process.finished`. `log_level="debug"` moves the start, output and finish lines to that
  level, for a command polled every few seconds; a failure is still logged as a warning (both
  `run_process` and `run_json` take it). `check=True` raises `ProcessError` carrying the result.
  A child that exits by itself may leave a process of its own running (a tool that starts a
  service); `end_whole_group=True` (`run_process` and `run_json`) ends that too: politely first,
  on Windows at once.
  A process that took a session of its own (`setsid`, a real daemon) is out of reach.
  A line longer than 64 KiB (`MAX_LINE_CHARS`; a child that never prints a newline) is cut in
  the log and in the result's tail, with the number of characters left out; `tail_lines=None`
  keeps whole lines for output that is parsed, and only its log line is cut.
  The child gets the daemon's environment **without its secrets**: a `KDX_`
  variable that maps to a secret config key (`KDX_CORE__IPC__TOKEN`, `..._SECRET`, `..._API_KEY`)
  is dropped. Hand a tool what it needs in `env={...}`, or pass `env_inherit_secrets=True`.
- **JSON from a child.** `context.run_json(argv, timeout=60)` runs the child like `run_process`
  (output is not cut at the 200-line tail) and returns its stdout parsed as one JSON object.
  A non-zero exit, a timeout, output that is not JSON, or JSON that is not an object raises
  `ProcessError`: the message names the argument list, the exit code and the last stderr line,
  and `error.result` carries the full `ProcessResult`.
- **Queue.** `data/jobs/queue.sqlite3` (stdlib `sqlite3`) holds tasks in the states `queued`,
  `running`, `done`, `failed`, `cancelled` with attempts and exponential backoff (30 s doubling,
  capped at an hour). A restart requeues what it interrupted. The `job_queue` module runs
  due tasks (`modules.job_queue.workers` at once) and serves `GET|POST /api/v1/queue`,
  `POST /api/v1/queue/cancel|retry` (viewer reads, operator writes); `kdx queue
  list|show|submit|cancel|retry|purge` works against the same file. A process runs only the
  kinds it registered a handler for. `queue.cancel(id)` answers `"cancelled"` for a queued task and
  `"stopping"` for a running one: its handler asks `task.cancel_requested()` between two pieces of
  work and returns, and the task ends as `cancelled`, with its result and without a retry. A
  handler that never asks runs to its end. `phase` of a task says `stopping` meanwhile. This is separate from `kdx jobs`, which are in-memory
  background RPC commands that end with the daemon.

### 16.6 Durable database - only when it earns its place

A database is **opt-in**: `context.db(name="main")` returns a handle for `data/db/<name>.sqlite3`
and creates nothing until a statement runs, so a project that never asks has no database.
First decide whether it is needed (`kdx ui guide --json` lists this under `storage`):

| The state is ... | Use |
| --- | --- |
| a setting an operator changes | a config key (`ConfigField`) in `kdx.yml` |
| what a person chose in the GUI | the GUI preferences (`kdx ui prefs`) |
| small, written by one process | a JSON file in `context.durable_module_dir(name)` |
| work that must survive a restart | `context.job_queue()` |
| relational or large: many rows, queries, several writers, history | `context.db(name)` |

```python
db = context.db()                                    # in start(), not at import time
db.migrate([(1, "CREATE TABLE note (id INTEGER PRIMARY KEY, body TEXT NOT NULL)"),
            (2, "ALTER TABLE note ADD COLUMN tag TEXT")])   # ordered, applied once, transactional
db.insert("INSERT INTO note (body) VALUES (?)", ("hello",))   # -> new row id
rows = db.query("SELECT * FROM note WHERE tag IS NULL", limit=50)   # read-only, list of dicts
with db.transaction() as tx:                         # all or nothing
    tx.execute("UPDATE note SET tag = ? WHERE id = ?", ("x", 1))
```

Rules: always use `?` parameters, never string-built SQL; never edit an applied migration, add
the next version; a step that fails changes nothing (the database stays at the previous
version). Every call opens its own connection (WAL, foreign keys on), so a handle is safe from
any thread and nothing needs closing at shutdown. Inspect from the terminal with `kdx db
list|show|query|backup` - `query` is read-only and takes exactly one statement, so an agent can
look at state without being able to change it. Expose data to the GUI through a route and a
`[ui]` panel, not by giving the browser the file.

Exported from `kdx_core` and `kdx_core.kernel`: `NamedLock`,
`NamedLockRegistry`, `TaskScheduler`, `ScheduledTask`, `IpcResponse`, `IpcStaticMount`,
`guess_content_type`, and `LockTimeoutError`. `context.as_dict()` gained `scheduler` and
`locks`; `kdx doctor` gained `scheduler`, `locks`, and `static` sections.
