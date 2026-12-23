# Architecture

How kdx-core is put together: a microkernel chassis that owns process
lifecycle, and a discovery-driven module system that owns everything else.

## 1. The idea

The chassis is a foundation, not an application. It answers three questions for every
project built on it:

1. **How does my process start, keep running, and stop cleanly?** - the kernel.
2. **Where does my code plug in?** - module discovery under a pure discovery root.
3. **Where does my configuration come from?** - a layered config with per-key
   provenance.

Everything else is a module. The kernel never learns a product name: it validates a
contract, orders startup, and cleans up.

```text
                 +----------------------------- kernel -----------------------------+
                 |  paths      config      logging      events      registry        |
                 |  chassis    signals     ipc          cli_contract                |
                 +-----------------------------------------------------------------+
                        ^                              ^
                        | contract                     | publish / subscribe
                 +------+--------- modules ------------+---------------------------+
                 |  system_info   heartbeat   backup_engine   <your modules>       |
                 +-----------------------------------------------------------------+
                 |  cli (thin client: argparse surface, wizard, commands, seeds)    |
                 +-----------------------------------------------------------------+
```

## 2. Boot sequence

`Chassis.create()` performs, in order:

1. **Discover paths** - `AppPaths.discover()` walks up to a root marker, then resolves
   `var/` (logs under `var/log`), `data/`, and the config candidates.
2. **Load configuration** - `LayeredConfig.load()` merges defaults, config file, local
   override, `.env`, process environment, and CLI overrides.
3. **Build logging** - console handler on stderr plus an optional rotating file, levels
   resolved from config.
4. **Create the event bus** - one bus per chassis, shared by every module.
5. **Discover modules** - scan the builtin root, configured `extra_paths`, and any
   `--modules-dir`; read manifests; import packages; resolve `entrypoint`; validate the
   contract; gate on `requires_core` and `enabled`.
6. **Register** - sort by dependency topology with `priority` as tie-breaker.
7. **`init(context)`** - every module receives the `CoreContext`.
8. **`register_cli(surface)`** - modules contribute their declarative command tree. The
   chassis collects it into a headless surface at `initialize()`, so `registry.commands()`
   is populated for a daemon that never touches the CLI; a later `collect_cli(argparse)`
   replays the same objects instead of asking the module twice.
9. **`start()`** - in order; a failure marks that module `failed` and the boot continues.
10. **Lifecycle loop** - ticks every `core.lifecycle.tick_interval` until stopped.

Two things happen around that sequence in Core API v2:

- **Collect the optional hooks** - at step 6 the registry reads `config_schema()`,
  `ipc_routes()`, `diagnostics()`, and `workers()` from every module that declares them.
  Each is duck-typed: a hook that raises is logged and skipped, never a failed boot.
- **Claim the instance lock** - `start()` claims `var/chassis.lock` in the state directory
  before any module starts. A second daemon on the same root raises `InstanceLockError`
  naming the live holder rather than binding a fallback port nobody asked for;
  `core.instance.lock` (CLI `--no-instance-lock`) turns the claim off for one-shot work.

Shutdown reverses step 9, then closes logging. `stop()` runs even after a failed
`start()`, and releases the lock last so a restarting daemon can claim it again.
`core.lifecycle.stop_timeout` is the budget of the whole shutdown, not of each step: the control
plane, jobs, children, the scheduler and every module share one deadline (`kernel/shutdown.py`),
each step getting what is left, at least 0.1 s; the control plane takes at most half, and waits
only for requests in progress, never for an idle connection. A stop requested while modules start halts the
start-up: modules not yet started are left alone.

## 3. Layered configuration flow

```text
  defaults            CORE_DEFAULTS, flat dotted keys
      v
  config file         kdx.yml | kdx.yaml | kdx.json (first candidate wins)
      v
  local override      kdx.local.yml                            (gitignored, machine-local)
      v
  environment         .env, then process env  (KDX_)
      v
  CLI overrides       --log-level, --ipc-host, --ipc-port, --auth ...
      v
  LayeredConfig       get / get_int / get_bool / get_list / source_of / origin_of
```

