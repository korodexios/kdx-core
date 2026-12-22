# AGENTS.md - kdx-core

Working agreement for anyone editing this chassis repository. The chassis is a
foundation, not an application: every line here protects that role.

## Setting a project up (not editing the chassis)

If you were asked to install the chassis or seed a project, read `docs/AGENTS_GUIDE.md` section 0.1
and the README section "Installed and configured by an AI agent": read the machine with the `kdx
... doctor --json` commands first, never change system files or ids without an explicit answer.

## Commands

Bootstrap with uv (Astral): `uv venv --python 3.13`, then `uv sync --extra dev`, then run
anything through `uv run kdx ...`. `make` resolves itself - `uv run` when uv is on PATH,
otherwise `.venv/bin/` - and `python3 -m venv .venv && pip install -e '.[dev]'` is the
documented fallback for a host that has none of it.

```bash
make install      # uv (or pip) editable install with the dev extra
make check        # ruff + mypy --strict + pytest, in that order
make lint         # ruff check src tests
make typecheck    # mypy, strict, over kdx_core
make test         # pytest -q
make coverage     # pytest -q with the coverage floor (91%) enforced
make demo         # one start and stop of the chassis (kdx run --once)
kdx doctor        # environment, config provenance, modules, control plane
kdx status        # live daemon report over the IPC endpoint
kdx logs -n 50    # the rotating log file, no POSIX tail required
```

## Layout

- `src/kdx_core/kernel/` - the microkernel: contract, discovery, registry,
  chassis, signals, IPC. Infrastructure only; no product knowledge.
- `src/kdx_core/modules/` - built-in proof modules. This directory is a pure
  discovery root: adding code here is the intended extension point.
- `src/kdx_core/cli/` - thin clients: argparse surface, rich wizard, core
  commands, project templating (`init_project.py`), scaffolding (`scaffold.py`).
- `tests/` - pytest, no network, no sleeps longer than one lifecycle tick.
- `var/` - runtime state (logs, `chassis.ipc`, `chassis.lock`, `locks/`); never committed.
- `data/` - durable project state (databases, ledgers, indexes); survives a moved `var/`.

## Rules

1. **Headless first.** The chassis owns lifecycle, discovery, configuration, and
   shutdown. The CLI and any other front end are thin clients of that core.
2. **Zero stubs.** No TODO bodies, no `pass` placeholders, no mock returns. If a
   branch exists, it runs.
3. **Precedence is sacred.** CLI > env (`KDX_*`) >
   `kdx.local.yml` > `kdx.yml` > defaults. Read configuration through
   `LayeredConfig`, never `os.environ`.
4. **Clean shutdown.** Whatever `start()` acquires, `stop()` releases inside
   `core.lifecycle.stop_timeout`. SIGINT exits 130, SIGTERM 143, an operator stop
   (including `POST /api/v1/shutdown`) exits 0. No `KeyboardInterrupt` traceback.
5. **Diagnostics to stderr, UI to stdout.** Modules never write to stdout.
6. **Crash-proof CLI.** Numbered menus, `[default]` in brackets, `while True`
   validation loops, `[✓] [?] [!] [i]` tags, `--yes` plus non-TTY detection.
7. **Stdlib first.** A new dependency needs a paragraph of justification, not a line.
8. **A limited admin is not an admin.** Before a caller acts for somebody else or changes who
   may do what (people, settings, sign-in links, other people's jobs), ask `caller.full_admin`,
   never `caller.allows("admin")`: a token limited to some paths could lift its own limit.
9. **The console starts closed.** Every route and command of a chassis module belongs to the
   console and needs `core.ui.console_role`; what people below that role may use is listed in
   `APPLICATION_ROUTES` (`kernel/console_access.py`). A command that takes a path must not reach
   the daemon's own secrets in `var/` and `data/`.

## Versioning

`MAJOR.MINOR.PATCH`, applied for real, so a number says what changed:

- **PATCH** - bug fixes and hardening only: nothing new to learn, nothing to change downstream.
- **MINOR** - a new capability (command, flag, config key, export, route), or, while the
  version is `0.x`, anything that breaks a downstream project.
- **MAJOR** - only by the owner's decision. `1.0.0` comes once other people use the core and
  nobody objects; from then on a breaking change moves MAJOR.
- **While `0.x`, no backward compatibility:** a rename is complete (ids, folders, routes,
  config keys, metadata); no old alias, no deprecation shim. `CHANGELOG.md` lists it under
  "Changed" with **Breaking:** and the one-line migration.
- **A tool that needs a lower role than before is news.** Every agent with that role gets it with the
  update, so CHANGELOG says so under "For existing projects", with the name for `modules.mcp.tools_off`.
- **One release per request.** The phases of one piece of work are commits on its branch; the
  version moves once, when the whole request is done. A change to docs, tests or CI alone
  makes no release. Several fixes in one release are still one PATCH step.

## Verification

Coverage is a ratchet, not a report: `make check` runs `pytest --cov` with
`--cov-fail-under=91`, under the measured total (92.1% at v0.9.25), so a new untested
branch fails the bar. `pytest-cov` is a dev-extra tool only - the runtime stays
PyYAML, rich and cryptography.

Quote the failing command before and after the fix. `make check` is the bar;
`kdx init` output must stay lint-clean, type-clean, and runnable. The console installs
one command, `kdx`.
