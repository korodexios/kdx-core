# CLI Reference

Every command is a thin client of the core: the same behaviour is available through
the Python API.

## Invocation

```bash
kdx <command> [subcommand] [flags]
```

`kdx --help` lists every command, including the ones modules contributed.

## Distribution and installation

| Install | Command | Notes |
| --- | --- | --- |
| uv, in the chassis repository | `uv venv --python 3.13 && uv sync --extra dev && uv run kdx doctor` | uv (Astral) owns the environment; `make` resolves to `uv run` when uv is on `PATH` |
| guided installer | `./install.sh` (Linux, macOS) or `.\install.ps1` (Windows) | four coloured steps - check, install, verify, first project; asks before installing uv; `--lang sk`, `--yes`, `--dry-run` (`-Language`, `-Yes`, `-DryRun` on Windows) |
| uv tool | `uv tool install kdx-core` | a global `kdx` on PATH, no project involved; the package is `kdx-core`, only the command is `kdx` |
| in a project | `uv add kdx-core`, or `uv pip install kdx-core` | while 0.x cap it at the next middle number, the way `kdx init` does: `kdx-core>=0.24.0,<0.25` |
| pipx, or venv + pip | `pipx install kdx-core`; `python3 -m venv .venv && .venv/bin/pip install kdx-core` | the fallback when uv is absent - and it fails on a PEP 668 `EXTERNALLY-MANAGED` interpreter with no `pip` and no `ensurepip` |
| a release tag from git | `uv pip install "kdx-core @ git+https://github.com/korodexios/kdx-core.git@v0.24.0"` | what `kdx init --chassis-source git` writes into the seed; needs `git` |
| git, ssh form | `pip install "kdx-core @ git+ssh://git@github.com/korodexios/kdx-core.git@v0.24.0"` | the same over ssh |

A consumer project pins the chassis with uv: `uv lock` records the resolved version in
`uv.lock`, and `uv run kdx ...` runs any command inside that environment. This repository
carries `uv.lock` and `[tool.uv] package = true`, so `uv sync` builds the chassis in place.

The wheel carries `py.typed`, the two guides `kdx guide` prints and every built-in module
manifest (`kdx_module.toml`), so a plugin installed into the same environment can read the
manifests it needs. The sdist carries `docs/`, `README.md`, `AGENTS.md`, `llms.txt`,
`.agents/skills/`, `kdx.yml`, and the tests, so an sdist install can run `make check`.

## Global options

| Option | Effect | Default |
| --- | --- | --- |
| `--version` | print chassis and core API version, exit | - |
| `--home PATH` | chassis root directory | discovered root |
| `--config FILE` | explicit config file (`kdx.yml`); a relative path is read under `--home` | first candidate |
| `--env-file FILE` | explicit `.env` path; a relative path is read under `--home` | `<root>/.env` |
| `--log-level LEVEL` | console log level (diagnostics go to stderr) | `INFO` |
| `--log-json` | emit JSON log lines | off |
| `--no-log-file` | skip the rotating log file | file enabled |
| `--modules-dir PATH` | extra plugin directory (repeatable) | - |
| `--ipc-host HOST` | control-plane bind address (`0.0.0.0` for LAN) | `127.0.0.1` |
| `--ipc-port PORT` | control-plane port (`0` = ephemeral) | `18123` |
| `--auth` / `--no-auth` | require or allow anonymous control-plane reads | auth on |
| `--ipc-token TOKEN` | static shared secret for the control plane | empty (ephemeral) |
| `--ipc-timeout SECONDS` | client timeout for control-plane reads | `2.0` |
| `--tls` | serve the control plane over https (`core.ipc.tls`) | off |
| `--tls-ca FILE` | certificate to trust when calling a remote https daemon | system store |
| `--no-ipc` | do not open the control plane in `kdx run` | ipc enabled |
| `--instance-lock` / `--no-instance-lock` | claim or skip `var/chassis.lock` for this run | lock claimed |
| `--asyncio` / `--no-asyncio` | start or skip the chassis-managed asyncio loop | loop off |
| `--env-alias NAME=KEY` | map a legacy environment variable onto a dotted key (repeatable) | - |
| `--remote` | delegate the command to a running daemon over IPC, then exit | - |
| `--allow-anonymous-shutdown` | unauthenticated clients may stop the daemon | off |
| `--tick-interval SECONDS` | lifecycle tick interval | `1.0` |
| `--stop-timeout SECONDS` | budget for module `stop()` hooks | `5.0` |
| `--logs-poll-interval SECONDS` | follow poll interval for `kdx logs` | `0.5` |
| `--log-max-bytes BYTES` | rotating log size limit | `1048576` |
| `--log-backup-count COUNT` | rotating log archives kept | `5` |
| `--cli-width COLUMNS` | terminal table width for the CLI | `100` |
| `--confirmations` / `--no-confirmations` | ask before destructive module actions | on |
| `--no-autodiscover` | disable module auto-discovery for this run | autodiscover on |
| `--enable-module NAME` / `--disable-module NAME` | `--enable-module` loads only the modules named, `--disable-module` leaves the named ones out (both repeatable) | - |
| `--name NAME` | chassis display name (banner, doctor) | `kdx` |
| `--locale LOCALE` | language of help and messages (`core.locale`); command and flag names stay English | `en` |
| `--no-color` | disable coloured output | colour on a TTY |
| `-q, --quiet` | warnings and errors only | - |
| `-v, --verbose` | debug logging and tracebacks; also shows the INFO lines a one-shot command keeps off the console | - |
| `-y, --yes` | accept defaults, never prompt (auto-detected for non-TTY) | - |

Two bootstrap keys stay config/env-only: `core.distribution` (packaging metadata) and
`core.env.prefix` (it selects the env layer the CLI would itself override).

## `kdx run`

```bash
kdx run                       # boot and run until interrupted or stopped remotely
kdx run --once                # publish one tick and stop: the CI-safe smoke test
kdx run --duration 60         # stop automatically after 60 seconds
kdx run --host 0.0.0.0 --port 18123    # LAN-reachable control plane
```

Exit codes: `0` clean or operator stop, `130` SIGINT, `143` SIGTERM.

## `kdx status`

```bash
kdx status                    # read the local discovery file, print the live report
kdx status --json             # machine-readable report
kdx status --target http://192.168.1.50:18123 --token SECRET   # remote daemon
kdx status --host 127.0.0.1 --port 18123                        # this machine's daemon: no --token
kdx status --host 192.168.1.50 --port 18123 --token SECRET      # any other host: give the token
```

Reports endpoint, auth policy, shutdown policy, the source of the endpoint, chassis
state, uptime, ticks, and every module's health. A 401 prints a hint to pass `--token`
or set `KDX_CORE__IPC__TOKEN`. Plain `kdx status` reads the per-boot token from the
discovery file. So do `--host` and `--target` when the host is a loopback address
(`127.0.0.1`, `localhost`, `::1`) and the port is the one in this home's discovery file. Any
other host or port (`127.0.0.2`, a LAN address, another port) neither reads nor sends that
token and needs `--token` (or a static `core.ipc.token`, which only goes to this machine).
Since `v0.3.0` the JSON payload carries the project's identity triple - name, version,
contract directory - under `project`: the same one `kdx doctor` prints.

## `kdx reload`

```bash
kdx reload                      # ask the running daemon to re-read its configuration
kdx reload --json               # {"reloaded": true, "changed": [...]}
```

A configuration that does not load (a typo in `kdx.yml`) is refused: the daemon keeps the
one it has, `POST /api/v1/reload` answers `422` with `{"reloaded": false, "error", "hint"}`,
and `kdx reload` exits `3`. The same refusal on SIGHUP is logged and the daemon carries on.

The daemon stays up: the layers are re-read with the same precedence, the changed keys
are published as `core.config.reloaded`, and every module's optional `on_config_reload`
hook runs with its scoped view. A reload is all or nothing: a module's optional
`check_config_reload(config)` sees the new view first and may refuse it (it returns the
reason; the answer names the module), and if an `on_config_reload` fails, every module gets
its previous view back and the old configuration stays live. Log level changes apply immediately; moving a path role
(`core.paths.*`, `core.log.dir`) needs a restart. With no daemon answering the command
prints the note and exits `0` - a reload is never an error, and `kdx doctor` tells you
whether SIGHUP is wired.

## `kdx rpc`

```bash
kdx rpc heartbeat status                 # run a module command inside the daemon
kdx rpc queue list --args '{"limit": 5}'   # arguments as JSON, by their names
kdx rpc backup run --json                # the daemon's reply, verbatim
kdx rpc nestdb index rebuild --args '{"lines": 8}'   # a nested path, any depth
```

The client reads `var/chassis.ipc`, posts one `POST /api/v1/rpc`, and prints the answer:
`ok`, `command`, and `result` on success, `error` plus the daemon's HTTP status otherwise.
Exit code is `0` when the daemon's command exited `0`, else `1`; an unknown command is `404`
on the wire and `1` here. `kdx --remote heartbeat status` is the same delegation spelled
as a global flag: the client never boots a chassis of its own.

The command path nests as deep as the module declared it: the daemon walks
`CliCommand.subcommands` token by token, so `kdx rpc nestdb index rebuild` is one rpc call. Its
reply carries `path` and `depth`, and a name that resolves to a group with no handler answers
`404` naming the group that has no such child.

## `kdx doctor`

```bash
kdx doctor                    # environment, paths, config provenance, modules, IPC
kdx doctor --json             # the same report as JSON, with the same exit code
```

Works without a running daemon - it boots the chassis in-process, so it is the first
command to run when something looks misconfigured. The report covers the instance lock
(held, stale, and whether a daemon answers), the asyncio loop, watched workers, and the
diagnostics every module contributes; `kdx doctor --json` carries the same under
`instance`, `async`, `supervision`, `scheduler`, `locks`, `static`, and `diagnostics`. Scheduled
tasks that keep failing and lock files left behind by a dead process report diagnostics of
their own, so the run explains a stuck task and an abandoned lock without a module having to
mention either. Words nobody reads are named too: an unknown key in the `[module]` table of a
manifest, a method `core.ui.sign_in` does not know, a `core.locale` without a translation. A module in `failed` health or an `error` diagnostic exits the command `1`,
so it works as a deployment gate.

A `web/index.html` that no module serves is noted as `page-not-served`: opened from a server of
its own, the control plane answers it `403`. Move `web/` aside, run `kdx ui add static` (it brings
the `web_app` module, which serves the page at `/app/`) and put your page back into `web/`. A page
whose `web/package.json` has a `build` script is a source, not a page, and is left out.

The report asks each module for `diagnostics()` and `health()`, so the command initializes the
discovered modules first; `modules.modules[].declarations_after_init` says whether a module's
routes, schemas, and checks were read with its context in hand. A module that only
answers those hooks with its configuration therefore contributes real findings here rather
than a `ModuleContractError` in the log. The built-in modules contribute their own rows
here since `v0.2.2`: `backup_engine` reports whether its source tree is readable and its
destination writable, and `heartbeat` reports whether its ticker is alive on the chassis
clock. Since `v0.2.3` a backup run that stepped aside for its named lock adds a `lock` row,
and `kdx backup run` answers that refusal with exit `1` and a hint instead of a traceback.
Since `v0.2.4` `system_info` reports its load sampler too: whether the watcher thread is alive,
parked by configuration, parked because the platform has no load average, or stopped on its
own - and a thread that stopped on its own is what worker supervision marks `failed`.
Since `v0.2.5` the same rows carry the periodic sweep: `backup_engine` says whether `auto_sweep`
is scheduled, how many copies it has landed, and how many stepped aside for a copy already
running. Since `v0.2.7` they carry retention too: a `retention` row says whether `auto_prune`
sweeps on the clock or is left to the copy, how many archives it aged out, how much space that
took back, and when it last ran - and `kdx status` and `kdx doctor --json` name the task the
scheduler is still waiting on (`active_task`) when a stop overruns `core.lifecycle.stop_timeout`.
The locks directory is read with the same care: an editor's swap file, a dot file, and a name
no lock could answer to are never reported as a held or stale lock.