Each key remembers where its winning value came from, so `kdx config show` can print
provenance and `kdx doctor` can explain a surprise. `ScopedConfig` gives a module the
`modules.<name>` subtree with automatic fallback to global keys, so module config keys
never repeat the module name. An explicit project file is anchored before it is read:
`AppPaths` resolves a relative `--config` or `--env-file` against the root, so a chassis started
from another directory reads the file it was pointed at, and a missing one is named under
the root (`v0.2.3`).

- **A mapping default is a namespace, not a leaf.** `core.env.aliases` carries the
  project-declared subkeys (`core.env.aliases.LEGACY_RUN_MODE: core.log.level`), and the key
  validator reads the defaults table for mapping-valued chassis keys instead of
  hard-coding one prefix, so those subkeys are valid chassis paths.
- **A suggestion is scoped to the namespace the typo named.** Unknown-key hints compare
  against the module's own keys when the key is module-scoped, and only against near
  namespaces of the module it named when that module is not loaded. Naming an unrelated
  loaded module is treated as noise, not as a hint.

## 4. Event bus

One in-process bus per chassis, thread-safe, with dot-segmented patterns:

- `*` matches exactly one segment, `**` matches any number of segments.
- `publish(name, payload, source=)` returns the number of handlers that ran.
- Handlers run outside the lock, so they may subscribe, unsubscribe, or publish again;
  recursion is bounded by `max_depth` (16 by default).
- Every handler is timed. A handler slower than the slow-handler budget is recorded in
  `stats()`, which is how a blocking subscriber becomes visible.
- A bounded ring buffer backs `history(limit)`; `wait_for(name, timeout)` lets a test or
  a module synchronise on an event without sleeping.
- `once=True` subscriptions self-remove; `Subscription.unsubscribe(bus)` is the manual
  cancel handle.

Events are the only sanctioned channel between modules. Nothing imports nothing: a
module that reaches for another module's object has created a coupling the chassis
cannot order.

## 5. IPC control plane

`IpcServer` runs a stdlib HTTP server alongside the lifecycle loop:

| Route | Purpose |
| --- | --- |
| `GET /health` | liveness; never needs a token |
| `GET /api/v1/schema` | machine-readable contract: routes, auth flags, response fields |
| `GET /api/v1/status` | full chassis report: state, uptime, ticks, modules, health |
| `POST /api/v1/shutdown` | operator stop; the process exits 0 |
| `POST /api/v1/reload` | re-read configuration; the daemon keeps running |
| `POST /api/v1/rpc` | run one registered module command inside the daemon |
| `GET /metrics` | Prometheus text format (`?format=json` for JSON) - module `metrics` |
| `POST /api/v1/mcp` | Model Context Protocol (Streamable HTTP) for AI agents - module `mcp` |
| `GET /api/v1/ws` | WebSocket: subscribe to events, run commands, publish - module `realtime` |
| `GET /api/v1/updates` | the installed and the newest version of the application - module `updates` |
| `POST /api/v1/webhooks/inbound` | an automation publishes `inbound.<event>` - module `webhooks` |
| `GET/POST /api/v1/<module>` | whatever the modules declare through `ipc_routes()` |
| `GET/HEAD /<prefix>/<file>` | static files a module mounts with `static_dirs()` |

- **Bind** - `core.ipc.host` defaults to `127.0.0.1`; `0.0.0.0` (or `::`) makes the
  daemon reachable from the LAN. A wildcard bind is announced as `127.0.0.1` in the
  discovery file so local clients keep working unchanged. With `core.ui.port` a second listener
  serves the console (`kernel/ipc_doors.py`): same routes, threads and TLS pair, another door.
- **Tokens** - a request presents `X-Kdx-Token` or `Authorization: Bearer`; a browser
  WebSocket may offer `kdx.token.<token>` as a subprotocol. Long-lived streams (SSE,
  WebSocket) are bounded by `MAX_STREAMS`; a WebSocket route returns `IpcWebSocket` and the
  chassis performs the upgrade after the usual Host, Origin, token and role checks.
- **Discovery** - `var/chassis.ipc` (mode `0600`) records `pid`, `host`, `port`,
  `token`, `started_at`. Clients read it, then talk HTTP.
