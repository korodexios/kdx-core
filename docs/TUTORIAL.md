# Tutorial: Five Minutes to Your First Module

Goal: from an empty directory to a running chassis with a custom module of your own,
verified by `make check`. You need Python 3.11+ and `uv` (or `pip`).

## 0. Install the chassis (30 seconds)

```bash
uv tool install kdx-core
kdx --version
```

If you are inside this repository instead:

```bash
make install && .venv/bin/kdx --version
```

## 1. Seed a project (60 seconds)

```bash
kdx init demo_app --path ../demo_app --yes
cd ../demo_app
```

You now have a project that already passes its own checks:

```text
demo_app/
  kdx.yml                     # chassis config (discovered by name)
  .env.example                # KDX_* overrides
  Makefile                    # install / check / lint / typecheck / test
  README.md, AGENTS.md
  docs/AGENTS_GUIDE.md        # the contract, for you and for AI agents
  docs/ARCHITECTURE.md        # how this project is wired
  .agents/skills/             # agent skills: setup, CLI UX, verification
  src/demo_app/
    cli.py                    # thin CLI entry point
    modules/app/              # your first module: __init__.py, module.py, manifest
  tests/test_smoke.py
```

Prove it to yourself:

```bash
uv sync --extra dev                 # the tools the checks need, in the project's own .venv
make check                          # ruff, mypy --strict, pytest
kdx --home . modules list           # discovery found your module
kdx --home . run --once             # boot, one tick, clean stop, exit 0
```

## 2. Boot the daemon and look at it (60 seconds)

In one terminal:

```bash
kdx run --duration 120
```

In another:

```bash
kdx status                 # live report over the control plane
kdx logs -n 20             # the rotating log file, no tail required
kdx logs --rotate          # archive it; the daemon reopens the path
kdx reload                 # the daemon re-reads kdx.yml without restarting
kdx rpc heartbeat status   # run a module command inside the running daemon
kdx doctor                 # config provenance, module states, lock, workers
```

Ctrl-C in the first terminal exits `130`; a `POST /api/v1/shutdown` from the control
plane exits `0`. Both paths run the same stop sequence.

Try a second `kdx run` in the second terminal: it exits `1` and says another daemon owns
the state directory. The first one holds `var/chassis.lock`, so the second never binds a
fallback port and reports a healthy state nobody asked for. `kdx --remote heartbeat
status` from that same second terminal works: it delegates to the daemon instead of
booting a chassis of its own.

## 3. Write your own module (90 seconds)

One small module, from the first command to the screen: tickets that wait for a person.
Scaffold it inside the project:

```bash
kdx modules create tickets --path src/demo_app/modules --title "Tickets that wait for a person"
```

Three files and a test, no stubs:

```text
src/demo_app/modules/tickets/
  kdx_module.toml   # [module] name, description, version, entrypoint = "module.MODULE"
  module.py         # class TicketsModule(Module): ... ; MODULE = TicketsModule()
  __init__.py       # re-export MODULE and the class
tests/test_tickets.py
```

`module.py` already holds the minimum contract: `name`, `description`, `version`,
`init(context)`, `register_cli(surface)`, `start()`, `stop()`, and a `ping` command. Everything
else is yours. Read configuration through the scoped view (`self.config.get_str("greeting",
"alive")` means `modules.tickets.greeting`), log through `self.logger`, and talk to other
modules only through `self.bus`.

Give the module some data to show. Add this to `module.py`: the import and the list under the
existing imports, the two methods inside `TicketsModule`:

```python
from kdx_core.kernel.ipc import IpcRequest, IpcRoute

WAITING = [
    {"id": 1, "title": "Printer is out of paper", "state": "new"},
    {"id": 2, "title": "Badge does not open the door", "state": "new"},
    {"id": 3, "title": "Wi-Fi drops in room 4", "state": "answered"},
]


class TicketsModule(Module):
    ...

    def ipc_routes(self) -> tuple[IpcRoute, ...]:
        """Answer GET /api/v1/tickets/open: what the console's card and table show."""
        return (
            IpcRoute(
                path="/api/v1/tickets/open",
                handler=self._open_route,
                module=self.name,
                summary="the tickets that wait for a person",
            ),
        )

    def _open_route(self, request: IpcRequest) -> dict[str, Any]:
        return {"count": len(WAITING), "tickets": WAITING}
```

Give it a screen while you are here - data, not HTML. Add to `kdx_module.toml`:

```toml
[ui]
title = "Tickets"
icon = "task"
help = "Tickets that wait for a person."

[[ui.cards]]                 # a tile on Home; a click opens the panel below
id = "open"
label = "Open tickets"
source = "/api/v1/tickets/open"   # the route above
path = "count"
kind = "number"
opens = "open"

[[ui.panels]]
id = "open"
type = "table"
title = "Open tickets"
source = "/api/v1/tickets/open"
path = "tickets"
columns = [
  "title",
  { key = "state", kind = "chip", states = { new = "waiting", answered = "ok" } },
]
terminal = "kdx tickets ping --json"   # shown under the panel
```

`kdx ui` now shows a Tickets area with an icon, the card on Home, and the table with a chip
(a word and an icon, not only a colour) for each state. `kdx ui manifest` lists any mistake with
its fix (a typo such as `titel` gets "did you mean 'title'?").

## 4. Prove it (60 seconds)

```bash
kdx --home . modules list            # tickets appears with origin 'external' (a project module)
kdx --home . modules show tickets    # spec + live health
kdx --home . tickets ping            # your CLI command, wired by register_cli
kdx --home . ui manifest             # the Tickets area, its card and its table
kdx --home . config check            # unknown keys and your schema, enforced
kdx --home . run --duration 3        # the module starts and stops cleanly
kdx --home . rpc tickets ping        # the same command inside a running daemon (kdx run)
kdx --home . doctor                  # modules, scheduled tasks, named locks, static mounts
make check                           # still green
```

Every capability past the seven contract members is an optional hook: `workers()` hands a
thread to supervision (a thread that dies moves the module to `failed`), `diagnostics()` adds a
line to `kdx doctor`, `config_schema()` declares the keys the module reads so `kdx config check`
can gate CI, `ipc_routes()` publishes a control-plane path, and `static_dirs()` publishes a
directory. Declare only what the module actually has - the chassis `getattr`s the rest.
Scheduled tasks (`context.schedule`), named locks (`acquire_lock`), `static_dirs()` mounts and
`durable_module_dir` are covered in `docs/AGENTS_GUIDE.md`.

Add a test while you are here: build the smallest chassis root in `tmp_path`, boot a
`Chassis`, and assert on `health()` - not on log text.

## 5. Open the console from your phone (optional)

So far the console (`kdx ui`) opens only on this computer, and it signs you in by itself. To
use it from a phone or another computer at home, three things change.

**Let other devices in.** Run `kdx config set core.ipc.host 0.0.0.0` and start the daemon
again (`kdx run`). The command warns that everyone on your network can now open the console.

**Make the first account.** Open the console from the other device. Because nobody can
administer it yet, the page asks you to create the first account: a name and a password,
typed twice. It also asks for a 6-digit setup code, so a stranger on your network cannot
take the account first. The daemon printed the code when it started; to see it again, run
this on the daemon's computer:

```bash
kdx ui setup-code          # the 6-digit code (the daemon must be running)
kdx ui --no-browser        # every address another device can open
```

From then on, people sign in with their name and password. Tick "Remember me" on a device you
own; without it the browser forgets you when it closes. An admin adds more people in
Settings, Users, or in the terminal with `kdx users add NAME --role operator --password`.
Prefer to do all of this in the terminal? `kdx init NAME --ipc-host 0.0.0.0` asks for the
first account while it makes the project.

**Over the internet, use https.** On plain http the password crosses the network readable,
and the sign-in page warns about it. For a domain such as `https://console.example.com`, put
a reverse proxy with a certificate (Caddy, nginx) in front of the daemon and tell the daemon
about it, or a visitor coming through the proxy looks as if they sat at your computer:

```yaml
core:
  ui:
    public_url: https://console.example.com   # the address people type
  ipc:
    trusted_proxies: ["127.0.0.1"]            # where the proxy runs
    allowed_hosts: [console.example.com]
```

One command writes them: `kdx ui domain console.example.com --proxy 127.0.0.1`.
[SECURITY.md](SECURITY.md) explains each of these.

## 6. Where to go next

- Contract details, manifest reference, verification loop:
  [`docs/AGENTS_GUIDE.md`](AGENTS_GUIDE.md) (mirrored as `llms.txt`).
- Design narrative: [`docs/ARCHITECTURE.md`](ARCHITECTURE.md).
- Every flag: [`docs/CLI_REFERENCE.md`](CLI_REFERENCE.md).