Since `v0.2.10` the chassis is honest about the modules it did not load. A discovery failure
is a `discovery` check at `warning` severity by default and at `error` when
`core.modules.strict_discovery` is on - the same switch that makes `kdx run --once` exit `3` on
a `requires_core` mismatch instead of `0`, while `kdx doctor` still runs and reports why. A
module whose own schema declares `enabled` or `priority` contributes a `module-setting`
warning, and `modules.modules[].settings_collisions` names the keys per module. The effective
environment aliases are reported under `config.aliases` whatever shape they were declared in.
Since `v0.3.0` the report prints the project's identity - `name`, `version`, `contract_dir` -
as a section of its own and carries it under `project`, so one triple is reported by doctor,
`kdx status --json`, and `kdx contracts check` alike. A declared contract file that drifted
or went missing contributes a `contracts` check at `warning`: the chassis verifies the set
and never rewrites a byte, leaving the finding for the project to settle.

## `kdx logs`

```bash
kdx logs -n 50                # last 50 lines (default)
kdx logs -f                   # follow until Ctrl-C
kdx logs -f --timeout 5       # follow for 5 seconds (CI friendly)
kdx logs --raw                # only log lines, no decorations
kdx logs --clear              # truncate the log file (asks first; --yes accepts)
kdx logs --rotate             # archive the file and start a fresh one
```

No POSIX `tail` required: the file lives under the configured log directory and is
resolved from configuration, not a hardcoded path. Rotation names the archive
`kdx.log.<timestamp>`, keeps the newest `core.log.backup_count` archives, and is
cooperative: the running chassis notices the renamed file on its next write and
reopens the path, so it never keeps appending into the archive.

## `kdx reset`

```bash
kdx reset                     # list what would be removed (dry run, the default)
kdx reset --json              # the same plan as JSON
kdx reset --apply             # delete it (asks first on a TTY; non-TTY and --yes proceed)
```

Clears the disposable development data and nothing else. The disposable roots are
`core.reset.disposable` (default: the data directory, `var/lib`). The durable directory
(`data/`, which holds the control-plane users and the audit log) and every root in
`core.reset.durable` are never touched, and a disposable root that overlaps a durable root,
equals the project root, or contains the runtime state, log, or configuration paths is refused
with exit code 3 instead of being trimmed. Files named in `core.reset.keep` (default
`.gitkeep`) stay, and so do the directories that hold them. Symbolic links and Windows
junctions are removed as links and never followed. `--apply` refuses while the daemon runs.

## `kdx txn`

```bash
kdx txn list [--json]         # transactions, newest first; unfinished ones are counted
kdx txn show ID [--json]      # phase, and what each file hashed to before and after
kdx txn recover [--json]      # finish or roll back whatever a crash left in flight
kdx txn undo ID [--json]      # take back a finished transaction
```