- **Auth** - `core.ipc.auth` (default `true`) requires the shared token on
  `/api/v1/status`; `/api/v1/reload` and `/api/v1/rpc` need it always, because they act
  rather than read (an RPC runs module commands with caller-chosen arguments). `/health`
  and `/api/v1/schema` stay open (liveness and static metadata). The compare is
  `hmac.compare_digest`, so a timing side channel is not part of the contract, and an
  empty token matches nothing.
- **Two audiences** - `kernel/console_access.py` answers one question, *may this request see the
  console?*: the port must serve it (`core.ui.port`) and the person's role reach
  `core.ui.console_role`. Routes ask it before their own role check (`kernel/request_gate.py`),
  and so do rpc commands, the MCP tools and each event of an open feed (`kernel/event_access.py`).
  Routes of chassis modules belong to the console unless `APPLICATION_ROUTES` names them, so a
  new one starts closed. A user limited to paths (`kernel/token_paths.py`) is stopped first of all.
  An MCP resource names a role of its own (`McpResource.role`, default `viewer`): a caller below
  it is neither offered the document nor given it.
- **Browser guard** - a request whose `Origin` header is not the daemon's own origin is
  refused with `403`, and on a loopback bind so is a `Host` that is not a loopback name.
  The first stops a foreign web page POSTing a CORS "simple" request at `127.0.0.1`; the
  second stops DNS rebinding. Command-line clients send neither header. `kernel/foreign_page.py`
  adds what these two cannot tell: an `http` page of the same name while people reach the daemon
  over `https`, and a write that the browser itself marks as sent by another site.
- **Slow clients** - every connection's socket reads and writes time out after
  `REQUEST_TIMEOUT_SECONDS` (30 s), and the request line and headers (the TLS handshake
  included) must arrive within `HEADER_DEADLINE_SECONDS` (10 s) in total, so a client that
  dribbles one byte at a time cannot pin a server thread (`kernel/http_guard.py`). At most
  `MAX_CONNECTIONS` (256, streams included) are served at once; one more is answered `503`
  and closed before a thread is started.
- **TLS** - `core.ipc.tls: true` wraps the listening socket with a TLS 1.2+ server context.
  The handshake runs on the connection's own handler thread (on its first read), so a slow
  or plain-http client never blocks the accept loop and a failed handshake is a debug line,
  not a traceback. The stdlib cannot mint certificates, so `kdx tls init` drives the
  `openssl` binary (Git for Windows ships one) to write a P-256 self-signed pair covering
  `localhost`, `127.0.0.1`, `::1`, the host name, and any `--host`.
- **Owner-only secrets** - the discovery file (it holds the token) and the TLS key are
  restricted before they reach their final path: mode `0600` on POSIX, and on Windows the
  inherited ACL entries are removed and the current account alone gets access (`icacls`).
- **Command permissions** - `CliCommand.remote=False` keeps a command off the control plane
  (`403`); `danger=True` makes a GUI confirm first. A group's flag covers its children.
- **Users and roles** - each request is identified once (`IpcServer.identify`): the shared
  token is the admin `owner`, a personal token from `data/users.json` (SHA-256 hashes,
  compared in constant time, re-read when the file changes) is that user's role. The caller
  travels in a context variable (`acting_as` / `current_caller`), so `Chassis.prepare_rpc`
  checks a command's role (`role`, or admin for `danger`, else operator) without any
  signature changing. `IpcServer.required_role(route)` is the single policy table.
  No caller means a terminal on the daemon's machine, except inside a control-plane request:
  a module route opened with `auth=False` that calls `dispatch_rpc` is refused
  (`users.rpc_refusal`), so an anonymous request never runs a command with full rights.
- **Audit** - `AuditLog` appends one JSON line per action or refusal on the acting routes
  (`rpc`, `reload`, `shutdown`) and per job ending, to `data/audit.jsonl`, rotating at
  5 MiB. A disk error is counted, never raised into the request.
- **Background jobs** - `"background": true` on an RPC starts the command on its own thread
  and returns a job id; `GET /api/v1/jobs?id=` reads the output while it grows. Refusals
  (unknown command, `remote=False`, a weak role, bad arguments) are raised before the
  thread starts. `POST /api/v1/jobs {"cancel": id}` sets the job's event; the handler sees
  it as `request.cancelled()`. The terminal drives all of it: `kdx rpc --follow`,
  `kdx jobs list|show|cancel`, `kdx events` (the same SSE feed the GUI reads), `kdx stop`.
