# Roadmap

The chassis ships in phases, each one ending with `make check` green and the docs
updated in the same commit. Phase numbers are historical: they record the order the
work landed in, not a promise about the future. This file is the phase history and
the short list of what ships next; the README keeps one sentence about it.

## Phases

| Phase | Scope | State |
| --- | --- | --- |
| 1 | Packaging, config hierarchy, logging, event bus, module contract, discovery, registry, signals, chassis, argparse CLI, `heartbeat` proof of concept, tests | **delivered** |
| 2 | `rich` UX layer: numbered-menu wizard over the registered commands, `[default]` prompts, `while True` validation loops, validators (port/IP/path/size/duration), `--yes` + non-TTY auto-detection | **delivered** |
| 3 | Built-in `system_info` (OS/CPU/RAM/disk diagnostics) and `backup_engine` (validated source to destination backups with dry runs), full test coverage, docs polish | **delivered** |
| 4 | Review hardening (event-bus recursion guard, slow-handler timing, plugin import isolation, backup destination and symlink guards, ASCII tag fallback), module dependency DAG (`depends_on`), `kdx modules create` scaffolding | **delivered** |
| 5 | Daemon IPC: loopback HTTP control plane (`/health`, `/api/v1/status`, `POST /api/v1/shutdown`), discovery file with a shared token, and the `kdx status` command | **delivered** |
| 6 | `kdx init <name>`: zero-stub project seed - pyproject, kdx.yml, Makefile, README, AGENTS.md, `.agents/skills/`, a first module, smoke tests, optional `web/` client; `--minimal`, `--force`, `--ecosystem` | **delivered** |
| 7 | Distribution readiness: dynamic version from `version.py`, audited wheel and sdist (`py.typed` + every module manifest), isolated `uv tool` / `pipx` install, the `kdx logs` operator helper, and a 3-OS x 3-Python CI matrix | **delivered** |
| 8 | `kdx` as the primary short alias (`korodexios` canonical), LAN-bindable control plane (`core.ipc.host`), optional auth (`core.ipc.auth`, `--no-auth`), static token (`core.ipc.token`), the anonymous-shutdown guard, and `kdx status --target` | **delivered** |
| 9 | Naming alignment: `kdx.yml` / `korodexios.yml` config candidates, a `kdx.local.yml` override layer, `KDX_` as the primary env prefix (`KORODEXIOS_` understood), and `kdx`-first docs | **delivered** |
| 10 | Production release: `v0.1.0` tagged with the version synchronized across `version.py`, docs, and artifacts | **delivered** |
| 11 | Release pipeline: a `v*` tag runs the full 3-OS x 3-Python matrix and the package audit, then publishes the audited wheel and sdist to a GitHub Release; a branch push runs a trimmed matrix for fast feedback | **delivered** |
| 12 | Operator ergonomics: `kdx logs --rotate` (archive the file, the running chassis reopens the path), `kdx doctor --json` for machines, and the i18n convention for seeded projects (stdlib gettext, source strings as the fallback) | **delivered** |
| 13 | Configuration honesty: unknown-key detection at boot, `kdx config check` as a CI gate, a versioned `doctor --json` payload (`schema: 1`), a seed that installs the chassis from the repository today (`--chassis-source`), a CI workflow contract test, and a coverage ratchet in `make check` | **delivered** |
| 14 | Naming purge: two console scripts (`kdx`, `korodexios`), `kdx_module.toml` manifests, `kdx.log`, `X-Kdx-Token`, `kdx.*` loggers, `KorodexiosError`/`KorodexiosLogger` (core API `v2`), the `GET /api/v1/schema` contract endpoint, global flags for every core setting, per-module READMEs, and `CHANGELOG.md` | **delivered** |
| 15 | Core API `v2` production hardening, additive throughout: single-instance lock (`var/chassis.lock`), SIGHUP and `POST /api/v1/reload` configuration reload without exit, `kdx rpc` and `kdx --remote` command delegation over `POST /api/v1/rpc`, declarative `IpcRoute` registration, declarative module configuration schemas gated by `kdx config check`, secret redaction in `kdx config show` (`--reveal`), environment aliasing with provenance, configurable `state_dir`/`data_dir` auto-prepared at create, an opt-in managed asyncio loop, worker supervision that marks a module `failed`, and module-contributed `kdx doctor` diagnostics | **delivered** |

