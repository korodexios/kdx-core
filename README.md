# kdx-core

Industrial-grade, headless **microkernel chassis** that seeds every kdx project.
The core is a daemon-style engine that owns lifecycle, configuration, structured logging,
module discovery, and signal-safe shutdown. User interfaces (CLI, web console, REST) are thin
clients that talk to the same core and never reimplement it.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/korodexios/kdx-core/main/docs/images/architecture-dark.svg">
  <img src="https://raw.githubusercontent.com/korodexios/kdx-core/main/docs/images/architecture-light.svg" alt="Diagram: thin clients (kdx CLI, web console, MCP, HTTP and WebSocket) on top, one headless chassis in the middle, built-in modules and your own modules below" width="860">
</picture>

- **Package:** `kdx-core` (import name `kdx_core`)
- **Names:** the project, package, and repository are all `kdx-core`; everything you type
  starts with the command `kdx`
- **Python:** 3.11+ (developed on 3.13), `uv`-first, `venv` + `pip` compatible
- **Bootstrap:** uv (Astral) owns the environment - `uv venv`, `uv sync --extra dev`,
  `uv run kdx ...`, `uv tool install kdx-core`, `uv lock` for a consumer's own pins
- **Dependencies:** `pyyaml` (config files), `rich` (the wizard layer)
- **Release:** `v0.23.1`, core API frozen at `v2`

**Install:** `uv tool install kdx-core` (or `pipx install kdx-core`), then `kdx init my_service`.
In a copy of this repository `./install.sh` (Linux, macOS) or `.\install.ps1` (Windows) is a guided,
coloured installer in English or Slovak (`--dry-run` shows the steps without running them).

---

## What it looks like

Start in the terminal: `kdx init` writes a complete project (log lines on stderr are hidden here).

<img src="https://raw.githubusercontent.com/korodexios/kdx-core/main/docs/images/terminal-init.svg" alt="Terminal: kdx init my_service writes 35 files, then kdx hello answers from the new project" width="860">

Ask the running daemon with `kdx status`, run a command inside it with `kdx rpc`:

<img src="https://raw.githubusercontent.com/korodexios/kdx-core/main/docs/images/terminal-status.svg" alt="Terminal: kdx status lists 13 running modules, then kdx rpc runs a command of the demo inventory module" width="560">

The web console (`kdx ui`) is an optional layer. This page comes from a demo module's `[ui]` table,
with no HTML or JavaScript; it follows the system's light or dark theme.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/korodexios/kdx-core/main/docs/images/console-dark.png">
  <img src="https://raw.githubusercontent.com/korodexios/kdx-core/main/docs/images/console-light.png" alt="The shell (kdx ui) on Home: the areas on the left; one sentence says that one thing needs a person, with the late loans one click away; the modules' numbers below, empty ones folded" width="860">
</picture>

---

## Documentation