- **Command paths over RPC** - only the first word of `command` may use the dotted or
  slashed form; later words and `args.argv` are walked as subcommands while they match,
  and everything after is passed to the handler verbatim.
  `core.ipc.allow_anonymous_shutdown` (default `false`) decides whether an
  unauthenticated client may stop the daemon. `core.ipc.allowed_hosts` lists the `Host`
  names a LAN-bound plane answers to (DNS rebinding guard; loopback names always pass).
- **Token** - `core.ipc.token` is the shared secret. Empty means the chassis mints an
  ephemeral token at boot; a static value survives restarts and is what a remote
  `kdx status --target` should present. The header is `X-Kdx-Token`.
- **Client** - `IpcDiscovery.load(path)` for the local file,
  `IpcDiscovery.remote("http://host:port")` for anything else. `call(command, args)` posts
  one rpc; `request(route, method=...)` answers any route.
- **Delegated commands** - `POST /api/v1/rpc` resolves the command path against the
  daemon's registered module commands, runs the real handler with a namespace built from
  the declared `CliArgument` set, and answers `200`/`404`/`400`/`501`. The path may nest to any
  depth (`nestdb index rebuild`), because resolution walks `CliCommand.subcommands` rather than
  assuming two levels. `kdx rpc` and
  `kdx --remote` are thin clients, so a one-shot command reuses the running daemon
  instead of booting a second chassis.
- **Module routes** - an `IpcRoute` is path, handler, methods, auth flag, owning module,
  and an optional `content_type`. Core paths are reserved at registration time, and
  `GET /api/v1/schema` lists the module routes a client can expect. The declaration itself is
  checked in `__post_init__` (`v0.2.7`): a path carrying whitespace or a control character - a
  CR, an LF, NUL, DEL - is refused, as is a method that trims to nothing or sits outside `GET`,
  `POST`, `PUT`, `DELETE`, `PATCH`, `HEAD`, `OPTIONS`. A CR welded onto a path would ride out as
  a header, and a verb no server dispatches is an ambiguous request line, so both fail at
  registration with `IpcError` and a hint rather than at request time.
- **Content types** - the default answer is JSON, and a handler keeps that behaviour for
  free. It may also return `bytes`, a `str` with a declared type, or an `IpcResponse` that
  owns body, media type, status, and headers; `guess_content_type()` labels a file name the
  same way the static server does. The chassis writes the bytes it is handed - nothing here
  knows what a dashboard is.
  A large file goes back as `IpcFile(path)`: the chassis answers its `Range` and
  `If-None-Match` and sends it in 256 KiB chunks, so it never sits in memory whole (a static
  mount is served the same way since 0.9.6).
- **Static mounts** - `IpcStaticMount(route_prefix, directory)` puts a directory on the same
  port: an index name decides `/`, a weak `ETag` answers `If-None-Match` with `304`, `HEAD`
  answers without a body, writes get `405`, an `auth=True` mount asks for the token, and every
  requested segment is checked so `../` cannot climb out of the mounted directory. That
  check is a normalisation, not a string match: the subpath is unquoted first, `/` and `\\`
  are folded to one separator, Windows drive letters, alternate data streams, and reserved
  device names are refused, and containment is verified on the resolved path - case-folded
  on a case-insensitive filesystem, so a real file is never answered with a 404.
  A mount shares the console's origin, so a directory of **user content** (uploads, exports,
  reports) is registered with `untrusted=True`: every file is answered with
  `Content-Security-Policy: sandbox` and the types a browser runs script in (html, svg, xml)
  with `Content-Disposition: attachment` (`http_files.mount_headers`). Media still shows inline.
- **One request, one connection.** The control plane answers with `Connection: close` and the
  handler sets its own `close_connection` flag, so an HTTP/1.1 client that offered keep-alive
  receives exactly one answer and a closed socket; the dispatch loop never waits for a
  request that will not come (`v0.2.4`).