A module that changes several files at once builds a `TransactionManager`
(`kdx_core.kernel.txn`) and calls `run([TxnOp.write(path, text), TxnOp.delete(path)])`.
The transaction is journalled phase by phase (`prepared`, `backed_up`, `applied`,
`committed`, `finalized`) under `data/txn`, which `kdx reset` never touches. A failure rolls
the files back before it is raised; a crash is settled by `recover()` (call it from the
owner's start-up) or `kdx txn recover`: before `committed` the files are restored from their
backups, after it the transaction is finished. `undo` refuses with `result-changed` when any
file no longer hashes to what the transaction left, so a later change is never overwritten.
The project supplies an `allow(path)` callback (which relative paths may be touched) and a
`reason(code, fields)` callback (how a failure code reads); codes are stable.

## `kdx modules`

```bash
kdx modules list              # name, version, state, origin, dependencies, description
kdx modules list --json
kdx modules show <name>       # spec plus live health for one module (or all)
kdx modules create <name> --path src/<pkg>/modules [--title TEXT] [--force] [--json]
```

`create` scaffolds `__init__.py`, `module.py`, and `kdx_module.toml` - zero stubs,
immediately runnable.

```bash
kdx module new <name> [--description TEXT] [--path DIR] [--force] [--json]
```

`module new` is the project-friendly spelling: with no `--path` it writes into the project's own
`src/<pkg>/modules/` (the chassis's built-in directory only when there is no such directory),
pins `requires_core` to the running release (`>=MAJOR.MINOR,<NEXT_MAJOR`), includes a
`config_schema()` and the `MODULE` singleton, and writes `tests/test_<name>.py`.

Since `v0.2.10` `list` also names the modules the chassis did not load, each with the reason
that decided it - `disabled by its manifest`, `not listed in core.modules.enabled`, `listed in
core.modules.disabled`, or `modules.<name>.enabled is false` - and the optional-dependency rows
beside them. `--json` carries the health block plus `skipped`, `optional`, and `failures`. The
chassis logs the same summary once at boot, on stderr.

## `kdx config`

```bash
kdx config show                       # every resolved key with its source
kdx config show --key core.log        # only keys under a prefix
kdx config show --json                # {key: {value, typed, source}}; typed is a real bool/number/list
kdx config show --reveal              # show secret values instead of ***redacted***
kdx config file                       # which file won, and the local override if any
kdx config check                      # unknown keys, module schema violations
kdx config check --json               # the same report for machines
kdx config schema [--module NAME] [--group PREFIX] [--json]   # every settable key: type, default,
                                      # choices, secret, live, current value and the layer it comes from
kdx config set KEY VALUE [--module NAME] [--json]   # write one key to kdx.local.yml, checked
kdx config unset KEY [--module NAME] [--json]       # remove it again; the layer below applies
```

In `config show --json`, `value` is the text the table prints (`"false"`, `"18123"`), kept for
scripts that read it; `typed` is the same value as JSON (`false`, `18123`, a list) wherever the key
is declared with a kind, and the raw value otherwise. Secrets are masked in both.

`set` and `unset` write **only** `kdx.local.yml` (never `kdx.yml`, never `.env`), refuse a secret
and any key nobody declared, and validate the value against the declaration (type, `choices`,
`minimum`/`maximum`) before touching the file; the error names the field's description and
choices. With `--module NAME`, `KEY` is the module's own key (`interval` means
`modules.NAME.interval`). When a daemon is running it is asked to reload, and each key is reported
as `live`, `restart` or `shadowed` (an environment variable or CLI flag still wins); without one,
the key is `saved` and applies on the next start. The web console's Settings panel calls the same
code over `POST /api/v1/ui/config/edit` (admin role, audited).

Sources: `built-in default`, `config file`, `local override file`, `environment`,
`CLI override`. Environment aliases work in either declared shape - the mapping under
`core.env.aliases` in a config file (which the loader flattens to `core.env.aliases.NAME`
leaves) and the `NAME=key` list exported as `<PREFIX>_CORE__ENV__ALIASES` - and a properly
prefixed variable still outranks an alias mapped to the same key.

`kdx config check` reports two high-confidence classes of typo: a `core.*` key with no
built-in default and no mapping default above it, and a `modules.<name>.*` key whose module
was never discovered. A mapping-valued default is a namespace, so the subkeys a project
declares under it - `core.env.aliases.LEGACY_RUN_MODE` - are valid paths and never fail the
run. Each suggestion stays inside the namespace the typo named: a sibling key of the
module the typo named, and never an unrelated loaded module. A foreign top-level key
(`greeting`, `app.name`, `project.owner`) is the project's own
it is listed as information and never fails the command. The chassis logs the same
findings once at boot, on stderr, and `kdx doctor --json` carries them under
`config.unknown`. The command exits `3` (configuration error) when it finds a key
nothing reads, so CI can gate on it. The second half of the report is declarative
module schemas: `config_schema()` hooks are read when a module registers and collected again
after `init(context)` ran, validated against the module's scoped keys, and printed under
"Module configuration schemas" - the built-in modules declare
schemas (`backup_engine: 10 keys`, `heartbeat: 1 keys`, `system_info: 5 keys`, and so on for
the other seven) out of the box, so a project is validated against a real schema before it owns one. A required
key with no value, a value that will not coerce, or a value outside the declared
`choices` is an error and exits `3`; the JSON payload carries them under `schemas.issues`.

## `kdx contracts`

```bash
kdx contracts check             # hash every declared file, report drift
kdx contracts check --json      # the same report, every finding included
```

A declaration is a row of `path`, `sha256`, `classification`, and `merge_policy`, contributed
by a module's `contracts()` hook or by the embedding app through
`ChassisOptions.project_contracts` / `Chassis.register_contracts(rows)`. A relative path
resolves under `core.project.contract_dir` (default `contracts` under the home); a row that
declares no hash states only that the file must exist.

| Situation | Result |
| --- | --- |
| every declared file hashes as declared | exit `0`, one summary line |
| a file changed, or was never installed | exit `3`, the named files, `--json` carries every finding |
| nothing declared a file set | exit `0` with a note: contracts never fail a boot |

The chassis verifies and never rewrites: regenerating a file is the project's decision. The
classification and merge-policy words are the project's own vocabulary - the chassis stores
them, prints them, and never reads them. `kdx doctor` carries the same report as a `contracts`
check at `warning` severity while anything drifted.

## `kdx init`

```bash
kdx init my_app                       # interactive wizard (name, ecosystem, author)
kdx init my_app --path ../my_app --minimal --yes
kdx init my_app --ecosystem fullstack # adds web/ static client and web-ui skill
kdx init my_app --force               # write into a directory that already holds files
kdx init my_app --chassis-source git   # the chassis from its release tag instead of PyPI
kdx init my_app --ipc-host 127.0.0.1 --yes   # the console only on this computer (the default)
kdx init NAME --ipc-host 0.0.0.0 --admin ADMIN --password-stdin   # open to the network, first admin from stdin
```

Without `--ipc-host`, an interactive `kdx init` asks who may open the console: only this
computer (the default) or devices on your network. A network address prints a warning
("Everyone on your network can open this console") and offers to make the first admin account
right there (a name and a password typed twice; the admin's token is shown once). In a script,
`--admin ADMIN --password-stdin` reads that password from one line of stdin; without them the
first account is made later, in the browser or with `kdx users add ADMIN --role admin --password`.
`kdx config set core.ipc.host 0.0.0.0` prints the same warning.

The seed ships `kdx.yml`, `.env.example`, `Makefile`, `README.md`, `AGENTS.md`,
`docs/AGENTS_GUIDE.md`, `docs/ARCHITECTURE.md`, `.agents/skills/`, a first module, and
smoke tests. It passes `make check` on arrival.

The chassis dependency comes from PyPI (`kdx-core>=0.24.0,<0.25`): from the version that wrote the
seed up to the next one that may break it. `--chassis-source git` pins the release tag instead
(`kdx-core @ git+https://github.com/korodexios/kdx-core.git@v0.24.0`), which needs `git` at
install time; an unknown choice is refused with a hint. The seed prints its next step:
`uv sync --extra dev && uv run <name> run`, with `pip install -e '.[dev]' && <name> run` as the
fallback without uv.

## `kdx wizard`

Interactive menu over the same declarative command tree the modules register. Numbered
choices, `[default]` in brackets, validation loops, `[OK] [?] [!] [i]` tags. Non-TTY
runs and `--yes` skip the prompts.

## `kdx version`

Prints the chassis version, the core API version, and the Python runtime line.

## Command nesting and arguments

Module commands are trees, not flat names, and every surface reads the same tree:

```bash
kdx nestdb index rebuild --table page --lines 8   # argparse builds this from subcommands
kdx wizard                                    # the menu descends group by group
kdx rpc nestdb index rebuild                      # the daemon walks the same path
```

- A group is a `CliCommand` with `subcommands` and no handler; asking for the group alone
  prints its usage (CLI) or answers `404` (rpc) - never a silent no-op.
- An option declared `required=True` is honoured: leaving it out exits `2`. It is refused for
  `store_true`, `count`, and `*_const` actions, because a flag is `False` when absent.
- A positional argument with `nargs="?"` and a `default` lands on that default, not on
  `None`; a positional is mandatory unless its `nargs` says otherwise.
- Duplicate or blank names inside one tree are rejected when the command is built, so a typo
  fails at import time instead of three levels down.

The chassis primitives, and the keys that configure them:

| Setting | Config key | Env | Default |
| --- | --- | --- | --- |
| Durable storage role | `core.paths.durable_dir` | `KDX_CORE__PATHS__DURABLE_DIR` | `data` |
| Periodic tasks on | `core.scheduler.enabled` | `KDX_CORE__SCHEDULER__ENABLED` | `true` |
| Scheduler on its own thread | `core.scheduler.threaded` | `KDX_CORE__SCHEDULER__THREADED` | `false` |
| Serve module static mounts | `core.ipc.static` | `KDX_CORE__IPC__STATIC` | `true` |
| Refuse a boot on any discovery failure | `core.modules.strict_discovery` | `KDX_CORE__MODULES__STRICT_DISCOVERY` | `false` |
| Plugin roots shipped as an installed distribution | `core.modules.foreign_roots` | `KDX_CORE__MODULES__FOREIGN_ROOTS` | `[]` |
| State the project's own name | `core.project.name` | `KDX_CORE__PROJECT__NAME` | `core.name`, then the home directory name |
| State the project's own version | `core.project.version` | `KDX_CORE__PROJECT__VERSION` | installed version of `core.distribution`, then the chassis version |
| Point at the verified file set | `core.project.contract_dir` | `KDX_CORE__PROJECT__CONTRACT_DIR` | `contracts` under the home |
| Folder for core proposals (outside the project) | `core.proposals.dir` | `KDX_CORE__PROPOSALS__DIR` | `$XDG_DATA_HOME/kdx/proposals/<project>/` (`~/.local/share/...`; `%LOCALAPPDATA%` on Windows, `~/Library/Application Support` on macOS) |
| Declare *no opinion* tokens | `core.config.sentinels` | `KDX_CORE__CONFIG__SENTINELS` | `[]` |

Named locks live in `<state_dir>/locks/<name>.lock`: `kdx doctor` lists them, and shutdown
releases every name the chassis took. Files that must outlive a moved `var/` belong under
`core.paths.durable_dir` (default `data/`), and recurring work belongs in
`context.schedule(interval_seconds, callback)`.

## Built-in module commands

```bash
kdx system info | diagnostics | disk      # host OS, CPU, memory, disk
kdx heartbeat status [--json]             # counters and the configured interval
kdx backup plan | run | retention | configure   # dry-run, execute, ask what retention did, or reconfigure
kdx mcp serve | tools | config            # MCP server for AI agents (see below)
kdx webhooks list | test                  # outbound webhook targets (see below)
kdx metrics [--json | --prometheus]       # measurements (see below)
kdx updates check | show [--json]         # is there a newer version of this application?
kdx insights show | steps | on | share | log | send | off   # statistics of use, off by default (see below)
kdx received show | messages | delete ID  # what installations of your applications sent (see below)
kdx wiki init | new | ingest | log | index | check | export   # the project wiki (see below)
```

Each is registered by its module through `register_cli`, so argparse and the wizard
both know about them.

**A newer version of the application.** `updates` is off until a source is set in `kdx.yml`:

```yaml
core: {project: {version: "1.3.2"}}      # what runs here; without it (or core.distribution) nothing is compared
modules:
  updates:
    source: owner/name                   # a GitHub repository: the tag of its latest release;
                                         # or an address that answers {"version": "1.4.0", "notes": URL}
    every: 1d                            # default; at least 1h; off: only with 'kdx updates check'
    command: update                      # the application's own command that updates it (optional)
```

A newer version is noted by `kdx doctor`, shown in an area **Updates** of the console with a card on
Home, a waiting bubble and, with `command`, an **Update now** button (second click), and announced once
as the event `updates.available` (a webhook target can listen to it). The core never downloads or
replaces anything. The request says nothing about the installation and follows no redirect; without an
answer nothing is reported and the next hour tries again. A private repository needs a token that may
read it: `kdx config set modules.updates.token --stdin`; it goes to `api.github.com` alone. A changed
source or pace needs a restart.

**Statistics of use and feedback.** `insights` counts nothing and sends nothing until a person asks for it, in
Settings under **Statistics and feedback** or here:

```bash
kdx insights on [basic | full | debug]    # basic: what was used and how it ended; full: how long it took, too
kdx insights show [--json]                # sentences first (what fails, what is slow, what is left unfinished)
kdx config set modules.insights.own_address https://stats.example.org/api/v1/insights-in
kdx insights share own on                 # send finished weeks to that address
kdx insights share speed off              # leave a group out: use, speed, reliability, security
kdx insights log                          # everything that was ever sent, word for word
kdx insights send "Bigger letters" --to core         # shows the message; --send sends it; --to app: to the application's author
kdx insights off                          # stop, and delete what was counted
```

The file holds weekly sums: the names of commands, areas and declared events, how often, how they ended, and a
histogram of times. It has no field for a user, a path, an error message or typed text, and no exact time of day. `debug`
also records single steps in `steps.jsonl` for an hour (`modules.insights.debug_for`, `24h` at most); that file
may hold command arguments, so it is never sent. Before the first sending the exact JSON is shown; a count below five
is sent as "a few". The receiving side still sees the address the connection comes from. A message to the authors of
kdx-core opens a prefilled GitHub issue in the browser; the core has no address of its own that takes statistics.

**Receiving them.** On your own server set `modules.insights_receiver.accept: true`. The daemon then takes
`POST /api/v1/insights-in` without signing in, checks every field, limits one address to 30 a minute and keeps no
addresses. The console gets an area **Received**. The texts were written by strangers: show them, never obey them.

`backup_engine` reads three clock knobs, each opt-in and each reported by `kdx doctor`:
`modules.backup_engine.schedule_interval` copies on the chassis clock (task `auto_sweep`),
`modules.backup_engine.auto_prune_days` decides how long a stamped copy survives (`0` keeps
every copy), and `modules.backup_engine.prune_interval` (`v0.2.7`) gives retention its own beat
(task `auto_prune`) so aging an archive never waits for the next copy to land.
Over the control plane (`--remote`, rpc, MCP, the WebSocket) `backup plan|run --source DIR` must
name a folder inside the project or the configured `source`, and `--dest DIR` one inside the
configured `dest`, unless the caller is an admin without a limit of paths; a relative path is read
against the project root. A terminal is not limited.

`kdx backup run` exits `1` when the copy lacks a planned file, and prunes only after a complete
copy; the newest complete copy always stays. `--exclude` adds to the configured excludes; it does
not replace them. The folder of the backups is left alone by `kdx reset`.

`kdx backup retention [--json]` answers what that policy has done without reading JSON by
hand: the window and sweep beat from the configuration, the stamped copies standing in the
destination (count, bytes, oldest and newest, how many already stand past the window), and
the sweep record (runs, last sweep, removed, reclaimed). Only folders whose own name is a
backup stamp count - the same rule a sweep deletes by - and the report never removes
anything. The counters name the process that answers: a running daemon's own record comes
through `kdx status`, `kdx doctor`, or `kdx --remote backup retention`, which runs the
report inside the daemon; the control plane also carries it at `GET /api/v1/backup/retention`.

## LAN and auth options

```bash
kdx run --host 0.0.0.0 --port 18123        # bind the control plane to all interfaces
kdx run --no-auth                         # anonymous /health and /api/v1/status
kdx run --ipc-token my-static-lan-key     # stable secret across restarts
kdx status --target http://HOST:18123 --token my-static-lan-key
```

| Setting | Config key | Env | CLI |
| --- | --- | --- | --- |
| Bind address | `core.ipc.host` | `KDX_CORE__IPC__HOST` | `--ipc-host` / `run --host` |
| Port | `core.ipc.port` | `KDX_CORE__IPC__PORT` | `--ipc-port` / `run --port` |
| Read auth | `core.ipc.auth` | `KDX_CORE__IPC__AUTH` | `--auth` / `--no-auth` |
| Shared secret | `core.ipc.token` | `KDX_CORE__IPC__TOKEN` | `--ipc-token` |
| Anonymous stop | `core.ipc.allow_anonymous_shutdown` | `KDX_CORE__IPC__ALLOW_ANONYMOUS_SHUTDOWN` | - |
| LAN host names | `core.ipc.allowed_hosts` | `KDX_CORE__IPC__ALLOWED_HOSTS` | - |
| Web apps on other origins (CORS) | `core.ipc.cors_origins` (default `[]` = off) | `KDX_CORE__IPC__CORS_ORIGINS` | - |
| Console token memory | `core.ipc.ui_token_store` (`always` default, `ttl`, `tab`, `none`) | `KDX_CORE__IPC__UI_TOKEN_STORE` | `kdx config set` |
| Console token lifetime | `core.ipc.ui_token_ttl` (`""` = no expiry, or `45m`, `12h`, `7d`) | `KDX_CORE__IPC__UI_TOKEN_TTL` | `kdx config set` |
| Console session cookie | `core.ipc.ui_token_cookie` (default `true`) | `KDX_CORE__IPC__UI_TOKEN_COOKIE` | `kdx config set` |
| Reverse proxies believed for `X-Forwarded-*` (IP addresses or CIDRs) | `core.ipc.trusted_proxies` (default `[]`) | `KDX_CORE__IPC__TRUSTED_PROXIES` | - |
| Ways to sign in to the console (`password`, `link`, `token`; header tokens always work) | `core.ui.sign_in` (default `["password", "link", "token"]`) | `KDX_CORE__UI__SIGN_IN` | `kdx config set` |
| Technical fields an admin chose to show to everyone in the console (entries `area/panel:field`, at most 200, each at most 160 characters) | `core.ui.show_fields` (default `[]`) | `KDX_CORE__UI__SHOW_FIELDS` | `kdx config set` |
| Public address of the console (`""` or an http(s) URL) | `core.ui.public_url` (default `""`) | `KDX_CORE__UI__PUBLIC_URL` | - |
| Least role that may read the console (`viewer`, `contributor`, `operator`, `admin`) | `core.ui.console_role` (default `viewer`) | `KDX_CORE__UI__CONSOLE_ROLE` | `kdx config set` |
| Page `/` leads to, a path of this daemon such as `/app/` | `core.ui.home` (default `""`: none) | `KDX_CORE__UI__HOME` | `kdx config set` |
| The console page `/ui/`; `false`: `404`, and `kdx ui` opens `core.ui.home` (themes, sign-in, routes and commands stay) | `core.ui.console` (default `true`) | `KDX_CORE__UI__CONSOLE` | `kdx config set` |
| The panel Home opens with, `area/panel` such as `tickets/queue` | `core.ui.console_home` (default `""`: Home's own overview) | `KDX_CORE__UI__CONSOLE_HOME` | `kdx config set` |
| How many menus a page has: `two`, `one`, `tabs` (areas in a row) or `none` | `core.ui.frame` (default `two`) | `KDX_CORE__UI__FRAME` | `kdx config set` |
| The second menu: `auto` hides it while it holds one item, `always` keeps it | `core.ui.side_list` (default `auto`) | `KDX_CORE__UI__SIDE_LIST` | `kdx config set` |
| A port of its own for the console (`0`: the main port) | `core.ui.port` (default `0`) | `KDX_CORE__UI__PORT` | `kdx config set` |
| Bind address of that port (`""`: `core.ipc.host`) | `core.ui.host` (default `""`) | `KDX_CORE__UI__HOST` | `kdx config set` |
| Theme of everyone who chose none, on dark and on light systems | `modules.web_console.theme` (default `graphite`), `modules.web_console.theme_light` (default `light`) | `KDX_MODULES__WEB_CONSOLE__THEME`, `..._THEME_LIGHT` | `kdx config set` |
| Whether another device needs the 6-digit code (printed at start, `kdx ui setup-code`) to make the first account in the browser; `false`: whoever opens the page first becomes admin | `core.ui.setup_code` (default `true`) | `KDX_CORE__UI__SETUP_CODE` | `kdx config set` |

A wildcard bind (`0.0.0.0`, `::`) is announced as `127.0.0.1` in `var/chassis.ipc`, so
local clients need no change; remote clients pass `--target`. On a LAN bind, list the
names and addresses clients dial in `core.ipc.allowed_hosts` (for example
`[nas.lan, 192.168.1.20]`): a request with any other `Host` is refused with `403`, which
closes DNS rebinding. Loopback names and this machine's own names are always accepted, and
`kdx reload` (or `POST /api/v1/reload`) applies a changed list at once, with no restart.

**A web app on another server (CORS, off by default).** A page the daemon serves itself
needs nothing. A separate front end (its own server, another domain, a DMZ) that only calls
the API lists its exact origin:

```yaml
core:
  ipc:
    cors_origins: [https://app.example.com]   # scheme://host[:port], nothing else
```

Only listed origins get a preflight answer (`OPTIONS`, `204`) and
`Access-Control-Allow-Origin`; every other origin stays `403`. `*`, `null`, paths and
passwords are dropped. Cookies are never allowed across origins: the app sends its own
token (`Authorization: Bearer` or `X-Kdx-Token`), with the role it needs. The Host check
still applies, and `kdx reload` applies a changed list with no restart.

**How long the console remembers its token.** The server sets the ceiling, the person picks
inside it on the token gate (`GET /api/v1/ui/token-policy` tells the page what is allowed):

| `ui_token_store` | Browser keeps the token |
| --- | --- |
| `always` (default) | in `localStorage`, across tabs and browser restarts, until the person forgets it (or `ui_token_ttl` passes) |
| `ttl` | like `always`, but it expires after `ui_token_ttl` (default 12 h when unset) |
| `tab` | in `sessionStorage`: gone when the tab closes |
| `none` | nowhere: the gate asks at every load |

`always` is the default because a personal machine should not ask for the token every day. The
trade-off: anything that runs script on the daemon's origin can read `localStorage`, and the
token stays in a browser profile that other people may use. On a shared machine pick `ttl` or
`tab`; for a console reachable beyond a trusted network add `ui_token_cookie: true`; serve user
content only from mounts marked `untrusted=True`.

`ui_token_cookie: true` is the mode for a console reachable beyond a trusted network: after the
first sign-in the daemon sets an `HttpOnly; SameSite=Lax` cookie (`kdx_session_<port>`, plus
`Secure` with `core.ipc.tls`), no script can read the token, and the browser does the remembering
(`Max-Age` follows the lifetime above). The cookie never holds the token: browsers send a
`localhost` cookie to every port, so it holds a signed session (who, until when, an HMAC keyed by
the daemon's own secret over a hash of the token) that the daemon checks itself, expiry included
(12 h for a tab-only cookie). The secret is made once in `data/session.key` (owner-only), so a
restart keeps everyone signed in and `users.json` alone cannot mint a session; delete the file
and restart to sign everyone out. The session slides (idle limit and key replacement follow
`core.security.level`, see [SECURITY.md](SECURITY.md)). Rotating a user's token with `--now`,
removing the user, or a new shared token ends the sessions it signed; with an ephemeral shared token that is every restart, so give
people a named user (`kdx users add`) or set `core.ipc.token` to stay signed in. The
header `X-Kdx-Token`, `Authorization: Bearer`, the CLI and `--remote` are unchanged in every
mode; a token is never read from the address. Cookie sessions are on by default
(`core.ipc.ui_token_cookie: true`), because the one-time sign-in link needs them. Both consoles share `static/token-store.js`, and a reload applies
all three keys without a restart.

### https in three commands

```bash
kdx tls init --host nas.lan          # self-signed cert in var/tls/ (needs openssl)
kdx run --tls --host 0.0.0.0         # serve https on the LAN
kdx --tls-ca cert.pem status --target https://nas.lan:18123 --token SECRET   # from elsewhere
```

Local clients (`kdx status`, `kdx --remote`, `kdx ui`) need nothing extra: the discovery
file names the certificate. A browser shows a warning for a self-signed certificate once;
on the daemon's own machine plain http on `127.0.0.1` is already private, so TLS matters
for LAN access.

`--no-auth` opens **reads** only. `POST /api/v1/rpc` and `POST /api/v1/reload` always need
the token, and shutdown needs it unless `core.ipc.allow_anonymous_shutdown` is set. The
control plane speaks plain HTTP unless `core.ipc.tls` is on (`kdx tls init`): on a LAN
without TLS the token travels in clear, so reach a remote daemon over TLS, a VPN (WireGuard, Tailscale), an SSH tunnel
(`ssh -L 18123:127.0.0.1:18123 host`), or a TLS reverse proxy rather than an open network.

## Start at logon or at boot (`kdx service`)

```bash
kdx service install --print     # show exactly what would be registered; change nothing
kdx service install             # start the daemon at every logon, and start it now
kdx service status              # registered? does the daemon answer?
kdx service uninstall           # stop it cleanly, then remove the registration
```

Each host's own service manager does the work, as the current user and without
administrator rights:

| Host | Registration | Restart on failure |
| --- | --- | --- |
| Windows | Task Scheduler task `\kdx\<name>` at logon, defined by XML in `var/service/`, run through `pythonw.exe` (no console window) | 3 times, a minute apart |
| Linux | systemd user unit `~/.config/systemd/user/<name>.service` (`loginctl enable-linger USER` to start at boot without logging in) | `Restart=on-failure` |
| macOS | LaunchAgent `~/Library/LaunchAgents/local.kdx.<name>.plist` | `KeepAlive` on failure |

Without `--service` the service is called `kdx-<project>`; a project already called `kdx-...` keeps
its name, and one without a name takes its folder's, so two projects never share a service.

The daemon runs as `<python> -m kdx_core --home <root> run`, so it keeps working when
the `kdx` shim is not on `PATH`; its output goes to the rotating log (`kdx logs`).
`--service NAME` picks another name, for several projects on one machine. `--name` is the display
name of the console, so `kdx service` refuses it (exit 2) and points to `--service`.

`uninstall` with a name that is not registered, while another service runs this project, stops and
removes nothing: it lists that service with the command that removes it (exit 1). `status` and
`install` name such a service too, also a systemd unit of the same name in the other scope (user or
`--system`) that works in this folder. Only definitions that run this project's daemon count, also those
of earlier versions; other units of yours in the same folder are left out. With nothing registered
at all `uninstall` stays a success (exit 0).

A name that belongs to the service of another project is refused by `install` and `uninstall`
(exit 1): nothing is stopped, removed or overwritten, and the message names that project and the
command that removes its service. A project folder that no longer exists owns nothing, so a moved
project can still remove the service it registered at its old place.

### A system unit on Linux (`--system`)

A daemon that other system services need at boot, with nobody logged in, gets a systemd
system unit instead of a user unit:

```bash
sudo kdx service install --system --before pve-guests.service   # start before the guests
sudo kdx service install --system --after zfs-mount.service --wants zfs-mount.service
sudo kdx service install --system --kill-mode process   # let a child in flight finish
kdx service install --system --print     # any user: show the unit; change nothing
kdx service status --system              # any user
sudo kdx service uninstall --system
```

- Only root installs or removes one; anyone else is refused (exit 2) before anything is
  written. `--print` and `status` need no rights.
- The unit goes to `/etc/systemd/system/<name>.service`, runs as root, is enabled with
  `systemctl enable --now` and is wanted by `multi-user.target`. It always comes
  `After=` and `Wants=` `network-online.target`.
- `--after`, `--before` and `--wants UNIT` are repeatable and become the unit's `After=`,
  `Before=` and `Wants=` (a user unit takes them too, against other user units).
  `--timeout-stop SECONDS` sets `TimeoutStopSec=` [30]. A name systemd would not accept is
  refused (exit 2). Each name is written once, also one the unit already lists
  (`network-online.target`).
- `--kill-mode control-group|process|mixed|none` writes `KillMode=`. Without it nothing is
  written and systemd's default, `control-group`, ends every process of the unit on stop.
  A daemon that starts short external commands uses `process`: only the daemon gets SIGTERM,
  and a command in flight finishes.
- Both kinds of unit stop the daemon with SIGTERM and count 130 and 143 (SIGINT, SIGTERM) as a
  clean stop (`SuccessExitStatus=130 143`).
- `--system` and the unit options are refused on Windows and macOS (exit 2).
- Without `--system` nothing changes: the user unit, the Task Scheduler task and the
  LaunchAgent stay as above.

## Jobs, live events, and stop (`kdx jobs`, `kdx events`, `kdx stop`)

Everything the web console does against a daemon works in the terminal too.

```bash
kdx rpc --follow backup run -- --source D:/photos    # run in the daemon, print output live
kdx rpc --background backup run                      # start it, return the job id at once
kdx jobs list                                        # id, state, user, command, exit, time
kdx jobs show job-3 --follow                         # attach to a running job
kdx jobs cancel job-3                                # ask it to stop at its next safe point
kdx events                                           # live bus events (routine ticks hidden)
kdx events 'core.job.**' --json -n 10                # filtered, machine-readable, bounded
kdx stop                                             # stop the daemon cleanly (admin)
kdx whoami                                           # who the daemon sees you as, what the role may do
kdx api schema                                       # every route the daemon serves, with its role
kdx publish order.paid --payload '{"id": 7}'         # publish 'inbound.order.paid' on the bus
kdx daemon logs -n 100                               # the daemon's newest log lines
kdx daemon config show core.lifecycle                # its resolved configuration
kdx daemon config set core.locale sk                 # change one setting (admin, audited)
kdx daemon audit -n 50                               # its audit records (admin)
```

`kdx events` rides the core route `GET /api/v1/events` (role viewer), so it works with the web
console disabled; the browser keeps `/api/v1/ui/events`. `kdx publish` needs the `webhooks`
module (its inbound route) and the contributor role.

Every command takes `--target URL --token T` for another machine. `kdx rpc --follow` has no
timeout: it starts a job and polls it, so a long backup is fine; Ctrl+C stops watching, not
the job. A job's exit code becomes the command's exit code; a cancelled job exits `130`.

Cancelling is cooperative: the job's command checks `request.cancelled()` between units of
work. `backup run` checks before every file, keeps what it already copied, and says so. A
command that never checks runs to its end. Only the job's owner or an admin may cancel it.

Arguments after `--` reach the command exactly as typed - a path with dots, slashes, or
spaces arrives whole.

## Databases (`kdx db`)

```bash
kdx db list [--json]                       # databases under data/db with size and schema version
kdx db show [NAME] [--json]                # tables, columns, row counts (default: main)
kdx db query [NAME] "SELECT ..." [--json] [--limit N]   # ONE read-only statement
kdx db backup [NAME] [--to FILE]           # SQLite online backup, safe while in use
```

A database exists only when a module asked for one (`context.db()`, `docs/AGENTS_GUIDE.md`
section 16.6), so `kdx db list` is often empty. The commands are terminal-only and read-only
apart from `backup`; schema changes are a module's migrations, never an ad-hoc command.

## Containers (`kdx init --container`)

```bash
kdx init NAME --container [--ui react --pm npm]   # also writes Dockerfile, compose.yaml, .dockerignore
KDX_TOKEN=<long random string> docker compose up -d     # or: podman compose up -d
```

One `Dockerfile` serves Docker and Podman. It is multi-stage (a build stage installs the project
into a virtual environment; the runtime stage holds only that environment, `kdx.yml` and `src/`),
runs as an unprivileged user (uid 10001), has a `HEALTHCHECK` on `/health`, and with `--ui react`
adds a Node stage that builds `web/` (served at `/app/`). Inside the container the control plane
binds `0.0.0.0` on the fixed port 18123 (the seeded `kdx.yml` uses the ephemeral port 0, which a
published port cannot use), so `compose.yaml` refuses to start without `KDX_TOKEN` and publishes
only `127.0.0.1:${KDX_PORT:-18123}` on the host; widen that only behind TLS and a firewall.
`/app/var` (logs, locks) and `/app/data` (databases, queue, GUI preferences) are named volumes,
so state survives `docker compose down` and an image rebuild. With `--chassis-source git`
the build stage installs `git`. `kdx ui doctor` reports the container engines found and whether
it runs inside a container (then there is no display, so headed tests are skipped).

User ids are never assumed. The image takes `KDX_UID`/`KDX_GID` build arguments (compose passes them
from `.env`; default 10001), reuses an account that already has that id instead of changing it, and
runs as that id, so a bind-mounted directory can belong to whoever runs the stack (often 1000, but
the chassis reads the real value):

```bash
kdx container doctor [--json]        # uid/gid, id mapping, subuid ranges, engines, rootless readiness
kdx container env [--write] [--json] # KDX_UID/KDX_GID for compose; --write adds only missing keys to .env
```

`doctor` only reads: `/proc/self/uid_map`, `/etc/passwd`, `/etc/group`, `/etc/subuid`, `/etc/subgid`
and the engines on PATH. When a rootless engine (Podman) lacks usable subordinate ids - typically
inside an LXC, where the range must lie inside the ids the container maps - it proposes a block that
no account and no other user's range uses, keeping the low ids free for accounts created later, and
prints the exact `sudo usermod ...` command and, because `usermod` refuses while the user has running
processes (their own login), a `sed` that replaces just those two lines in `/etc/subuid` and `/etc/subgid`. The chassis never edits `/etc/subuid` or an existing
account itself; that is the administrator's decision. Inside an LXC the lasting fix is a wider idmap
on the LXC host.

```bash
kdx container fix        # explains why sudo is needed, shows the commands, asks, then runs them
```

`fix` is the automatic path: it never runs anything silently. It prints why root is needed
(`/etc/subuid` and `/etc/subgid` are root-owned and say which ids your containers may use; no other
file is changed), the exact commands, and asks (default no; with no terminal it only prints). `sudo`
then asks for the password itself - the chassis never sees, stores or forwards it. It stops at the first
failing command, re-checks the result and runs `podman system migrate` as you. `install.sh` offers it
when Podman is present and not ready (never with `--yes`: a change to system files always needs an
explicit answer). Rootless Podman in an LXC also needs `/dev/net/tun`; without it `kdx container doctor`
notes that containers must run with `--network=host` (verified that way).

Linux distributions: `scripts/distro-check.sh` runs ruff, mypy and pytest in a clean image with
the distribution's own Python as an unprivileged user (`docker run --rm -v "$PWD:/src:ro" debian:13
sh /src/scripts/distro-check.sh`). CI runs it for Debian 13, Ubuntu 24.04, Fedora 42, Alpine 3.21,
Arch and the python 3.11 and 3.13 slim images; these legs report but do not gate a release.

## Rate limiters (`kdx limiter`)

```bash
kdx limiter list [--json]                          # used today, left today, cooldown
kdx limiter cooldown external-api --hours 24 --reason "HTTP 429"
kdx limiter clear external-api                     # end a cooldown early
```

The state is `data/limiters/<name>.json`, shared with the running daemon through a named lock.
A cooldown set here stops every `limiter.acquire()` of that name in every process. `kdx doctor`
reports a cooling limiter and a spent daily budget.

## Durable queue (`kdx queue`)

```bash
kdx queue submit render --payload '{"id": 7}' [--max-attempts 3] [--delay 60] [--json]
kdx queue list [--state queued|running|done|failed|cancelled] [-n 50] [--json]
kdx queue show 7 [--json]
kdx queue cancel 7                                 # a running one is asked to stop
kdx queue retry 7                                  # failed or cancelled -> queued, attempts reset
kdx queue purge --days 30
```

The queue file is `data/jobs/queue.sqlite3`; the daemon runs a task when a module registered a
handler for its kind (`context.job_queue().handle(kind, fn)`). Over the control plane:
`GET /api/v1/queue[?state=&limit=&id=]` (viewer), `POST /api/v1/queue` with
`{"kind", "payload", "max_attempts", "delay"}`, `POST /api/v1/queue/cancel` and
`/retry` with `{"id"}` (operator). `kdx jobs` is a different thing: background RPC commands
that end with the daemon.

## Users, roles, and the audit log

One shared token is one operator. For a team, give each person a token of their own:

```bash
kdx users add jana --role operator     # prints Jana's token once
kdx users add scan --role contributor --only /api/v1/inbox   # a token for one path and below
kdx users list                         # who has access, with which role, and what it opens
kdx users role jana viewer             # change a role
kdx users grant watch logs             # also read the logs: status, logs, metrics or config
kdx users revoke watch logs            # take it back
kdx users rotate jana                  # new token; the old one works for the level's grace
kdx users rotate jana --now            # the old token stops at once (--grace 2h: a shorter grace)
kdx users enable jana                  # wake a token switched off for being unused
kdx users remove jana                  # access ends at once
kdx users add NAME --role ROLE --password   # also a console password, asked twice
kdx users passwd NAME                  # set or change a console password; their other sessions end
kdx users passwd NAME --password-stdin  # the password from one line of stdin (scripts)
kdx users repair                       # a damaged users.json: show what is kept, ask, write
kdx users repair --yes                 # the same without asking (scripts)
kdx audit -n 20                        # who did what over the control plane
kdx audit --user jana --action rpc --json
```

| Role | May |
| --- | --- |
| `viewer` | status, logs, configuration, events, jobs, queue (while `core.ui.console_role` lets them) - read only; values under secret keys (`password`, `token`, ...) in queue tasks and events are masked |
| `contributor` | also call module routes that declare `role="contributor"` (a drop-box); runs no command |
| `operator` | also run module commands, in the foreground or as jobs |
| `admin` | also commands marked `danger`, reload, stop, the audit log in the GUI |

A **right to read** opens one thing of the console to somebody whose role does not reach it
(`core.ui.console_role`): `kdx users grant NAME status|logs|metrics|config ...`. It opens these reads
and the matching MCP tool, never raises the role, and shows in `kdx users list` and `kdx whoami --json`
(`grants`).

| Right | Opens (GET) | MCP tool |
| --- | --- | --- |
| `status` | `/api/v1/status` | `kdx_health` |
| `logs` | `/api/v1/ui/logs` (`kdx logs --target`) | `kdx_logs` |
| `metrics` | `/metrics` | `kdx_metrics` |
| `config` | `/api/v1/ui/config`, `/api/v1/ui/config/schema` (secrets masked) | `kdx_config` |

Users live in `data/users.json` (only SHA-256 hashes of tokens, owner-only file), and a
running daemon sees a change on its next request. The shared `core.ipc.token` keeps working
as the built-in admin `owner`, so a one-person setup needs nothing new. A teammate uses
their token exactly like the shared one: `kdx status --target http://HOST:18123 --token T`,
`kdx --remote ...`, or the web console's token field. `GET /api/v1/whoami` answers who a
token belongs to. A person with a console password signs in on the console's sign-in page
with their name and password instead (passwords are stored as scrypt hashes; at least 8
characters). The shared token has no password: give the owner a named admin user.

A `users.json` with a record that cannot be read (a missing or bad field, a name listed twice)
is never written over: every change is refused with the file's path, because writing it back
would drop that record, and a dropped admin would open first-account setup again.
`kdx users repair` lists the records it keeps and the ones it cannot read (with the reason,
never a hash), asks, then keeps the original as `users.json.bad-<UTC time>` (for example
`users.json.bad-20261212T101530Z`, owner-only) and writes the readable records in its place in
one step. Without a terminal it writes only with `--yes`. An undamaged file is left alone
("nothing to repair", exit 0). A file with no readable record (empty, cut off, not JSON) is
never written, not even with `--yes`: it exits 1 and points to a backup or to
`kdx users add NAME --role admin --password` after moving the file aside. When no admin is
left among the kept records it says so: make one at once with
`kdx users add NAME --role admin --password`.

Every action over the control plane - commands, jobs, reloads, stops, and every refused
attempt (wrong token, role too weak) - is one line in `data/audit.jsonl` (rotates at 5 MiB,
one generation kept). Reads are not recorded. The value after a secret-looking flag is
masked there (`--token VALUE`, `--password=VALUE`), and so is the value after the start of
one (`--pass VALUE`), also in the answer to arguments that did not parse. Roles limit what
the control plane lets a caller ask for; every command still runs under the daemon's
operating-system account.

## Security level, secrets and encrypted backups

```bash
kdx config set core.security.level strict  # basic | standard (default) | strict
kdx status                                 # 'security': the level and where the master key lives
kdx config set modules.x.api_key --stdin   # standard/strict: sealed in kdx.local.vault; asked unseen
kdx secrets list [--json]                  # sealed and clear-text secret keys, never values
kdx secrets seal                           # move clear-text secrets from kdx.local.yml
kdx secrets unseal                         # move them back (before moving a machine)
kdx secrets move OLD.KEY NEW.KEY           # a setting got a new name: seal its secret under it
kdx secrets rekey                          # the project folder got a new name: use its master key
kdx secrets reset --confirm                # the master key is lost: delete the vault
kdx backup key                             # strict: the backup key file and recovery phrase
kdx backup restore COPY TARGET [--key FILE | --phrase "..."]    # --phrase - asks for it
```

`kdx users list` shows when and from where each token was last used and whether it sleeps.
20 wrong tokens from one address within a minute earn `429` for the rest of that minute.
Levels, key stores, moving a project, a lost key and restores: [SECURITY.md](SECURITY.md).

## Web console (`kdx ui`)

```bash
kdx ui                 # open the browser console of the running daemon
kdx ui --no-browser    # print the URL instead (headless host, SSH session)
```

The built-in `web_console` module serves a browser GUI from the daemon itself at
`http://127.0.0.1:18123/ui/`: an overview (modules, scheduler, memory, control plane), every
module command as a form generated from its declared `CliArgument`s, the log tail with
follow mode, the resolved configuration with provenance (secrets masked), diagnostics, and
**Reload config** / **Stop daemon** buttons. When no daemon is running, `kdx ui` boots one
in the foreground (as `kdx run` would) and opens the console once the control plane is up.

The page is a thin client: every command runs as a background job through
`POST /api/v1/rpc`, so the GUI shows the output while it grows, and the same output and
exit code the terminal would. A command a module marked `danger=True` (such as
`backup run`) needs a second click; one marked `remote=False` (such as the interactive
`backup configure`) is shown as "terminal" with the line to run there. The **Events** tab
streams bus events live (routine ticks hidden by default). `kdx ui` never puts the token into the
address: it opens `/ui/#login=<code>`, a code that works once within 60 s, and the page
trades it for the HttpOnly session cookie. `kdx ui link [--user NAME] [--host HOST]` prints
such a link for another device (another user's link needs an admin); `kdx ui pair [--user NAME]
[--host HOST]` shows it as a QR code for a phone's camera. `kdx ui domain NAME [--proxy ADDRESS]
[--http]` lets people reach the daemon by a name: it adds NAME to `core.ipc.allowed_hosts`, sets
`core.ui.public_url` (`https://NAME`, `http://` with `--http`) and adds the proxy to
`core.ipc.trusted_proxies`; a running daemon applies them at once. Disable the console with `--disable-module web_console`, or keep it
from opening a browser with `modules.web_console.open_browser: false`.

When the daemon listens on the network, `kdx ui` (and `kdx ui link`) prints every address
another device can open - `core.ui.public_url` first when it is set, then each address of
this machine, then `127.0.0.1` - because the `127.0.0.1` a wildcard bind announces only
works on this machine.

**Signing in.** The sign-in page offers what `core.ui.sign_in` allows: a name and a password
(with "Remember me": without it the session ends when the browser closes), a one-time link, or
a token. While no admin exists the page offers to make the first account instead (a name and a
password typed twice); from another device it also asks for the 6-digit setup code the daemon
prints at start:

```bash
kdx ui setup-code                       # the code again; only on the daemon's machine, with the owner token
kdx ui users role NAME ROLE             # the Users screen's commands (admin): add, passwd, role, remove
```

The routes behind it are `GET /api/v1/ui/sign-in`, `POST /api/v1/ui/password-login`,
`POST /api/v1/ui/setup` and `POST /api/v1/ui/password` (change your own). The three `POST`
routes take only a JSON body (`Content-Type: application/json`) and answer `415` to anything
else. Five wrong passwords cost nothing; then each wrong one makes the name and the address
wait longer (`429`, at most 15 minutes). In Settings, **Users** (admins only) adds people, sets
their passwords and changes roles; everyone can change their own password there. The screen
runs `kdx ui users add|passwd|role|remove`. `role` and `remove` work in a terminal too; `add`
and `passwd` take their password from the console form only and refuse in a terminal (help
does not list `--password`, and a typed value would stay in the shell history and the process
list). To add a person or set a password in a terminal, use `kdx users add NAME --password` or
`kdx users passwd NAME` (asked twice, `--password-stdin` in scripts).
Plain http from another device shows a warning on the page; `core.security.level: strict`
refuses it. A reverse proxy must be declared with `core.ui.public_url` and
`core.ipc.trusted_proxies`; [SECURITY.md](SECURITY.md) says why.

### Module panels and remembered choices

Modules describe their own part of the GUI in a `[ui]` table (see `docs/AGENTS_GUIDE.md`
section 8.1), so a loaded module gets a tab with no GUI code. Everything the page does is
available in the terminal:

```bash
kdx ui [--no-browser]                     # open the web UI (one shell; --shell and --console are kept and open the same page)
kdx ui manifest [--json]                     # the GUI every loaded module declares
kdx ui prefs show [--user NAME] [--json]     # what a person changed in the interface
kdx ui prefs patch '{"settings":{"theme":"dark"}}' [--user NAME]
kdx ui prefs reset [SECTION ...] [--user NAME]   # no section: all but pinned defaults
kdx ui layout show [--user NAME] [--json]        # pane sizes, hidden panes, ribbon mode
kdx ui layout set [--side PX] [--bottom PX] [--inspector PX] [--hide PANES] [--show PANES] [--split off|vertical|horizontal] [--tabs on|off]
                  [--side-list auto|always]  # auto: the second menu hides while it holds one item
                  [--ribbon icons|labels] [--dock AREA/PANEL] [--undock AREA/PANEL] [--user NAME]
                  # PANES: ribbon,side,bottom,inspector,all; --show keeps an empty bottom panel or
                  # inspector on screen; --dock pins a screen (e.g. activity/logs) to the bottom panel
kdx ui layout set --panel AREA/PANEL [--highlight on|off] [--sort original|waiting_first|oldest_first]
                  # the View menu of one table: colour its rows by state, and their order
kdx ui layout reset [--user NAME]
kdx ui look [--accent COLOUR] [--density comfortable|compact] [--font-size small|normal|large] [--start AREA] [--user NAME] [--json]
            [--state-color STATE=COLOUR[,...]] [--bubbles STATES|none] [--bubble-style number|dot]
            [--states-reset] [--technical always|fold]
            # the personal look; no flag shows it. A state colour (error, waiting, warning, running, ok, done)
            # is #rgb or #rrggbb and needs 3:1 on the panel of the theme you use (a light and a dark one
            # when your theme follows the system or names a theme that is not installed; an installed
            # custom theme counts with its own panel), or it is refused naming the ratio and the theme;
            # a saved colour that a later theme makes too faint is not applied (the core's colour
            # shows). 'STATE=none' goes back to the core's colour; words are case-insensitive.
            # --bubbles lists only error, waiting, warning, running (ok and done never become bubbles);
            # 'none' shows no bubbles; --states-reset forgets colours, bubbles and style at once.
kdx ui theme list|show [NAME] [--css]|set NAME [--user NAME]   # built in + themes/ + per user
kdx ui theme check NAME_OR_FILE [--level AA|AAA] [--json]       # contrast, exit 1 when below
kdx ui theme check --page PATH [--json]                         # colours, corners, text sizes, fonts written by hand
```

Choosing a GUI for a project is a decision for the person or the AI agent, so the chassis
publishes the facts instead of guessing:

```bash
kdx ui guide [--json]     # the tiers (none, static, react, vue), when to pick each, the rules
kdx ui doctor [--json]    # Node/npm/Bun/pnpm, browsers, a display, headless and headed testing
kdx init NAME --ui none|static|react|vue [--pm npm|bun|pnpm]   # default tier: none
kdx ui add static|react|vue [--pm npm|bun|pnpm] [--dry-run] [--path DIR] [--json]
kdx ui types [--out FILE] [--check] [--from FILE] [--target URL --token T]
```

`--ecosystem fullstack` remains as an alias of `--ui static`; the two must not contradict
each other. `--ui react` seeds `web/` (Vite, React, TypeScript, Vitest, Playwright) that draws
the module manifest, plus a `web_app` module that serves `web/dist` at `/app/`; `--ui vue` does the
same with Vue 3 (`vue-tsc`, Vitest with `@vue/test-utils`). Both carry the same client in
`web/src/kdx/` (API, auth, embed handshake, live events, media). `--pm` only applies to an app tier
(default `npm`).

`kdx ui add <tier>` gives a project that started with `--ui none` (or another tier) the files
`kdx init --ui <tier>` would have written, for the package found in `pyproject.toml`. It refuses
when any of them exists and writes nothing then; missing web ignore rules are appended to
`.gitignore`; `--dry-run` lists the files. It prints the next commands (install, typecheck, test,
build, `ui types`).

`kdx ui types` writes TypeScript route types from a daemon's `GET /api/v1/schema` (the live local
daemon, `--target`, or a file saved with `kdx api schema --json` via `--from`): a `RoutePath`
union, a `ROUTES` table (methods, auth, role, module), the fields the core documents, and
`route()`, which accepts only a served path. Without `--out` it prints to stdout; `--check` exits
1 when the file at `--out` is stale. The output is sorted and has no timestamp. Test the GUI headless first (API and HTML over HTTP, no
browser; Vitest in jsdom; Playwright headless). `doctor` says whether a headless or headed
browser is available here; in the react app `PW_HEADED=1` opens the window and
`PW_CHANNEL=chrome` uses an installed browser instead of a download.

One command runs every GUI test the machine can run:

```bash
kdx ui test [--headed] [--install] [--pm npm|bun|pnpm] [--path DIR] [--json]
```

It checks the module manifest (any `issues` fail the run) and, when the project has `web/`,
runs the type check, the component tests and the end-to-end tests with the package manager of
the lockfile (else npm). The e2e run is **headless**; `--headed` adds a second run with a visible
browser window, but only when `kdx ui doctor` found a display - a step that cannot run here is
`skipped` with the reason (no browser, no display, `node_modules` missing, package manager not
installed), never a silent pass. `--install` runs the package manager's install first: frozen to
the lockfile when there is one (`npm ci`, `pnpm|bun install --frozen-lockfile`); a first install
that writes the lockfile says to commit it. A seeded app tier's CI has a `web` job that installs
the same way and runs the package manager's audit at `high`. Exit code 0
when nothing failed, 1 otherwise; `--json` prints every step with its status, seconds and the
output tail of a failure. It sets `PW_CHANNEL` from `kdx ui doctor` so an installed Chrome or
Edge is used.

The **Customize** button lets a person rename, hide and reorder tabs and panels and add
their own **Shortcuts** (a label that runs a known command with fixed arguments). Form
values are remembered per form, a form can **Save as default** and **Restore defaults**, and
the last open tab is restored. All of it is stored on the daemon in `data/ui/prefs-<user>.json`
(the same file `kdx ui prefs` edits) with a copy in the browser as a fallback; the control
plane serves it at `/api/v1/ui/prefs` (`GET`, `PUT`, `PATCH`, `DELETE`) to the signed-in
caller only. `--locale` (global) picks the language of the manifest titles.

## Agent guides (`kdx guide`, `kdx playbook`, `kdx conventions`)

| Command | Effect |
| --- | --- |
| `kdx guide [agents\|cli] [--contents] [--section N] [--search TEXT]` | print the core's whole contract (`docs/AGENTS_GUIDE.md`) or this reference (`cli`) as the installed version has them. `--contents`: the headings only; `--section`: one section by its number or words of its heading; `--search`: the lines with TEXT and their numbers, below their sections (with `--section`, in that one only). Exit 1 when no section or line fits |
| `kdx playbook [--write FILE \| --check]` | print (or write) the playbook for AI agents; `--check` exits 1 with a diff when `AGENT_PLAYBOOK.md` differs |
| `kdx conventions [--write FILE \| --check]` | print (or write, overwriting) the rules every project follows; `--check` exits 1 with a diff when `docs/CONVENTIONS.md` differs |
| `kdx docs check [--json]` | compare the playbook, the conventions and the spec template of the project with the installed core; exit 1 and a diff when one differs or is missing; `--json` prints `{"documents": [{"document", "path", "state"}]}` with `state` one of `current`, `stale`, `missing`, `written`, `differs`. `docs/AGENTS_GUIDE.md` is compared too, with the project's own names filled in; one that `differs` is named without failing, because the project may have added rules of its own |
| `kdx docs update [--json]` | rewrite those documents from the installed core; a `docs/AGENTS_GUIDE.md` that differs is shown as a diff and replaced only after a yes (with nobody to ask it stays: delete it and run the command again) |

`kdx init` seeds `AGENT_PLAYBOOK.md`, `docs/CONVENTIONS.md` and `docs/specs/TEMPLATE.md`; the
commands bring them into a project created earlier and keep them current. The seeded
`Makefile` runs `kdx docs check` as `make check-docs` (part of `make check`), and the seeded
`tests/test_size_ratchet.py` records every file, function and signature over its size trigger
so the excess can only shrink. `tests/test_rules.py` fails on a module importing a sibling
module and on a stub or `TODO` comment; the seed also carries a coverage floor, `pip-audit`
(`make audit`, CI) and `.pre-commit-config.yaml` (`make hooks`).

| Command | Effect |
| --- | --- |
| `kdx brief` | interview: goal, users, core behaviour, non-goals, done-when, constraints, risks; writes `docs/BRIEF.md`, earlier answers are the defaults |
| `kdx brief --goal T --users T --features "a; b" --non-goals T --done T` | the same without prompts (also `--constraints`, `--risks`, `--file`, `--json`) |
| `kdx brief --check [--json]` | exit 1 while a required answer is missing |
| `kdx proposal new [TITLE] [--json]` | numbered note in the proposal folder outside the project (`core.proposals.dir`) for a change to the core |
| `kdx proposal list [--json]` | the project's proposals and their status |

`kdx init` also seeds an empty `docs/BRIEF.md`. Exit 1 if a packaged resource is missing
or the target cannot be written.

## AI agents and integrations (`kdx mcp`, `kdx webhooks`, `kdx agents`)

| Command | Effect |
| --- | --- |
| `kdx mcp serve [--role ROLE] [--in-process]` | speak MCP on stdin/stdout; delegates each call to a live daemon unless `--in-process` |
| `kdx mcp tools [--role ROLE] [--json]` | the tools an agent with that role would see |
| `kdx mcp config [--client claude\|cursor\|vscode\|windsurf\|n8n\|all] [--write]` | client configuration; `--write` merges `.mcp.json`, `.cursor/mcp.json`, `.vscode/mcp.json` |
| `kdx webhooks list [--json]` | targets with their URL masked; exit 3 while one is invalid |
| `kdx webhooks test [--event NAME] [--json]` | one signed test delivery to every target; exit 1 if one fails |
| `kdx metrics [--json] [--prometheus] [--filter TEXT]` | the measurements, from the running daemon when there is one |
| `kdx wiki init\|new\|ingest\|log\|list\|show\|search\|index\|check` | the project wiki in the LLM-wiki layout (`raw/`, `SCHEMA.md`, `index.md`, `log.md`, `[[wikilinks]]`): public `docs/wiki/`, internal `docs-dev/wiki/`, one file per language (`page.sk.md`) |
| `kdx wiki export DIR [--namespace N] [--prefix P] [--dry-run] [--internal]` | merge the wiki into an LLM-wiki, Obsidian vault or git wiki you run; `--format json` prints one bundle |
| `kdx proposal new\|list\|show\|export\|send` | core-change notes; `send` shows the text, lists similar issues, asks, and creates the issue with `gh` (`--confirm`, `--repo`, `--with-project`) |
| `kdx agents sync [--check] [--force] [--only a,b] [--json]` | CLAUDE.md, GEMINI.md, Cursor, Copilot, Windsurf, Cline rules from AGENTS.md; `--check` exits 1 when one is missing or stale |

Control-plane routes: `POST /api/v1/mcp` (MCP Streamable HTTP, viewer and up; tools follow the
role), `GET /api/v1/ws` (WebSocket: subscribe, rpc, publish), `POST
/api/v1/webhooks/inbound?event=NAME` (contributor; publishes `inbound.NAME`). Every route accepts
`Authorization: Bearer TOKEN` as well as `X-Kdx-Token`. Keys: `modules.mcp.http|role|timeout|tools_off`,
`modules.webhooks.targets|secret|timeout|retries|inbound`, `modules.realtime.publish`,
`modules.metrics.auth|snapshot_interval`, `modules.system_info.metrics`,
`modules.wiki.public_dir|internal_dir|languages|default_language`. `GET /metrics` serves the
Prometheus text format (`?format=json` for JSON). The walk
through with n8n, Zapier and the signature check is [INTEGRATIONS.md](INTEGRATIONS.md).

## Languages (`kdx locale`)

Help text and messages follow `core.locale` (`--locale sk`, `KDX_CORE__LOCALE`, `kdx.local.yml`,
`kdx.yml`; `auto` reads `LC_ALL`/`LANG`). Shipped: en, sk, cs, de, es, fr, pl. Command names, flags,
`--json`, logs and stderr stay English.

| Command | Effect |
| --- | --- |
| `kdx locale show` | active language and where it came from |
| `kdx locale list` | available languages per domain |
| `kdx locale set LOCALE` | write `core.locale` into `kdx.local.yml` |
| `kdx locale check [--language L]` | completeness of catalogues; exit 3 if incomplete |
| `kdx locale extract [--check]` | refresh the template from the source, in a project its own one (`src/<package>/locales/<package>.pot`); translations are kept (`msgmerge` semantics), strings that left the source become obsolete `#~` entries that `check` ignores and a returning string revives |
| `kdx locale tidy [--domain D]` | delete the obsolete entries of every language |
| `kdx locale add L` / `todo L [--json]` / `apply L FILE` | add a language, list what is missing, merge translations |

See [TRANSLATING.md](TRANSLATING.md).

## Exit codes

| Code | Meaning |
| --- | --- |
| `0` | success, or an operator-requested stop |
| `1` | handled failure (chassis or CLI error with a hint), and the verdict of a `--check` on the seeded documents: `kdx docs check`, `kdx conventions --check`, `kdx playbook --check`, `kdx agents sync --check` (a file differs or is missing) |
| `2` | usage error (argparse) |
| `3` | configuration error: an unloadable `kdx.yml`, an unknown key from `kdx config check`, a refused boot when `core.modules.strict_discovery` is on, a refused `kdx reload`, an invalid target in `kdx webhooks list`, a refused `kdx reset` plan; and the verdicts `kdx contracts check` (drifted or missing file), `kdx locale check` and `kdx locale extract --check` (incomplete or out of date) |
| `4`-`125` | a command handler's own verdict code, passed through unchanged |
| `141` | the reader of a pipe left (`kdx logs \| head`) |
| `130` | SIGINT, also Ctrl+C at a prompt; Windows `SIGBREAK` joins the same gate |
| `143` | SIGTERM |

## Scripting rules

- A `--log-json` line keeps the types the module passed: a count is a JSON number, a flag
  is a boolean, a nested mapping stays a mapping; only a `Path`, an exception, or another
  object arrives as shortened text.
- `var/chassis.ipc` is published by a rename from a sibling the process owns, never truncated
  in place: a script that polls the file during boot reads a complete announcement or the
  previous one, never a half-written payload it cannot decode.
- The control plane answers one request per connection: a client that offers HTTP/1.1
  keep-alive still gets one response and a closed socket, so a script never waits for a
  second answer on a socket the chassis will not reuse.
- Non-TTY runs never prompt; `--yes` also forces defaults in a TTY.
- `--json` is available on `doctor`, `status`, `modules list`, `modules show`,
  `modules create`, `config show|check|schema`, `reload`, `rpc`, `jobs`, `events`, `whoami`,
  `api schema`, `publish`, `daemon ...`, `locale`, `docs check`, `queue`, `users`, `audit`,
  `txn`, `db`, `container`, `ui ...`, `wiki`, `metrics`, `mcp tools` and the module status
  commands. stdout then holds one JSON document and nothing else, for a refusal too
  (`{"ok": false, "error": "..."}`); sentences for people go to stderr. Only `kdx events --json`
  prints one document per line.
- Options cannot be shortened: `--js` is not `--json`.
- `kdx reload` exits `0` even with no daemon running; `kdx rpc` and `kdx --remote` exit `1`
  when nothing answers, because the operator asked for work that did not happen.
- A module command's exit code is the integer its handler returned, verdict codes
  included, so `kdx` can gate a deployment on `kdx index check` exiting `4` and not only on `0`/`1`.
- Diagnostics go to stderr, UI output to stdout: redirect stderr away and stdout stays
  parseable.
- `--home PATH` makes any command runnable from anywhere; it beats `KDX_HOME`.

## Every command and its flags

The global options above work with each of them. `kdx COMMAND --help` explains every flag.

<!-- commands:begin -->
| Command | Its own arguments and flags |
| --- | --- |
| `kdx version` | - |
| `kdx doctor` | `--json` |
| `kdx logs` | `-n` / `--lines`, `-f` / `--follow`, `--clear`, `--rotate`, `--raw`, `--timeout` |
| `kdx init` | `NAME`, `--path`, `--author`, `--ecosystem`, `--ui`, `--container`, `--pm`, `--minimal`, `--force`, `--chassis-source`, `--admin`, `--password-stdin` |
| `kdx status` | `--json`, `--target`, `--host`, `--port`, `--token` |
| `kdx reload` | `--json`, `--target`, `--token` |
| `kdx rpc` | `COMMAND`, `--args`, `--json`, `--background`, `-f` / `--follow`, `--target`, `--token` |
| `kdx modules list` | `--json` |
| `kdx modules create` | `NAME`, `--path`, `--title`, `--force`, `--json` |
| `kdx modules show` | `NAME`, `--json` |
| `kdx module new` | `NAME`, `--description` / `--title`, `--path`, `--force`, `--json` |
| `kdx config show` | `--key`, `--json`, `--reveal` |
| `kdx config file` | - |
| `kdx config check` | `--json` |
| `kdx config set` | `KEY`, `VALUE`, `--stdin`, `--module`, `--json` |
| `kdx config unset` | `KEY`, `--module`, `--json` |
| `kdx config schema` | `--module`, `--group`, `--json` |
| `kdx run` | `--once`, `--duration`, `--host`, `--port` |
| `kdx contracts check` | `--json` |
| `kdx wizard` | - |
| `kdx tls init` | `--host`, `--force` |
| `kdx users list` | `--json` |
| `kdx users add` | `NAME`, `--role`, `--only`, `--password`, `--password-stdin`, `--json` |
| `kdx users passwd` | `NAME`, `--password-stdin` |
| `kdx users remove` | `NAME` |
| `kdx users rotate` | `NAME`, `--grace`, `--now`, `--json` |
| `kdx users enable` | `NAME` |
| `kdx users role` | `NAME`, `ROLE` |
| `kdx users grant` | `NAME`, `RIGHT` |
| `kdx users revoke` | `NAME`, `RIGHT` |
| `kdx users repair` | - |
| `kdx secrets list` | `--json` |
| `kdx secrets seal` | - |
| `kdx secrets unseal` | - |
| `kdx secrets move` | `OLD.KEY`, `NEW.KEY` |
| `kdx secrets rekey` | - |
| `kdx secrets reset` | `--confirm` |
| `kdx audit` | `-n` / `--lines`, `--user`, `--action`, `--json` |
| `kdx jobs list` | `--json`, `--target`, `--token` |
| `kdx jobs show` | `JOB`, `-f` / `--follow`, `--json`, `--target`, `--token` |
| `kdx jobs cancel` | `JOB`, `--json`, `--target`, `--token` |
| `kdx events` | `PATTERN`, `--all`, `-n` / `--count`, `--json`, `--target`, `--token` |
| `kdx stop` | `--target`, `--token` |
| `kdx whoami` | `--json`, `--target`, `--token` |
| `kdx api schema` | `--json`, `--target`, `--token` |
| `kdx publish` | `NAME`, `--payload`, `--json`, `--target`, `--token` |
| `kdx daemon logs` | `-n` / `--lines`, `--json`, `--target`, `--token` |
| `kdx daemon audit` | `-n` / `--lines`, `--json`, `--target`, `--token` |
| `kdx daemon config show` | `PREFIX`, `--json`, `--target`, `--token` |
| `kdx daemon config set` | `KEY`, `VALUE`, `--json`, `--target`, `--token` |
| `kdx daemon config unset` | `KEY`, `--json`, `--target`, `--token` |
| `kdx service install` | `--service`, `--print`, `--system`, `--after`, `--before`, `--wants`, `--timeout-stop`, `--kill-mode` |
| `kdx service uninstall` | `--service`, `--system` |
| `kdx service status` | `--service`, `--system` |
| `kdx locale show` | `--json` |
| `kdx locale list` | `--json` |
| `kdx locale set` | `LOCALE` |
| `kdx locale extract` | `--domain`, `--source`, `--check` |
| `kdx locale tidy` | `--domain` |
| `kdx locale add` | `LOCALE`, `--domain` |
| `kdx locale todo` | `LOCALE`, `--domain`, `--limit`, `--json` |
| `kdx locale apply` | `LOCALE`, `FILE`, `--domain`, `--dry-run` |
| `kdx locale check` | `--domain`, `--language`, `--json` |
| `kdx playbook` | `--write`, `--check` |
| `kdx guide` | `WHICH`, `--section`, `--search`, `--contents` |
| `kdx agents sync` | `--check`, `--force`, `--only`, `--json` |
| `kdx conventions` | `--write`, `--check` |
| `kdx docs check` | `--json` |
| `kdx docs update` | `--json` |
| `kdx brief` | `--check`, `--file`, `--json`, `--goal`, `--users`, `--features`, `--non-goals`, `--done`, `--constraints`, `--risks` |
| `kdx proposal new` | `TITLE`, `--json` |
| `kdx proposal list` | `--json` |
| `kdx proposal show` | `NNN`, `--json` |
| `kdx proposal export` | `NNN`, `--with-project`, `--output` |
| `kdx proposal send` | `NNN`, `--repo`, `--with-project`, `--open`, `--again`, `--confirm` |
| `kdx reset` | `--apply`, `--json` |
| `kdx txn list` | `--json` |
| `kdx txn show` | `ID`, `--json` |
| `kdx txn recover` | `--json` |
| `kdx txn undo` | `ID`, `--json` |
| `kdx limiter list` | `--json` |
| `kdx limiter cooldown` | `NAME`, `--hours`, `--minutes`, `--reason`, `--json` |
| `kdx limiter clear` | `NAME`, `--json` |
| `kdx db list` | `--json` |
| `kdx db show` | `NAME`, `--json` |
| `kdx db query` | `NAME`, `SQL`, `--limit`, `--json` |
| `kdx db backup` | `NAME`, `--to`, `--json` |
| `kdx container doctor` | `--json` |
| `kdx container fix` | - |
| `kdx container env` | `--write`, `--json` |
| `kdx system info` | `--json` |
| `kdx system diagnostics` | `--section` |
| `kdx system disk` | `PATH`, `--json` |
| `kdx queue list` | `--state`, `-n` / `--limit`, `--json` |
| `kdx queue show` | `ID`, `--json` |
| `kdx queue submit` | `KIND`, `--payload`, `--max-attempts`, `--delay`, `--json` |
| `kdx queue cancel` | `ID`, `--json` |
| `kdx queue retry` | `ID`, `--json` |
| `kdx queue purge` | `--days`, `--json` |
| `kdx heartbeat status` | `--json` |
| `kdx backup plan` | `--source`, `--dest`, `--include`, `--exclude`, `--max-size`, `--dry-run`, `--json` |
| `kdx backup run` | `--source`, `--dest`, `--include`, `--exclude`, `--max-size`, `--dry-run`, `--json`, `--force` |
| `kdx backup retention` | `--json` |
| `kdx backup configure` | - |
| `kdx backup key` | - |
| `kdx backup restore` | `COPY`, `TARGET`, `--key`, `--phrase` |
| `kdx ui manifest` | `--json` |
| `kdx ui doctor` | `--json` |
| `kdx ui test` | `--headed`, `--install`, `--pm`, `--path`, `--json` |
| `kdx ui guide` | `--json` |
| `kdx ui add` | `TIER`, `--pm`, `--dry-run`, `--path`, `--json` |
| `kdx ui types` | `--out`, `--check`, `--from`, `--target`, `--token` |
| `kdx ui link` | `--user`, `--host`, `--page` |
| `kdx ui pair` | `--user`, `--host` |
| `kdx ui domain` | `NAME`, `--proxy`, `--http`, `--json` |
| `kdx ui setup-code` | - |
| `kdx ui users add` | `NAME`, `--role` |
| `kdx ui users passwd` | `NAME` |
| `kdx ui users role` | `NAME`, `ROLE` |
| `kdx ui users remove` | `NAME` |
| `kdx ui prefs show` | `--json`, `--user` |
| `kdx ui prefs patch` | `JSON`, `--json`, `--user` |
| `kdx ui prefs reset` | `SECTION`, `--json`, `--user` |
| `kdx ui layout show` | `--json`, `--user` |
| `kdx ui layout set` | `--side-list`, `--panel`, `--highlight`, `--sort`, `--side`, `--bottom`, `--inspector`, `--hide`, `--show`, `--dock`, `--undock`, `--ribbon`, `--split`, `--tabs`, `--json`, `--user` |
| `kdx ui layout reset` | `--json`, `--user` |
| `kdx ui look` | `--accent`, `--density`, `--font-size`, `--start`, `--state-color`, `--bubbles`, `--bubble-style`, `--states-reset`, `--technical`, `--json`, `--user` |
| `kdx ui menu` | `--order`, `--hide`, `--show`, `--rename`, `--favorite`, `--unfavorite`, `--json`, `--user` |
| `kdx ui theme list` | `--json`, `--user` |
| `kdx ui theme show` | `NAME`, `--css`, `--json`, `--user` |
| `kdx ui theme set` | `NAME`, `--json`, `--user` |
| `kdx ui theme check` | `NAME_OR_FILE`, `--page`, `--level`, `--json` |
| `kdx metrics` | `--json`, `--prometheus`, `--filter` |
| `kdx mcp serve` | `--role`, `--in-process` |
| `kdx mcp tools` | `--role`, `--json` |
| `kdx mcp config` | `--client`, `--write` |
| `kdx webhooks list` | `--json` |
| `kdx webhooks test` | `--event`, `--json` |
| `kdx wiki init` | `--json` |
| `kdx wiki new` | `SLUG`, `--title`, `--type`, `--tags`, `--sources`, `--summary`, `--body`, `--internal`, `--lang`, `--json` |
| `kdx wiki ingest` | `FILE`, `--title`, `--slug`, `--tags`, `--internal`, `--json` |
| `kdx wiki log` | `OP`, `TEXT`, `-n` / `--lines`, `--internal`, `--json` |
| `kdx wiki list` | `--scope`, `--lang`, `--type`, `--json` |
| `kdx wiki show` | `SLUG`, `--scope`, `--lang`, `--json` |
| `kdx wiki search` | `WORD`, `--scope`, `--json` |
| `kdx wiki index` | `--json` |
| `kdx wiki check` | `--record`, `--json` |
| `kdx wiki export` | `DIR`, `--namespace`, `--prefix`, `--format`, `--dry-run`, `--internal`, `--json` |
| `kdx module-reload` | `NAME`, `--cascade`, `--json` |
| `kdx updates check` | `--json` |
| `kdx updates show` | `--json` |
| `kdx insights show` | `--json` |
| `kdx insights steps` | - |
| `kdx insights on` | `LEVEL` |
| `kdx insights share` | `WHAT`, `STATE` |
| `kdx insights log` | - |
| `kdx insights send` | `TEXT`, `--to`, `--problem`, `--technical`, `--send` |
| `kdx insights off` | - |
| `kdx received show` | - |
| `kdx received messages` | - |
| `kdx received delete` | `ID` |
<!-- commands:end -->

## Every core setting

A module's own settings are under `modules.<name>`; `kdx config schema` lists them. Set any of
these with `kdx config set KEY VALUE`, in `kdx.yml` or as `KDX_CORE__...`.

<!-- settings:begin -->
| Key | Default |
| --- | --- |
| `core.async.enabled` | `false` |
| `core.async.shutdown_timeout` | `2.0` |
| `core.cli.color` | `true` |
| `core.cli.confirmations` | `true` |
| `core.cli.interactive` | `true` |
| `core.cli.width` | `100` |
| `core.config.sentinels` | `[]` |
| `core.distribution` | `"kdx-core"` |
| `core.env.aliases` | `{}` |
| `core.env.prefix` | `"KDX"` |
| `core.home` | `null` |
| `core.instance.lock` | `true` |
| `core.ipc.allow_anonymous_shutdown` | `false` |
| `core.ipc.allowed_hosts` | `[]` |
| `core.ipc.auth` | `true` |
| `core.ipc.cors_origins` | `[]` |
| `core.ipc.enabled` | `true` |
| `core.ipc.host` | `"127.0.0.1"` |
| `core.ipc.port` | `18123` |
| `core.ipc.routes` | `true` |
| `core.ipc.rpc` | `true` |
| `core.ipc.static` | `true` |
| `core.ipc.timeout` | `2.0` |
| `core.ipc.tls` | `false` |
| `core.ipc.tls_ca` | `""` |
| `core.ipc.tls_cert` | `""` |
| `core.ipc.tls_key` | `""` |
| `core.ipc.token` | `""` |
| `core.ipc.trusted_proxies` | `[]` |
| `core.ipc.ui_token_cookie` | `true` |
| `core.ipc.ui_token_store` | `"always"` |
| `core.ipc.ui_token_ttl` | `""` |
| `core.lifecycle.stop_timeout` | `5.0` |
| `core.lifecycle.tick_interval` | `1.0` |
| `core.locale` | `"en"` |
| `core.log.backup_count` | `5` |
| `core.log.color` | `true` |
| `core.log.dir` | `"var/log"` |
| `core.log.file` | `"kdx.log"` |
| `core.log.file_enabled` | `true` |
| `core.log.json` | `false` |
| `core.log.level` | `"INFO"` |
| `core.log.max_bytes` | `1048576` |
| `core.log.utc` | `false` |
| `core.logs.poll_interval` | `0.5` |
| `core.modules.autodiscover` | `true` |
| `core.modules.disabled` | `[]` |
| `core.modules.enabled` | `[]` |
| `core.modules.extra_paths` | `[]` |
| `core.modules.foreign_roots` | `[]` |
| `core.modules.strict_discovery` | `false` |
| `core.name` | `"kdx"` |
| `core.paths.data_dir` | `"var/lib"` |
| `core.paths.durable_dir` | `"data"` |
| `core.paths.state_dir` | `"var"` |
| `core.project.contract_dir` | `"contracts"` |
| `core.project.name` | `null` |
| `core.project.version` | `null` |
| `core.proposals.dir` | `""` |
| `core.reload.sighup` | `true` |
| `core.reset.disposable` | `[]` |
| `core.reset.durable` | `[]` |
| `core.reset.keep` | `[".gitkeep"]` |
| `core.scheduler.enabled` | `true` |
| `core.scheduler.threaded` | `false` |
| `core.security.level` | `"standard"` |
| `core.supervision.enabled` | `true` |
| `core.ui.console` | `true` |
| `core.ui.console_home` | `""` |
| `core.ui.console_role` | `"viewer"` |
| `core.ui.frame` | `"two"` |
| `core.ui.home` | `""` |
| `core.ui.host` | `""` |
| `core.ui.port` | `0` |
| `core.ui.public_url` | `""` |
| `core.ui.setup_code` | `true` |
| `core.ui.show_fields` | `[]` |
| `core.ui.side_list` | `"auto"` |
| `core.ui.sign_in` | `["password", "link", "token"]` |
<!-- settings:end -->