| Document | Audience | What it answers |
| --- | --- | --- |
| [docs/TUTORIAL.md](https://github.com/korodexios/kdx-core/blob/main/docs/TUTORIAL.md) | humans, new | five minutes from `kdx init` to a running custom module |
| [docs/CLI_REFERENCE.md](https://github.com/korodexios/kdx-core/blob/main/docs/CLI_REFERENCE.md) | humans, operators | every command, flag, exit code, install path, LAN and auth option |
| [docs/ARCHITECTURE.md](https://github.com/korodexios/kdx-core/blob/main/docs/ARCHITECTURE.md) | humans, engineers | microkernel design, config flow, event bus, IPC, signals, API freeze |
| [docs/ROADMAP.md](https://github.com/korodexios/kdx-core/blob/main/docs/ROADMAP.md) | everyone | the phase history and what ships next |
| [CHANGELOG.md](https://github.com/korodexios/kdx-core/blob/main/CHANGELOG.md) | humans, operators | notable changes per release, newest first |
| [docs/TRANSLATING.md](https://github.com/korodexios/kdx-core/blob/main/docs/TRANSLATING.md) | translators, agents | adding a language: `kdx locale add`, `todo`, `apply` |
| [docs/INTEGRATIONS.md](https://github.com/korodexios/kdx-core/blob/main/docs/INTEGRATIONS.md) | integrators, agents | MCP for AI agents, n8n/Zapier/Make webhooks in and out, WebSocket, tokens |
| [docs/SECURITY.md](https://github.com/korodexios/kdx-core/blob/main/docs/SECURITY.md) | operators, integrators | the security level, keys, sealed secrets, sign-in, tokens, moving, restoring |
| [docs/N8N.md](https://github.com/korodexios/kdx-core/blob/main/docs/N8N.md) | automation builders | n8n step by step, with two tested example workflows to import |
| [docs/AGENTS_GUIDE.md](https://github.com/korodexios/kdx-core/blob/main/docs/AGENTS_GUIDE.md) | AI agents, LLMs | contract-first reference: golden rules, module blueprint, manifest spec, verification loop |
| [llms.txt](https://github.com/korodexios/kdx-core/blob/main/llms.txt) | AI agents, LLMs | byte-identical mirror of the agent guide, sized for a context window |
| [AGENTS.md](https://github.com/korodexios/kdx-core/blob/main/AGENTS.md) | both | the working agreement: commands, layout, rules, the verification bar |
| [.agents/skills/](https://github.com/korodexios/kdx-core/tree/main/.agents/skills/) | AI agents | playbooks: project setup, CLI wizard UX, verification |

`docs/AGENTS_GUIDE.md` and `llms.txt` are kept byte-identical by a test, so an agent can
read either and hold the same contract; `kdx guide` prints it from the installed package. `kdx init` seeds a tailored `docs/AGENTS_GUIDE.md`
(and `AGENTS.md` with the rule files of every agent) into each project it generates.

---

## Quickstart

```bash
uv venv --python 3.13            # uv (Astral) owns the env: no pip, no ensurepip needed
uv sync --extra dev              # resolve and install dev tools; or: uv pip install -e ".[dev]"
uv run kdx --version             # run any command inside that environment
source .venv/bin/activate        # or stay activated and drop the 'uv run' prefix

kdx --version
kdx doctor                       # environment, config provenance, modules (--json for CI)
kdx status                       # query the running daemon over its control plane
kdx logs -n 50                   # tail the rotating log file (no POSIX tail needed)
kdx logs --rotate                # archive the log; the daemon reopens the path
kdx modules list                 # what auto-discovery found
kdx config show --key core.      # resolved values with the layer each came from
kdx run --once                   # boot, one tick, clean stop (CI friendly)
kdx run --host 0.0.0.0 --port 18123   # expose the control plane to the LAN
kdx heartbeat status             # a module-provided command
kdx system diagnostics           # interactive diagnostics menu (pick a section)
kdx backup run --dry-run         # simulate; --exclude patterns are honoured
kdx module new my_plugin        # scaffold a module (manifest, config schema, test) into the project
kdx locale check                 # are the message catalogues complete (kdx locale extract refreshes them)
kdx init my_service --path ../my_service   # seed a whole new project from the chassis
kdx wizard                       # interactive numbered-menu wizard (TTY only)
kdx ui                           # browser console: status, every module command, logs, config
kdx tls init && kdx run --tls    # https control plane (self-signed, via openssl)
kdx users add jana --role operator   # a personal token with a role; kdx audit shows who did what
kdx rpc --follow backup run      # run inside the daemon with live output; kdx jobs / kdx events / kdx stop
kdx service install              # start the daemon at logon (Task Scheduler / systemd / launchd)
```

Install the chassis from [PyPI](https://pypi.org/project/kdx-core/), entirely with uv:

```bash
uv tool install kdx-core         # a global kdx on PATH
uv add kdx-core                  # a dependency of your project ('uv pip install kdx-core' without one)
uv lock                          # records the exact version
uv tool install "git+https://github.com/korodexios/kdx-core.git@v0.23.1"   # the same from the release tag
```

The package is called `kdx-core`; only the command is called `kdx`. While the version is `0.x`, a new
middle number may break a project, so cap it: `kdx-core>=0.23.1,<0.24`.

Without uv, `python3 -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]"`
still works - until the interpreter is PEP 668 `EXTERNALLY-MANAGED` and ships no `pip` and
no `ensurepip`, which is why uv leads the docs and the `Makefile` runs under `uv run` whenever
uv is on `PATH`.

CI and non-interactive runs pass `--yes`, plus `--no-log-file` on a read-only
filesystem. `kdx run --once` never prompts and never hangs: the chassis auto-detects
non-TTY stdin and forces `core.cli.interactive=false`. Development shortcuts:
`make install`, `make lint`, `make typecheck`, `make test`, `make check`, `make demo`.

## What the chassis guarantees

- **Precedence is sacred.** `CLI > env > kdx.local.yml > kdx.yml > defaults`. The env
  layer maps `KDX_CORE__IPC__PORT` to `core.ipc.port`. `kdx config show` names the layer of every
  key and masks secret-shaped values (`--reveal` to see them); `kdx config check` fails CI
  on a key nothing reads or a module schema violation; and `kdx --env-alias LEGACY=core.key`
  gives an old environment variable a home in that same provenance.
- **Clean shutdown.** `SIGINT` exits `130`, `SIGTERM` exits `143`, an operator stop
  (including `POST /api/v1/shutdown`) exits `0`; `SIGBREAK` on Windows joins the same
  gate. Module `stop()` hooks always run, in reverse order, inside `stop_timeout`.
- **One daemon per root.** `var/chassis.lock` is claimed before any module starts; a second
  daemon on the same root exits `1` naming the live holder instead of binding a fallback
  port and looking healthy while doing nothing.
- **Reload without exit.** SIGHUP (POSIX) and `kdx reload` re-read the layers, publish the
  changed keys on the bus, and call each module's `on_config_reload` - the daemon keeps
  running and its port never moves.
- **Delegation, not a second boot.** `kdx rpc COMMAND` and `kdx --remote COMMAND` post one
  `POST /api/v1/rpc` to the running daemon and exit with its code.
- **Zero stubs.** Every branch runs. `kdx init` writes a project whose own `make check`
  is green on arrival, with a smoke test that boots the chassis in-process.
- **Stdlib first.** PyYAML parses configuration, rich drives the terminal, cryptography
  seals secrets and backups; everything
  else is the standard library. A new dependency needs a paragraph of justification.
- **Headless first.** The CLI is a thin client of the same in-process core the web console or a
  REST client will use. Modules never write to stdout.
- **Crash-proof CLI.** Numbered menus, `[default]` in brackets, `while True` validation
  loops, and no traceback at the operator.
- **Diagnostics to stderr.** Status tags `[✓] [?] [!] [i]` are locale-neutral, stdout
  stays clean for scripting, and `--json` payloads are machine-stable.

## Layout

```text
src/kdx_core/
  version.py / constants.py / exceptions.py   # versions, exit codes, error hierarchy
  paths.py / validate.py / units.py           # root discovery, polite validators, formatters
  config/    # LayeredConfig: five layers, dotted keys, typed getters, provenance
  logging/   # structured logging: stderr + rotating file, cooperative rotation
  events/    # EventBus: thread-safe pub/sub, wildcards, recursion guard
  kernel/    # the microkernel: contract, CLI contract, context, discovery, registry,
             # chassis, signals, ipc
  cli/       # thin clients: argparse surface, rich wizard, core commands,
             # project templating (init_project.py), scaffolding (scaffold.py)
  modules/   # built-in modules (heartbeat, system_info, backup_engine, job_queue, web_console, metrics,
             # module_admin, mcp_server, realtime, updates, webhooks, wiki) - a pure
             # discovery root: adding code here is the intended extension point
docs/        # the documentation suite, including the roadmap
.agents/skills/  # canonical playbooks, seeded into every project
tests/       # pytest; no network, no sleeps longer than one lifecycle tick
```

## Control plane

`kdx run` binds `127.0.0.1:18123` by default and writes `var/chassis.ipc` (mode `0600`)
with `pid`, `port`, `host`, and `token`. Eight endpoints answer: `GET /health`,
`GET /api/v1/schema` (the machine-readable contract), `GET /api/v1/status`,
`GET /api/v1/whoami`, `GET /api/v1/jobs`,
`POST /api/v1/shutdown`, `POST /api/v1/reload`, and `POST /api/v1/rpc`; authenticated reads
require the token (`X-Kdx-Token`, compared in constant time) unless `core.ipc.auth: false`,
which opens reads only - reload and RPC always need the token. A request from a foreign
web origin (or a DNS-rebinding `Host`) is refused, so a browser tab cannot drive the daemon.
Modules add their own paths declaratively with `ipc_routes()`, and the contract endpoint
lists them. Set `core.ipc.host: 0.0.0.0` to serve
the LAN (the default port, 18123, avoids the usual 8000/8080/8123 neighbours; change it with
`core.ipc.port`), and `kdx status --target host:port` to query a remote chassis.

## Agents and automation

- **MCP server:** every module command is a tool for AI agents. `kdx mcp serve` (stdio, for
  Claude Code, Cursor, VS Code, Windsurf) and `POST /api/v1/mcp` (Streamable HTTP, for remote
  agents and n8n); `kdx mcp config --write` registers it, `kdx mcp tools` lists the tools.
- **Webhooks:** bus events out to n8n, Zapier, Make, Slack or ntfy, signed with HMAC-SHA256
  (`modules.webhooks.targets`, `kdx webhooks test`); events in through
  `POST /api/v1/webhooks/inbound` with a contributor token.
- **WebSocket:** `/api/v1/ws` - subscribe to events, run commands, publish, on one connection.
- **Rules for every agent:** `kdx agents sync` writes CLAUDE.md, GEMINI.md, Cursor, Copilot,
  Windsurf and Cline rule files from one `AGENTS.md` (`--check` in CI); `kdx playbook` is the
  agent playbook. Tokens work as `Authorization: Bearer` too.

- **Measurements:** `context.metrics` (counter, gauge, summary, collector), host CPU, memory
  and disk built in; `GET /metrics` for Prometheus/Grafana, `?format=json` for Home Assistant,
  `kdx metrics` in the terminal, optional `core.metrics.snapshot` events for push bridges.
- **Project wiki:** `kdx wiki` in the LLM-wiki layout (raw sources, `SCHEMA.md`, `index.md`,
  `log.md`, `[[wikilinks]]`) - public `docs/wiki/`, internal git-ignored `docs-dev/wiki/`, one file
  per language (`page.sk.md`); `kdx wiki export` merges it into a wiki or Obsidian vault you run.
- **Improving the core:** agents draft `kdx proposal` notes instead of editing the core; the
  owner reviews and sends them (`kdx proposal send`) - see [CONTRIBUTING.md](https://github.com/korodexios/kdx-core/blob/main/CONTRIBUTING.md).

See [docs/INTEGRATIONS.md](https://github.com/korodexios/kdx-core/blob/main/docs/INTEGRATIONS.md).

## Seeding a project

`kdx init my_service` writes a chassis project: `pyproject.toml` with a console script,
`kdx.yml`, `Makefile`, `README.md`, `AGENTS.md` (plus the rule files every coding agent
reads, and `.mcp.json`), `docs/`, `.agents/skills/`,
`src/<pkg>/cli.py`, a first module with a manifest, and smoke tests that boot the
chassis in-process. Nothing is a placeholder: the generated tree passes `ruff`, strict
`mypy`, and `pytest` on arrival, and its chassis dependency comes from
PyPI, from the version that wrote the project up to the next one that may break it.
`kdx init --chassis-source git` pins the release tag of the repository instead (that needs `git` at
install time). The project owns its user-facing language through
`i18n.translate()` (stdlib gettext, source strings as the fallback), so the chassis
stays locale-neutral and English logs and IPC payloads stay machine-readable.

## GUI, database and containers

Everything below works from the terminal first; the web console is only an add-on layer.

- **GUI from the modules.** A module declares a `[ui]` table in its `kdx_module.toml` and the web
  console (`kdx ui`) draws a tab for it - no HTML or JavaScript. A person can rename, hide and
  reorder tabs, add their own shortcut buttons and keep form values and defaults; it is stored per
  user on the daemon (`kdx ui prefs`). `kdx ui manifest --json` shows exactly what the browser gets.
- **Signing in.** On this computer `kdx ui` signs you in by itself. From a phone or another
  computer people sign in with a name and a password ("Remember me" keeps them signed in).
  When the console is opened to the network (`kdx init --ipc-host 0.0.0.0`, or
  `core.ipc.host`), the first person creates the admin account in the browser with a
  6-digit setup code the daemon prints (`kdx ui setup-code`); admins add more people in
  Settings, Users. For a domain behind a reverse proxy set `core.ui.public_url` and
  `core.ipc.trusted_proxies` - see [docs/SECURITY.md](https://github.com/korodexios/kdx-core/blob/main/docs/SECURITY.md) and
  [docs/TUTORIAL.md](https://github.com/korodexios/kdx-core/blob/main/docs/TUTORIAL.md).
- **The console for admins, the application for people.** `core.ui.console_role: admin` keeps the
  console, the status, the logs and the configuration from everyone else, on the server;
  `core.ui.port` gives the console a port of its own; `core.ui.home: /app/` leads people to your
  page. A program on another machine can get a token for one module only (`kdx users add NAME
  --role contributor --only /api/v1/inbox`). `core.ui.console: false` turns the console off and leaves
  your page the themes, the sign-in and the data.
- **Home says what needs you.** One sentence first: what failed or waits, worst first, one click from its
  screen, or "Nothing needs you". Empty numbers are folded. The `overview` screen does the same for your own
  data, with bars drawn to scale; `core.ui.console_home` puts a screen of yours first.
- **As many menus as you need.** `core.ui.frame`: two menus, one, the areas in a row, or none for a
  wall display. The second menu hides by itself while it would hold one item.
- **One theme for every page.** Five built-in themes, your own in `themes/` (colours, font, corners,
  buttons, shadow), and one `<link href="/api/v1/ui/theme.css">` that makes your page follow them, also
  before signing in. `/api/v1/ui/ui.css` adds ready buttons, cards, chips and lists.
- **What needs you, at a glance.** Every project uses the same six status words (`error`,
  `waiting`, `warning`, `running`, `ok`, `done`), so the console shows a small coloured bubble
  with a count on each area that has something waiting, running or wrong. Each person picks the colours
  and which bubbles they see (`kdx ui look`); a table can colour and sort its rows by state on
  request (its View menu, `kdx ui layout set --panel`). Ids, hashes and similar technical
  fields fold away under "Technical details".
- **Choosing a GUI.** `kdx ui guide` explains the tiers (`none`, `static`, `react`, `vue`) and when
  to pick each; `kdx ui doctor` reports what this machine can run (Node, Bun, browsers, a display, a
  container engine). `kdx init NAME --ui none|static|react|vue [--pm npm|bun|pnpm]` creates the
  project, `kdx ui add <tier>` adds one to an existing project, `kdx ui types` writes route types
  from the API contract, and `kdx ui test [--headed]` runs the GUI tests, headless first.
- **A database only when needed.** `context.db()` is an opt-in SQLite file with migrations;
  nothing is created unless a module asks. `kdx db list|show|query|backup` looks inside, read-only.
- **Containers.** `kdx init NAME --container` adds a `Dockerfile`, `compose.yaml` and
  `.dockerignore` (Docker and Podman). Ids are read, never assumed: `kdx container doctor` reports
  the user and id mapping and `kdx container fix` sets up rootless Podman after explaining why `sudo`
  is needed and asking - the chassis never sees your password. Verified on Debian, Ubuntu, Fedora,
  Alpine and Arch images (`scripts/distro-check.sh`).

## Installed and configured by an AI agent

The chassis expects an AI agent to install and set it up, so every decision is available as data
(`--json`) and nothing system-wide changes without an explicit answer. In this order:

```bash
./install.sh                      # asks before it installs anything
kdx doctor --json                 # environment, configuration provenance, modules
kdx playbook                      # the working guide for the agent
kdx guide --contents              # the core's whole contract, offline; --section N, --search TEXT; 'kdx guide cli'
kdx ui doctor --json              # what can run here: Node/Bun, browsers, display, container engines
kdx ui guide --json               # the GUI tiers, known limits and where each kind of state belongs
kdx container doctor --json       # only if containers are wanted: uid/gid, id mapping, rootless readiness
kdx init my_service --ui none     # add --ui react / --container as the project needs
```

Rules for the agent: read the machine with the `doctor` commands before choosing; never hard-code a
uid or edit `/etc/subuid`, `/etc/passwd` or an existing account (`kdx container fix` proposes and asks);
say which steps were skipped (`kdx ui test` reports `skipped` with a reason); and keep the choice in
`docs/BRIEF.md`. A person reading this can use the same commands - they are plain CLI.

## Core API freeze

The package root `__all__` is the public surface, versioned as `CORE_API_VERSION`
(`v2`). Modules import only from the package root:

```python
from kdx_core import CliArgument, CliCommand, ConfigField, IpcRoute, Module
```

Additive changes are allowed inside `v2`; anything that breaks an import or a signature
moves the major version. Everything added since `v2` shipped (instance lock, async runtime,
supervision, IPC routes, config schemas, named locks, scheduler, limiter, child processes,
durable queue, language service) is additive and exported; [CHANGELOG.md](https://github.com/korodexios/kdx-core/blob/main/CHANGELOG.md) has
the per release list. The wheel ships a `py.typed` marker.

## Roadmap

The phase history and what ships next live in [docs/ROADMAP.md](https://github.com/korodexios/kdx-core/blob/main/docs/ROADMAP.md). There
is no plan for a TUI, the terminal CLI and the web console are the two front ends.

## License

MIT — see [LICENSE](https://github.com/korodexios/kdx-core/blob/main/LICENSE).