- **Atomic discovery.** The endpoint announcement in `var/chassis.ipc` is written to a `0600` sibling
  the process owns and renamed into place, so a reader - `kdx status`, an external health check -
  finds a complete file or the previous one, never the empty window a truncated publish left
  behind (`v0.2.5`).
- **Teardown is quiet.** Stopping the plane closes the listening socket while a client may still
  be mid-request. A broken pipe, a reset peer, or a descriptor that vanished is the expected
  ending: the handler records one line and keeps serving, at debug level while the chassis
  stops and at warning while it runs. A fault that is not a socket is never swallowed (`v0.2.5`).
  `Caller`, `current_caller` and `acting_as` are exported from the package root, so a module may rely on them; a job started over rpc runs with the caller that submitted it, and `IpcRequest.caller` / `CliRequest.caller` carry it explicitly.

## 6. Signal handling and exit codes

The chassis installs handlers so an interactive Ctrl-C never leaves a traceback:

| Input | Meaning | Exit code |
| --- | --- | --- |
| `SIGINT` | operator interrupt | `130` |
| `SIGTERM` | supervisor stop (systemd, containers) | `143` |
| `SIGBREAK` | Windows console close; joins the same gate as `SIGINT` | `130` |
| `POST /api/v1/shutdown` | planned stop | `0` |
| `Chassis.request_clean_stop()` | in-process stop | `0` |
| `SIGHUP` | configuration reload on POSIX; the daemon keeps running, also when the new configuration is refused | - |