| 16 | Core API `v2` primitives, additive throughout: arbitrary-depth `CliCommand` nesting with `CliArgument.required` and honest `default is not None` handling, custom control-plane content types (`IpcResponse`, `guess_content_type`) and `register_static_dir(route_prefix, directory_path)` static mounts with `ETag`, `HEAD`, and traversal guards, a named-lock registry (`Chassis.acquire_lock`, `context.paths.lock`, `NamedLockRegistry` in `var/locks/`) released as one unit at shutdown, `core.paths.durable_dir` as the project's durable storage role, and a periodic task scheduler (`context.schedule`, `TaskScheduler`) that runs on the chassis clock and stops inside `stop_timeout` | **delivered** |

| 17 | `v0.2.1` maintenance patch on the `v2` line: mapping-valued chassis defaults are read as namespaces (`core.env.aliases.NAME` passes `kdx config check`), unknown-key suggestions are scoped to the module the typo named, the declarative hooks are collected again once `init(context)` ran so `kdx doctor` and `kdx modules show` never query a module too early, and a command handler's verdict exit code is documented and tested as part of the CLI contract | **delivered** |

| 18 | `v0.2.2` hardening and dogfooding on the `v2` line: `NamedLockRegistry.hold()` inspects the
registry and reserves the name in one guarded step, so two threads claiming one name never both
pass a check and wait on a collision that is already decided; `IpcStaticMount` normalisation
is hardened for Windows (the subpath is unquoted before it is validated, `/` and `\` are
folded, drive letters, alternate data streams, and reserved device names are refused, and
containment is verified on the resolved path with a case-folded second look); the Linux
memory probe is cached at import instead of importing `platform` per reading; `TaskScheduler`
bookkeeping is bounded (a truncated `last_error`, a purged task table, an issued task number
that is not recycled) - and the three built-in proof modules adopt the hooks themselves,
declaring `config_schema()`, `diagnostics()`, and `ipc_routes()` and adding
`/api/v1/backup/plan` and `/api/v1/system/snapshot` to the control plane | **delivered** |

| 19 | `v0.2.3` dogfooding and edge cases on the `v2` line: `heartbeat` schedules its ticker
through `context.schedule()` so the built-in owns no thread and supervision has nothing to
join, `backup_engine` guards every run with the named lock the chassis hands out (a busy copy
is a polite `BackupError`, a `lock` row in `kdx doctor`, and exit `1` from `kdx backup run`), Windows
`SIGBREAK` shares the `SIGINT` gate so an interrupt still exits `130`, a relative `--config` or
`--env-file` is anchored to `--home` before it is read, JSON log fields keep their scalar and
container types, and a named lock that cannot write its payload withdraws the claim |
**delivered** |

| 20 | `v0.2.4` closes the supervision dogfood and hardens two edges: `system_info` samples the
load average on a real background thread it reports through `workers()` (`modules.system_info
.watch_load`, defaulted where the platform has a load average), so `WorkerSupervisor` and `kdx
doctor` point at shipped code and shutdown joins what it started; a scheduled task may
`unschedule()` itself or its neighbour mid-sweep because `run_due()` works from a guarded
snapshot and calls callbacks unlocked; the control plane sets `close_connection` next to its
`Connection: close` header so a keep-alive client never stalls; `backup_engine` and `system_info`
call the base `start()`/`stop()` so `kdx doctor` reports a running module as `running`; and the
coverage floor moves to `87` | **delivered** |

| 21 | `v0.2.5` pairs the chassis primitives in shipped code and hardens three edges of the
control plane: `backup_engine` runs an optional periodic `auto_sweep` task whose copy takes the
same named lock a manual run takes (`modules.backup_engine.schedule_interval`, `auto_prune_days`
with stamped copies aged out of the destination), the discovery file is published by rename
from a `0600` sibling so a polling reader never finds it empty, a socket that closes during
shutdown is answered quietly instead of raising in the handler, and a scan of the locks
directory ignores dot files, swap files, and names `lock_name()` refuses | **delivered** |

| 22 | `v0.2.6` closes four edges a running daemon and a second copy of the CLI could find:
  a same-second `backup_engine` run no longer plans the identical destination folder -
  `build_plan()` appends an incrementing suffix whenever `dest / <stamp>` already exists;
  a lock a killed process left behind is adopted instead of forcing a manual delete, with
  the payload atomically rewritten once the dead PID is confirmed; the control plane defines
  `MAX_IPC_PAYLOAD_BYTES` (10 MiB) and answers an oversized body with HTTP 413 without
  buffering it; and a permission-refusal test skips on Windows, where directories ignore
  POSIX mode bits | **delivered** |

| 23 | `v0.2.7` decouples one lifecycle and hardens three edges a threaded daemon and a
  packaging run could find: `backup_engine` retention becomes its own maintenance sweep -
  `modules.backup_engine.prune_interval` declares an `auto_prune` task that ages stamped copies
  out on the chassis clock under the same named lock a copy takes, and reports last run and
  reclaimed space to `health()`, `kdx status`, and a `retention` diagnostic row; a threaded
  scheduler stop that overruns `core.lifecycle.stop_timeout` names the stuck task and its
  running duration and stops launching callbacks once `stop()` is set, so queued work is
  skipped rather than started late; `IpcRoute` refuses a path carrying whitespace, a CR, an LF,
  NUL, or DEL and a method outside `GET`, `POST`, `PUT`, `DELETE`, `PATCH`, `HEAD`, `OPTIONS`;
  and the wheel and sdist exclusions are declared in `pyproject.toml` and audited by the suite,
  so `var/`, `*.log`, `*.tmp`, byte code, and dev caches can never ride into a publish | **delivered** |

| 24 | `v0.2.8` types the platform edges and lets one platform carry a release: the
  instance lock resolves `msvcrt.locking` on Windows and `fcntl.flock` on POSIX once at
  import, `ipc.process_memory()` reads `resource.getrusage` only where that module exists,
  and `mypy --strict --platform win32` is clean with no `type: ignore` left on a POSIX
  attribute; the lock drops the platform module reference it kept but never called; and the
  CI matrix marks a macOS or Windows failure `continue-on-error`, so a tag publishes its
  wheel and sdist on the Linux bar while the portability hosts keep reporting | **delivered** |

| 25 | `v0.2.9` takes the timing brittleness out of the two lock tests a loaded shared
  runner can lose: a same-name claim that must fail at once is bounded at 500 ms rather
  than 50 ms, and a 200 ms named-lock timeout is bounded at a 120 ms floor and a 1.2 s
  ceiling rather than 150 ms and 1.0 s, with each bound naming the semantic it protects - so
  `make check` stops measuring how busy the runner is and keeps measuring the chassis
  | **delivered** |

| 26 | `v0.2.10` consumer honesty on the `v2` line: both `core.env.aliases` shapes are read
  at load - the mapping a project writes in `kdx.yml` (which the loader flattens to
  `core.env.aliases.NAME` leaves) and the `NAME=key` list an operator exports as
  `<PREFIX>_CORE__ENV__ALIASES` - and `kdx doctor` prints the effective map instead of raising
  on the list shape; `core.modules.strict_discovery` (default `false`) turns any discovery
  failure into a boot refusal at exit `3` naming the module and the spec it required and into
  an `error` diagnostic, while `kdx doctor` and `kdx status` keep answering; a module the
  chassis did not load is announced at boot with the reason that decided it and repeats in
  `kdx modules list`, whose `--json` gained `skipped`, `optional` and `failures`; a module that
  declares the chassis-owned `enabled` or `priority` in its own schema is warned about and
  reported instead of vanishing; `core.modules.foreign_roots` lets a project ship plugins as an
  installed distribution and keep the optional-dependency hint; and the bootstrap docs, the
  agent guide's verification loop and `kdx init`'s next step lead with uv (Astral), the tool
  that owns the virtualenv | **delivered** |

| 27 | `v0.3.0` a project names itself and guards its files on the `v2` line:
  `core.project.name`/`.version`/`.contract_dir` derive one identity triple from keys the
  chassis already reads, reported identically by `kdx doctor`, `kdx status --json`, and
  `kdx contracts check`; `core.config.sentinels` and a module's `ConfigField(sentinel=...)` let
  a layer that says *no opinion* fall through to the layer below, with provenance reading
  `inherit sentinel` and `kdx config show` printing `(unset)`; and the optional `contracts()`
  hook plus `ChassisOptions.project_contracts` give the project a verified file set that
  `kdx contracts check` hashes and reports at exit `3` on drift, the chassis verifying and
  never rewriting a declared file | **delivered** |

| 28 | `v0.3.1` the Windows and macOS CI legs come back green on the `v2` line: `pid_alive`
  answers from `OpenProcess` on `win32` (a dead PID is dead, so a stale instance lock is
  detected and a stale discovery file stops hanging `kdx status`); the control-plane shutdown
  is requested before it is promised, so `accepted: true` holds on a slow runner; the backup
  engine and its tests stop assuming the host path separator or CRLF translation; and the IPC
  tests accept the platform answers they run on | **delivered** |

| 29 | `v0.3.2` the defect a real Windows host found, and the harness that found it: Windows'
  `mimetypes` answers `application/vnd.ms-excel` for `.csv` from the OS registry, so the
  chassis' own table now pins `.csv` to `text/csv` on every platform; `windows-check.ps1` is
  a PowerShell 5.1 manual validation harness (static bar plus daemon boot, win32 `pid_alive`,
  the msvcrt single-instance lock at exit `1`, and a clean shutdown at exit `0` verified via
  the chassis' own stop line) that writes `var/windows-report.md` with verdicts and a JSON
  summary; CI also audits the locked runtime dependency tree with `pip-audit` before any
  release | **delivered** |

| 30 | retention an operator can read: `kdx backup retention` (with `--json`) answers the
  window and sweep beat from the configuration, the stamped copies standing in the
  destination (count, bytes, oldest, newest, how many past the window - the same stamp-name
  rule a sweep deletes by, and the report removes nothing), and the sweep record (runs,
  last sweep, removed, reclaimed); the counters name the answering process, and a running
  daemon's live record answers through `kdx --remote backup retention` or the new read-only
  `GET /api/v1/backup/retention` | **delivered** |
| 31 | review and the browser console: `core.ipc.auth: false` opens reads only (RPC and reload
  keep their token), an empty token matches nothing, a foreign `Origin` or a DNS-rebinding
  `Host` is refused, stalled sockets time out; RPC replies carry the command's stdout and a
  delegated command never prompts; and the built-in `web_console` module with `kdx ui` - a
  browser GUI generated from the declarative CLI contract | **delivered** |
| 32 | security with less friction: command permissions (`CliCommand.remote`, `danger`),
  background jobs (`"background": true`, `GET /api/v1/jobs`, `core.job.*` events), streamed
  responses (`IpcStream`) and a live event feed in the console, an https control plane
  (`core.ipc.tls`, `kdx tls init`, `--tls-ca`), and owner-only secrets on Windows | **delivered** |
| 33 | a team on one chassis: personal tokens with roles (`kdx users add/list/role/rotate/remove`,
  `viewer` < `operator` < `admin`, `CliCommand.role`), `GET /api/v1/whoami`, and an audit log
  of every action and refusal (`data/audit.jsonl`, `kdx audit`, an admin-only GUI tab) | **delivered** |
| 34 | terminal first, completed: `kdx rpc --background|--follow`, `kdx jobs list|show|cancel`,
  `kdx events`, `kdx stop`; cooperative cancel (`request.cancelled()`, `backup run` stops
  between files and reports progress), and RPC arguments that reach the handler verbatim | **delivered** |
| 35 | the daemon starts itself: `kdx service install|status|uninstall` through each host's own
  manager (Task Scheduler XML via pythonw, systemd user unit, launchd agent), `--print` to
  preview, `python -m korodexios_core`, and console-less processes kept alive | **delivered** |
| 36 | a language service: `kernel/i18n.py` reads `.po` files directly (no compile step), `core.locale` (`--locale`, `KDX_LOCALE`), catalogues for sk, cs, de, es, fr, pl (machine translations nobody native reviewed), `kdx locale show|list|set|check|extract|todo|apply|add|tidy`, a `korodexios-web` domain for the web console, `context.i18n.register` for modules and projects | **delivered** |
| 37 | outbound discipline and long work: scheduler `jitter`, `window`, `days` and `schedule_at`; `context.limiter` (gap, daily budget, cooldown) with `kdx limiter`; `context.run_process` (timeout, logged output, group kill); the durable `job_queue` (`kdx queue`, `/api/v1/queue`); `kdx init` pyproject builds with a direct reference | **delivered** |
| 38 | `v0.6.0`/`v0.6.1` agentic and automation surface: an MCP server built from the CLI contract (`kdx mcp serve`, `POST /api/v1/mcp`), signed outbound webhooks and an inbound endpoint (`webhooks`), a stdlib WebSocket channel (`realtime`, `/api/v1/ws`), Bearer tokens, `kdx agents sync` for every coding agent's rule file, a metrics registry with Prometheus `/metrics` and host metrics, a per-language project wiki, core proposals that the owner sends as issues (`kdx proposal send`), and the fixes of the November audit (stdin timeout, TOML escaping, schema secrets, rebinding on LAN binds, local token on remote targets, queue ownership, atomic backup folders) | **delivered** |
| 39 | `v0.6.2`-`v0.6.9`: the GUI and the terminal grow together. `0.6.2` GUI manifest (`[ui]` in `kdx_module.toml`), per-user remembered choices, GUI tiers, the opt-in `context.db` with `kdx db`, containers (`kdx container`); `0.6.3` the settings editor (`kdx config set|unset|schema`); `0.6.4`-`0.6.6` the one-window shell (themes, layout, sections, palette, split panes, phone layout); `0.6.7` the review of 2026-11-08 (path-confined `wiki ingest`, thread-safe named locks, reload that survives a typo, shutdown budget, calendar slots once a day, RPC exit codes, pass-through output, core event feed), terminal clients (`kdx whoami|api schema|publish|daemon`), snapshot tests, and the seeded quality gates; `0.6.8` the rest of that review (`docs check` exits 1, the one-byte Windows lock, a wait for requests on stop, a second signal that forces the exit, secrets private before they are written, the global help and the interactive layer translated) | **delivered** |
| 40 | `v0.7.0`: one front end. `/ui/` serves the one-window shell (the classic console is `/ui/console.html`, `modules.web_console.frontend`), `/ui` redirects to `/ui/`, `Range` on static mounts and `IpcResponse.file`, the `embed` panel with `embeddable` mounts, the shell follows the system theme | **delivered** |
| 41 | app GUIs on one client: the `vue` tier beside `react`, the framework-neutral `web/src/kdx/` both share (auth rules, embed protocol v1 with `cookie`, live events, media), `kdx ui add <tier>` for existing projects, `kdx ui types` from `/api/v1/schema`, manifest `refresh_on` and the `media` cell (from downstream proposal 006); `v0.7.3` | **delivered** |
| 42 | `v0.7.4`: the rest of the review of 2026-11-08 (typed `config show --json`, Windows console close/logoff/shutdown, bounded process end, atomic queue `fail()`, no double task run, Windows blocking lock, dynamic imports in the rules test, coverage floor 90) and `kdx ui guide`/`kdx doctor` translated | **delivered** |
| 43 | `v0.8.0`: module scopes (`context.scope()`, registrations end with the module) and `kdx module-reload` (reload one module of a running daemon: prepare first, swap second, roll back on failure) | **delivered** |
| 44 | `v0.8.1`: MCP tools need the same role as the command on rpc (`CliCommand.role` can lower a tool below operator, a group sets a floor); downstream proposal 17 | **delivered** |
| 45 | `v0.8.2`: `get_mapping` and `ConfigKind.MAPPING`, clean `--remote --json`, format-clean seeds, `log_level` for child processes, project modules imported by their real name; downstream proposals 001-005 | **delivered** |
| 46 | `v0.8.3`: README pictures; a release waits for Linux and the package audit only, macOS and Windows report in their own job | **delivered** |
| 47 | `v0.9.0`: the GUI overhaul - one shell for everyone (Home first, help, tour, personal look and menu with `kdx ui look|menu`, View menu, phone and keyboard use), the same frame in the vue and react app tiers, module Home cards, icons, help, headings and terminal lines in `[ui]`, every GUI text translated | **delivered** |
| 48 | `v0.9.1`: the page speaks the browser's language when nobody chose one, a translated sign-in page, translated state words | **delivered** |
| 49 | `v0.9.2`: tabs off by default (`layout.tabs`, `kdx ui layout set --tabs`), a tab menu to close several at once, a tab row without arrows or scrollbar | **delivered** |
| 50 | `v0.9.3`: the AI agents area (`/api/v1/mcp/agents`): how to connect, tools by role, configuration to paste; multi-line `code` cells | **delivered** |
| 51 | `v0.9.4`: bottom panel and inspector stay when turned on (`layout.shown`), any screen pinned to the bottom panel (`layout.docked`, `--dock`) | **delivered** |
| 52 | `v0.9.5`: hardening phase 1 - `kdx ui` no longer reachable over rpc (it printed the admin token), `--user` of the GUI preference commands limited to the caller unless admin | **delivered** |
| 53 | `v0.9.6`: hardening phase 2 - static files and the new `IpcFile` answer are sent in chunks, never read whole into memory | **delivered** |
| 54 | `v0.9.7`: hardening phase 3 - a 10 s deadline for request headers and a cap of 256 connections (`kernel/http_guard.py`) | **delivered** |
| 55 | `v0.9.8`: hardening phase 4 - the session cookie holds a signed, expiring session instead of the token, is named per port and `Secure` over TLS (`kernel/ui_session.py`) | **delivered** |
| 56 | `v0.9.9`: hardening phase 5 - `backup plan|run --source/--dest` over the control plane stay inside the project unless admin (S6) | **delivered** |
| 57 | `v0.9.10`: hardening phase 6 - a command run inside an anonymous control-plane request (an `auth=False` module route) is refused | **delivered** |
| 58 | `v0.9.11`: hardening phase 7 - an open WebSocket re-reads its caller for every message and event; a removed user or rotated token closes it | **delivered** |
| 59 | `v0.9.12`: hardening phase 8 - the audit log masks secrets typed inline into the command string | **delivered** |
| 60 | `v0.9.13`: hardening phase 9 - seeded web tiers install frozen to their lockfile and audit npm packages in CI | **delivered** |
| 61 | `v0.9.14`: hardening phase 13 - opt-in `untrusted=True` static mounts: sandboxed, active types downloaded | **delivered** |
| 62 | `v0.9.15`: hardening phase 14 - child output lines are read and logged at most 64 KiB at a time | **delivered** |
| 63 | `v0.9.16`: hardening phase 15 - `ReplayGuard` for webhook receivers | **delivered** |
| 64 | `v0.9.17`: hardening phase 10 (owner said yes) - MCP over HTTP capped at `modules.mcp.role` | **delivered** |
| 65 | `v0.9.18`: hardening phase 11 (owner said yes) - children do not inherit the daemon's secret variables | **delivered** |
| 66 | hardening phase 12 (owner: keep `always`) - the token memory trade-off documented, no code change | **delivered** |
| 67 | `v0.9.19`: review fixes - a refused reload keeps the old config, backup refuses destination = source, numeric secrets are masked, the scheduler survives BaseException, smaller fixes | **delivered** |
| 68 | `v0.9.20`: the scheduler thread survives a task's KeyboardInterrupt, the job queue counter is guarded, MCP stdio through a daemon is audited as `mcp-agent` | done |
| 69 | `v0.9.21`: `kernel/ipc.py` split by job; `run_forever(duration=0)` ends at once | done |
| 70 | `v0.9.22`: faster start - lazy `asyncio` and `rich`, argparse headings translated once | done |
| 71 | `v0.9.23`: security level, encryption at rest (vault, sealed queue, age backups), browser safety headers, device permissions for modules | done |
| 72 | `v0.9.24`: no response header may hold a line break (CodeQL finding) | done |
| 73 | `v0.9.25`: versioning rule (real MAJOR.MINOR.PATCH, one release per request), ruff format guarded by `make check` | done |
| 74 | `v0.10.0`: core proposals #3-#5 - diagnostics run when read, MCP outcome codes, a short `kdx_health` | done |
| 75 | `v0.10.1`: review fixes - outcome codes from the served command, diagnostics that cannot break a status read or deadlock | done |
| 76 | `v0.10.2`: diagnostics stay current in a running daemon (30 s age, new state, config reload) | done |
| 77 | `v0.11.0`: password sign-in, the first account in the browser, one status vocabulary with bubbles, rows by state on request, technical fields folded | done |
| 78 | `v0.11.1`: the daemon binds to `0.0.0.0` without a reverse name lookup (slow on macOS); macOS CI gives the attack tests their loopback aliases | done |
| 79 | `v0.12.0`: the console for people - counts and inspector follow an action, row actions by `when`, hidden and labelled form fields, card colour by range and a Problems tile that says where, prose and open cells, module words in the page language; core proposals outside the project (`core.proposals.dir`) | done |
| 80 | `v0.13.0`: the console finished for people - tables as cards on phone and tablet, inspector and Details in the column's kind, form fields in words and in the person's language (the person's language beats `core.locale`), a quiet terminal and `kdx status` without `--token` locally; `kdx users repair` and the sign-in loose ends of 0.11.0 | done |
| 81 | `v0.13.1`: fixes from the 0.13.0 final review - no typed secret in an answer or the audit over rpc, `--remote`, WebSocket or MCP (only a known success keeps values), times in the person's language, the 1440 px wrap; Slovak says "admin" | done |
| 82 | `v0.14.0`: `kdx service install --system` - a systemd system unit that starts at boot, ordered with `--after`/`--before`/`--wants`, with `--timeout-stop`; Czech says "admin" | done |
| 83 | `v0.15.0`: `kdx service install --kill-mode` writes `KillMode=` (a child in flight finishes with `process`); each unit listed once in `After=`/`Wants=`/`Before=` | done |
| 84 | `v0.16.0`: the console for admins and the application for people (`core.ui.console_role`, `core.ui.port`, `core.ui.home`), tokens for one path (`--only`), amber themes, a project's default theme and `/api/v1/ui/theme.css`, embedded pages that fill the screen | done |
| 85 | `v0.17.0`: the core is called `kdx-core` everywhere (package, import, command, files, environment, services), and CI can publish to PyPI once the owner turns it on | done |
| 86 | `v0.18.0`: the whole core reviewed: sign-ins and secrets end when they should, backups of live databases are whole, `--json` and exit codes tell the truth, the console and the project pages work on a phone and by keyboard | **delivered** |
| 87 | `v0.19.0`: a switch for single MCP tools (`modules.mcp.tools_off`), and `kdx service` with a wrong name changes nothing and names the right one | **delivered** |
| 88 | `v0.20.0`: `kdx-core` is on PyPI: install commands, the installers and `kdx init` take it from there; the publishing step is pinned to a commit and the package is checked and installed before a release | **delivered** |
| 89 | `v0.20.1`: `kdx service` leaves the service of another project alone, the console and `kdx locale` know the project's own message domain, the MCP address follows TLS and the bound host, `kdx docs` covers the agent guide, sign-in hints lead to the right folder | **delivered** |
| 90 | `v0.21.0`: the data, the look and the console can each be used alone (`core.ui.console`, `ui.css`, theme tokens for the font, corners, buttons and shadow); a project picks how many menus its pages have (`core.ui.frame`), and the second one hides while it would hold one item | **delivered** |
| 91 | `v0.21.1`: a changed setting keeps the comments of `kdx.local.yml`; the control plane comes back after a full disk; a deadline for request bodies; `kdx service uninstall` of nothing changes nothing | **delivered** |
| 92 | `v0.22.0`: Home says first what needs a person; the `overview` screen; a project puts a screen of its own first on Home (`core.ui.console_home`); `kdx guide` prints the core's contract and command reference from the installed package; the `reader`, `pages`, `search` and `run` screens, tables that sort and draw small charts, settings that list what changed; the templates draw what the console draws; `kdx ui pair`, the `updates` module, one right to read (`kdx users grant`), sealed secrets that move; counted sentences in every language | **delivered** |
| 93 | `v0.23.0`: words for each result of an action, links between items of a reader, a running queue task that stops when asked, `kdx ui domain` and a page for a refused name, settings with names in the reader's language and from stored rows, `file()` in `client.js`, the words of the modules in the templates, backup folders read against the project | **delivered** |
| 94 | `v0.23.1`: a long address no longer keeps the daemon busy, line breaks in header values are removed | **delivered** |
| 95 | `v0.24.0`: statistics of use that a person turns on, sees and may share, messages to the authors, a receiver for the author of an application, `[events.NAME]`, `scope.count`, `count()` and `timed()` for pages | **delivered** |

## Next

Nothing is scheduled; macOS as a release bar is open (below).

Closed in `v0.20.0`: **Publish to an index.** The job `pypi` in `.github/workflows/ci.yml` uploads
the wheel and sdist of a `v*` tag to PyPI after the GitHub release, as a trusted publisher (no stored
token), in the environment `pypi`, when the repository variable `PUBLISH_TO_PYPI` is `true`. `kdx init`
takes the chassis from PyPI; `--chassis-source git` stays for a pin to the release tag.

Closed since `v0.3.1`: **Windows, in CI and on real hardware.** The CI legs are green
(`mypy --platform win32` clean, the Windows job passes `make check`), and the manual
harness `windows-check.ps1` validated the runtime path on a real Windows 11 host: daemon
boot, `kdx status` over the win32 `pid_alive` path, the msvcrt single-instance lock
refusing a second daemon at exit `1`, and a clean operator shutdown at exit `0`. The
harness also caught a real cross-platform defect - Windows' `mimetypes` answering
`application/vnd.ms-excel` for `.csv` - now pinned to `text/csv` on every platform.

## Release cadence

**Open: macOS as a release bar.** Since 2026-11-30 a release waits for Linux and the package audit
only, because GitHub repeatedly had no macOS machine and the packages were held back. macOS
runs on every push to main and every pull request in a run of its own (`.github/workflows/macos.yml`),
so a missing machine does not paint the CI red; it does not run on a tag. It is to come back as a release bar once a machine
is reliably available (GitHub capacity, or a Mac of our own): add it to `release.needs`
in `.github/workflows/ci.yml` and update `tests/test_ci_workflow.py`.

A `v*` tag is the release trigger: the tag runs Linux, Windows, the package audit, and
then the `release` job, which builds `uv build` artifacts and attaches the wheel and
sdist to a GitHub Release. PyPI never takes the same version twice, so a published
tag is never moved: a mistake is fixed by the next version (and the broken one is yanked on PyPI). A patch on the `0.2` line ships under the
same frozen `v2` surface: fixes and documented invariants, no new export, no changed
signature, no renamed configuration key.