A second stop signal that arrives more than 1.5 s after the first, while the shutdown is
still running, ends the process at once with the same `128 + signal` code (the usual "second
Ctrl+C forces it"): a task that never returns cannot make the daemon unkillable.

Both stop paths route into the same stop sequence: modules stop in reverse order,
logging is flushed and closed, and the process exits with the conventional
`128 + signum`. Windows delivers `SIGBREAK` too, and it is not a fifth exit code: the
coordinator records it as the `SIGINT` number, so an interrupt aborts with `130` wherever the
signal arrives while the log still names what came in (`v0.2.3`). SIGHUP is the one
non-stopping signal: `SignalCoordinator` records the
request, the lifecycle loop calls `Chassis.reload_config()`, the diff is published as
`core.config.reloaded`, and each module's `on_config_reload` runs with its scoped
config - after every `check_config_reload` accepted it, and undone for all if one fails. `core.reload.sighup` (default `true`) turns it off where the signal is noise: the signal is then ignored. Other codes: `1` handled failure, `2` usage error, `3` configuration
error, `141` the reader of a pipe left (`kdx logs | head`).

## 7. Threading model

- The **lifecycle loop** owns the ticks and the stop decision.
- The **IPC worker** answers HTTP and posts the stop request.
- **Module threads** are the module's own business; the contract only demands that
  `stop()` joins them inside `stop_timeout`.
- **The managed asyncio loop** (`--asyncio`, `core.async.enabled`) is one event loop on a
  named daemon thread owned by the chassis. `context.submit_async(coro)` hands back a
  `concurrent.futures.Future`; `context.run_async(coro)` uses that loop when it exists and a
  private loop when it does not, so module code never branches on the option.
- **Worker supervision** (`core.supervision.enabled`) polls the threads modules declared
  through `workers()`. The first time a watched thread dies, its module moves to `failed`
  and `core.worker.lost` is published - once per worker, so a thread that dies at boot
  does not flood the log. Since `v0.2.3` the built-in ticker is a scheduled task rather than a
thread; since `v0.2.4` the built-in load sampler is a real thread that `system_info` reports
through `workers()`, so supervision watches shipped code and `stop()` joins what `start()`
started.
- **The periodic scheduler** (`core.scheduler.enabled`, default `true`) holds the tasks
  modules declare with `context.schedule(interval_seconds, callback)`. By default it owns no
  thread at all: the lifecycle tick calls `run_due()`, so recurring work runs on the chassis
  clock and needs no join. `core.scheduler.threaded` instead runs one named `kdx-scheduler`
  thread that `stop()` joins inside `stop_timeout`. A callback that raises is counted and
  logged; it never ends the loop. `heartbeat` schedules its ticker through this primitive (`v0.2.3`),
so the built-in needs no thread of its own and the beats stop with the clock. A callback
may also take scheduler decisions of its own: a sweep runs from a snapshot taken with the
guard held and calls each task with the guard released, so a task may schedule another one,
unschedule its neighbour, or withdraw its own name (`v0.2.4`). `backup_engine` pairs the two
primitives in shipped code (`v0.2.5`): a `schedule_interval` declares an `auto_sweep` task, and the
copy that task starts takes the same named lock a manual run takes, so a sweep that arrives
while a copy is running steps aside by decision of the lock, not by luck of timing. Shutdown is
cooperative in both models (`v0.2.7`): once `stop()` has set its flag, `run_due()` stops launching
callbacks and leaves the queued tasks to the next beat, and the scheduler records which callback
is on a worker (`active_task`, `active_seconds()`) so a join that times out names the stuck task
and how long it has been running instead of naming a thread. Retention got its own beat in the
same release: `backup_engine.prune_interval` declares an independent `auto_prune` task that ages
stamped copies out under that same named lock, and reports the space it took back to `health()`
and `kdx doctor`, so pruning no longer depends on a copy happening to land.
- The bus is lock-protected; handlers run outside the lock, so a handler may do
  anything the bus API allows without deadlocking.
- Logging is thread-safe by construction (one `LoggerFactory`, stdlib handlers).
- A JSON log line keeps the types a module passed - numbers stay numbers, mappings stay
  mappings - and shortens only what JSON cannot hold, so a shipper filters data rather than
  parsing text (`v0.2.3`).

## 8. Discovery and module lifecycle

```text
new --> initialized --> running --> stopped
  \          |              |
   +---------+--------------+--> failed      (a phase raised)
                 |
              disabled   (manifest or configuration said so)
```

Discovery failures are data, not exceptions: a broken plugin is recorded in the
`DiscoveryReport` (candidates, skipped, failures) and reported by `kdx doctor` and
`kdx modules list`. The chassis boots with zero modules rather than dying with one.

The contract is a `runtime_checkable` `Protocol` (`ModuleProtocol`) plus an optional
`Module` base class that wires `config`, `logger`, `bus`, and `context` from the
handed `CoreContext`. Registration checks the protocol and records a failure instead
of raising, so one bad module never costs the chassis the rest.

The optional declarative hooks (`config_schema()`, `ipc_routes()`, `static_dirs()`, `diagnostics()`) are read at
registration - before `init(context)` has run, because the chassis wants the routes, schemas,
and commands a module declares before anything starts - and they are collected again once
`init(context)` succeeded. A module that needs its configuration or paths to answer one of
those hooks therefore returns an empty or baseline report on the first pass instead of
raising, and its real declarations appear after initialization; `kdx doctor`, `kdx config check`,
and the control plane read the post-initialization set, and `modules[].declarations_after_init`
says which of the two the chassis is showing. `diagnostics()` is the exception: the chassis
runs it the first time something reads the checks (`kdx doctor`, `kdx status`, `kdx modules`,
`/api/v1/status`, MCP `kdx_health`) and keeps the answer for the rest of the process, so a
command that never shows them - a search, a write - never pays for them. Inspection commands
ask `health()` and `diagnostics()` only after `ensure_initialized()`, so a command never
queries a module that has only been discovered. Since `v0.2.2` the three built-in proof modules declare those hooks
themselves - `backup_engine`, `heartbeat`, and `system_info` together declare twelve scoped keys,
three diagnostic sets, and the routes `/api/v1/backup/plan` and
`/api/v1/system/snapshot` - so the contract is proven inside the package that ships it.

**Dependencies.** A module whose `depends_on` names an unknown module, one that failed or a cycle is
not started: its state is `failed`, `kdx doctor` says why (error), and the others run. A dependency
that is only switched off does not block it. `core.modules.strict_discovery: true` refuses the boot
over such a problem, as over a module that does not load. A module that calls `sys.exit()` while it
is imported is a module that does not load.

**One bad part does not stop the rest.** An exception in a route becomes one log line and a `500`
that says nothing about the reason; a request with `Transfer-Encoding` answers `411`, because its
body is not read; a handler, subscriber or task that calls `sys.exit()` or lets an asyncio
cancellation out ends itself only; a client that takes nothing for 30 seconds loses its WebSocket
(over TLS when its user is removed or the daemon stops).

## 9. Public API and versioning

The package root `__all__` is the frozen public surface (core API `v2`): the module
contract, the declarative CLI contract, layered configuration, the event bus, chassis
lifecycle, paths, logging, exceptions, and the control plane. Additive changes are
allowed inside `v2`; anything that breaks an import or a signature moves `CORE_API_VERSION`
and the package's MINOR version while it is `0.x` (MAJOR from `1.0.0` on). `kdx_core.__version__` is the single version source; `pyproject.toml`
reads it dynamically.

The freeze policy is mechanical:

| Change | Effect |
| --- | --- |
| New export, new optional keyword, new command | additive: `v2` keeps going |
| Renamed or removed export, changed signature | breaking: `CORE_API_VERSION` and MINOR move (MAJOR from `1.0.0`) |
| `kdx_core.CORE_API_VERSION` | the string a module can assert against |

The wheel ships a `py.typed` marker, so type information travels with the package. A patch
release on the `0.2` line (`0.2.1`, `0.2.2`, `0.2.3`, `0.2.4`, `0.2.5`, `0.2.6`, `0.2.7`,
`0.2.8`, `0.2.9`, `0.2.10`) carries hardening and dogfooding under the same `v2` surface: no new
export, no changed signature, no renamed configuration key - `v0.2.10` grew two documented
opt-in configuration keys and nothing else a module could import. `v0.3.0` is the first minor
on the same `v2` surface and stays additive: it exports `ProjectIdentity`, `project_identity`,
`ContractRow`, `ContractDrift`, `ContractReport`, `contract_rows`, and `verify_contracts`, grew
the optional `contracts()` hook and four configuration keys, and moved no import, signature,
or key name.
Core API v2 added, without breaking a single existing import: `InstanceLock` and
`LockHolder`, `AsyncRuntime`, `WorkerSupervisor` and `WorkerRecord`, `DiagnosticCheck` and
`DiagnosticSeverity`, `IpcRoute`, `IpcRequest`, `IpcResponse`, and `IpcStaticMount`,
`guess_content_type`, `ConfigSchema`, `ConfigField`, `ConfigKind`, and `ConfigIssue`,
`NamedLock`, `NamedLockRegistry`, and `LockTimeoutError`, `TaskScheduler` and `ScheduledTask`.

## 10. Chassis primitives: durable paths, named locks, tasks

Each of these exists because a module otherwise hand-rolls it badly: a private lock file
with no owner recorded, a thread that never joins, a directory that disappears when an
operator moves `state_dir`, a `time.sleep()` loop with no shutdown path.

- **Path roles.** `state_dir` is the runtime role (logs, discovery file, instance lock,
  `locks/`); `durable_dir` is the project role (`data/` by default) and does not move when the
  runtime role does; `data_dir` stays the module-data role. `ensure_directories()` prepares all
  of them at `initialize()`, before any module runs, so no module has to mkdir anything. A command
  that starts no module (`config show`, `users list`, `--help`) makes none: whoever writes the first file makes
  its folder (`owner_only.private_parents`), and the log folder comes with the first warning.
- **Named locks.** One registry per chassis, one file per name, an `flock` on the descriptor
  plus a JSON payload naming the live holder. Which primitive takes that lock -
  `fcntl.flock` on POSIX, `msvcrt.locking` on Windows - is resolved once at import, so no
  runtime branch pays a function-level import and no type checker meets a POSIX-only
  attribute on Windows (`v0.2.8`). Acquisition is non-blocking by default
  (`timeout=0.0`), because holding a lock is a coordination decision and queueing is a design
  decision the caller makes. Shutdown releases every name the process took, so a crash leaves
  a *stale* file that `kdx doctor` can explain rather than a permanent lock. `hold(name)`
  inspects the registry and reserves the name in one guarded step, so a same-name claim
  from two threads cannot both pass a check and then wait on a collision it already lost. A claim that cannot write its owner payload is
withdrawn: the descriptor is released and the error re-raised, so no caller trusts a lock
that names nobody (`v0.2.3`). `backup_engine` takes one of these locks per run, which is how
two copies of the same tree are kept from the same destination. A scan of the locks directory
answers with only the names a lock could have written: a dot file, an editor's swap file, and
any name `lock_name()` refuses are not locks and never look stale (`v0.2.5`).
- **Periodic tasks.** A task is data: interval, callback, first delay, repeat flag. The
  chassis clock decides when it is due, the scheduler runs it, catches its exceptions, and
  publishes `core.task.run` / `core.task.failed`, so a module's recurring work stops exactly
  when the chassis does. Two bounds keep it cheap to run forever: the last error a task
  keeps is truncated (`MAX_ERROR_LENGTH`), and `unschedule()` purges the task, its order entry, and
  its numeric-suffix bookkeeping, so a withdrawn name leaves nothing behind and an issued
  number is not recycled while its base still has a live task.
- **Spread and calendar slots** (`v0.5.0`). `schedule(..., jitter=, window=, days=)` and
  `schedule_at("mon 02:00-05:00", ...)` add random spread and wall-clock slots to the same
  scheduler. Interval waits stay on the monotonic clock; a slot is computed from the wall
  clock (`kernel/calendar.py`) and again when that clock jumps (a suspend, a correction;
  `kernel/scheduler_clock.py`), so neither shifts a weekly job.
- **Rate limiter** (`kernel/limiter.py`). Minimum gap, daily budget, cooldown; state in
  `data/limiters/<name>.json` under a named lock, so processes share it and restarts keep it.
  The limiter owns the decision "may I call now"; the caller owns the call.
- **Supervised processes** (`kernel/process.py`). Children run in their own process group;
  output goes to the log, a timeout or `shutdown()` ends the whole group - politely, then for good -
  and shutdown ends them
  before the scheduler and modules stop so no thread is stuck waiting on a child.
- **Durable queue** (`kernel/queue.py`, module `job_queue`). Tasks as rows in a SQLite file
  with state, attempts and backoff; claiming is one `BEGIN IMMEDIATE`, so two workers or two
  processes never take the same task. Unlike `kernel/jobs.py` (in-memory RPC jobs), it
  survives a restart.
- **Module scopes** (`kernel/scope.py`). `context.scope("<module>")` returns a `ModuleScope`;
  `subscribe`, `schedule`, `schedule_at`, `register_ipc_route`, `register_static_dir` and
  `on_dispose` each record their own undo. The chassis runs the undos newest first as soon as
  that module's `stop()` ended - done, failed or timed out - and closes whatever is left on
  `core.stopped`. A failing disposer is logged and never blocks the rest; closing twice is
  harmless; a registration made after the scope closed is undone at once; a route or mount that
  another module replaced in the meantime is left alone. Scopes are opt-in: a module that
  registers through `context` directly behaves as before.
- **Module reload** (`kernel/module_reload.py`, `kdx module-reload`, `POST /api/v1/modules/reload`).
  Prepare first, swap second: the module's code is purged from `sys.modules`, imported again and
  contract-checked while the running instance is untouched; a refusal puts the old code back.
  Then the module (and with `--cascade` its running dependents) is stopped, the new instance is
  registered, initialised and started, and its routes, mounts and workers replace the old ones. If
  it cannot come up the old code is restored and started again (`rolled_back`). Not reloadable
  without a restart: a rename, a changed `depends_on`, `module_admin` itself. Register through the
  scope in `start()`, because the scope is closed on `stop()`.
- **Static content.** The chassis owns the one socket; a module owns its files. A mount is a
  prefix plus a directory, and the media type comes from the file, so a dashboard costs no
  second server and no proxy.

## 11. Boundaries

- **Single process.** No cluster, no distributed lock service, no external database or cluster store (SQLite files
  only, opt-in through `context.db`, the job queue and the transaction journal). The
  scheduler is in-process periodic work, named locks are advisory and per-process, and the
  chassis owns the directories; modules own what they write inside them.
- **No plugin isolation.** A module runs in-process; the contract and the timeout are
  the isolation.
- **Stdlib first.** PyYAML, rich and cryptography exist for config parsing, the terminal
  surface and sealed secrets;
  everything else is the standard library.
- **Headless first.** The CLI is a thin client of the declarative command tree;
  the web console is an add-on on the same tree. No TUI is planned.
