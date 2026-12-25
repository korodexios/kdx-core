# Changelog

Notable changes to kdx-core (called korodexios-core up to 0.16.0). Versions follow the git tags; the phase
history lives in [docs/ROADMAP.md](docs/ROADMAP.md).

## [Unreleased]

### Fixed

- With `core.async.enabled`, a stop that did not wait for blocking work left the asyncio loop open, and a stop right after
  the start could leave its thread running. The thread now closes its own loop.

## [0.24.0] - 2026-12-25

Statistics of use that belong to the person who runs the application, and a way to write to its author. Both are off
or silent until somebody asks for them.

### Added

- Settings has **Statistics and feedback**. Turned on, it counts per week what was used, how it ended and, if wanted,
  how long it took, and says in sentences what fails, what is slow and which forms are left unfinished. No names, no
  paths, no typed text and no error messages are kept. Turning it off deletes the numbers.
- A person may send finished weeks to the application's author, to their own address, both or neither, and leave out
  whole groups. The exact JSON is shown first and everything ever sent stays readable.
- **Write an idea or a problem**: to the application's author, or to kdx-core as a prefilled GitHub issue that the
  person confirms there. One line in Help points to it and can be hidden.
- `kdx insights show | steps | on | share | log | send | off`. The level `debug` records single steps for a limited time,
  on this machine only.
- Modules declare events in `[events.NAME]` and count them with `scope.count()`; pages use `count()` and `timed()` of
  `client.js` or of the Vue and React templates.
- `modules.insights_receiver.accept` lets your own server take what installations of your application send; the area
  **Received** and `kdx received` show it.

### For existing projects

- Nothing to change: `uv lock --upgrade-package kdx-core && uv sync`, then restart the daemon. A project that caps the
  version writes `kdx-core>=0.24.0,<0.25`.
- Two built-in modules are new, `insights` and `insights_receiver`. A module of yours with one of these names needs
  another one.
- To receive messages from your users, set `modules.insights.app` with `author_address` or `issues`; see section 8.3 of
  the agents guide.

## [0.23.1] - 2026-12-25

A security fix; update when other machines can reach the daemon.

### Security

- One request with a very long address could keep the daemon busy for about half a minute, without signing in. Masking
  secrets for the request log took quadratic time. It now takes the same few milliseconds as any other request, and
  masks the same things.
- A line break in a header value that a module hands on is removed, so it can never begin another header.

### For existing projects

- Nothing to change: `uv lock --upgrade-package kdx-core && uv sync`, then restart the daemon.

## [0.23.0] - 2026-12-25

What a person sees after a click says what happened: words for each result, links between items, a task that stops
when asked, settings with names, and one command for a domain.

### Added

- A command's declared `outcome_codes` end its job as `done`, with the name of the result in `outcome`. The `done` of
  a `reader` action may be a table with words for each of them (`done = { SUCCESS = "Sealed.", WAITS = "It waits for
  a second person." }`). `run()` of `client.js` returns `outcome` too.
- Links between items: `document(text, links={"seal.md": "area/panel/item"})` of `kdx_core.kernel.ui_reader` makes a
  link in a text open that item in the console; `[[Name]]` and `[[Name|label]]` work the same way.
- `kdx queue cancel` asks a running task to stop. The handler asks `task.cancel_requested()` between two
  pieces of work and returns; the list says "stopping" meanwhile. A handler that never asks runs to its end.
- `kdx ui domain NAME [--proxy ADDRESS] [--http]` lets people reach the daemon by a name. It adds to
  `core.ipc.allowed_hosts` and `core.ipc.trusted_proxies`, sets `core.ui.public_url`, and drops nothing already listed.
- A browser that opens the daemon by a name it does not know gets a page in the reader's language with that command.
  Programs still get JSON.
- `core.ipc.allowed_hosts`, `core.ipc.trusted_proxies` and `core.ui.public_url` apply without a restart, and
  `kdx config set` says so.
- `ConfigField(label=...)`: the name of a setting, shown instead of its key. Labels and descriptions of settings are
  translated; `kdx locale extract` collects them, and the core's own are in all six languages.
- `config_schema()` may declare settings from the rows a module stores: it is asked again whenever settings are listed
  or edited. `scope.save_settings({...})` lets a module change its own settings with the checks, sealing, audit and
  reload of `kdx config set`.
- `file(path)` in `client.js`: a picture or a PDF behind the sign-in, as `{ blob, name }`.
- `kinds` in a table's `detail` take `time` and `code`.
- The `react` and `vue` templates show the words of the project's modules in the reader's language, and the app's own
  from `src/locales/<language>/app.json`, on the sign-in page too.
- `kdx doctor` says when automatic backups are set but no scheduler runs here to make them.

### Fixed

- "Details" of a table row scroll into view; under a long table nothing seemed to happen.
- A second screen on Home is called "Summary" when the project's own is already called "Overview".
- A refused action of a `reader` shows the reason, not the first line of the output.
- `kdx locale extract` collects the `ask` and `done` words of `reader` actions.
- Backup folders written as relative paths start at the project, wherever the command runs. The first automatic backup
  counts from the newest copy, so a daemon that restarts often still makes one.
- The guide a new project gets no longer links to one version of the documentation; `kdx guide` prints the installed
  one.
- The console names its icon, so a browser no longer asks for a missing `/favicon.ico`.
- The documentation says that a list in `core.ipc.allowed_hosts` must name the IP addresses people use as well. It
  said that addresses always work.

### For existing projects

- Raise the cap: `kdx-core>=0.23.0,<0.24`.
- `JobQueue.cancel()` returns `"cancelled"`, `"stopping"` or `""` instead of True or False. `if queue.cancel(id)` works
  as before; a comparison with `True` does not.
- A job that ended with a declared outcome code is `done` now, not `failed`. A program that looked for `failed` reads
  `outcome`.
- The backup settings `source` and `dest`, when relative, are read against the project folder. If your daemon
  started somewhere else on purpose, write the full path.
- The error of a refused `Host` names `kdx ui domain`; a script that searched it for `kdx config set` needs the new
  text.
- `from kdx_core.said import said` is the import of the function; `from kdx_core import said` gives the module.
- An app made with `--ui react` or `--ui vue` keeps its own copy of the template. For the words of the modules take
  `web/src/kdx/` and `web/src/state.*` from a fresh `kdx init`, and call `learn(manifest)` where the app loads it.

## [0.22.0] - 2026-12-23

Screens a project only declares: Home that says what needs a person, an overview, a reader, pages in a structure,
a search, a running job.

### Added

- The panel type `pages`: a handbook or a wiki as pages under pages. The list folds, the path stands above the
  text, previous and next below it. `kdx_core.kernel.ui_pages` builds and checks the answer of its route.
- The panel type `search`: one field, results while a person writes, with the matching passage and the words
  marked. `kdx_core.kernel.ui_search.find_in` looks in the texts of a module; case and accents do not matter.
- Both are in the console and in the `react` and `vue` templates, on a phone as two screens with a way back.
- `document(text, title=...)` names a text opened by its address; `kdxMarkdown.draw(text, title)` and `markdown(text,
  title)` of `client.js` leave out a first heading that repeats the title.
- `scripts/pages_check.py` and `scripts/search_check.py` go through both screens in a browser.
- Home, in the console and in the `react` and `vue` templates, says first what needs a person: modules, checks and
  scheduled tasks that failed, cards that wait or could not be read, worst first and one click from their screen, or
  "Nothing needs you".
- The panel type `overview`: one sentence about the state, bars whose length is the real size, the latest events.
  `kdx_core.kernel.ui_overview` builds and checks the answer of its route.
- `core.ui.console_home: area/panel` puts a screen of the project first on Home. It applies without a restart;
  `kdx doctor` and the page name a panel that does not exist.
- `kdx guide` prints the core's whole contract (`docs/AGENTS_GUIDE.md`) as the installed version has it, and
  `kdx guide cli` the command reference, both without a network: `--contents` lists the sections, `--section 8` (or
  words of the heading) prints one, `--search TEXT` the lines with TEXT, with their numbers, below their sections. The
  wheel carries both files. Over MCP they are the resources `kdx://core/guide` and `kdx://core/cli`.
- Panel type `reader`: a list beside the whole text of the chosen item, with its answers in a bar that stays in
  sight. On a phone the list and the text are two screens. The open item is in the address, `J` and `K` move
  through the list, and an answer offers the next item. A module answers with `item()`, `items_payload()` and
  `document()` from `kdx_core.kernel.ui_reader`.
- Panel type `run` for work somebody waits for: a sentence, a bar, the steps in words, the log folded. Cancel asks
  first and says what stays; a failed step stays open with its reason and can be tried again from there.
  `kdx_core.kernel.ui_run` builds and checks the answer of its route. The console and the `react` and `vue`
  templates draw both types.
- A click on a table's column header sorts by it, up, down and back; on a phone a list above the cards does the
  same. A column of the kind `bar` draws a number with its length beside the others, `dots` a list of single runs
  on one scale.
- `kinds = { body = "markdown" }` in a table's `detail` draws the field as Markdown. HTML in a text stays text, no
  picture is loaded and only `http(s)` links work.
- `GET /api/v1/ui/client.js`: an ES module for a page without a build, with sign-in, the embed handshake, routes,
  commands and Markdown. `GET /api/v1/ui/markdown.js` is the Markdown part alone.
- `kdx ui pair`: a QR code in the terminal that signs a phone in once, within 60 seconds.
- Module `updates`: says when a newer version of the application exists. Set `modules.updates.source` to a GitHub
  repository or an address; without it nothing is asked. `kdx doctor`, an area of the console and the event
  `updates.available` tell; `modules.updates.command` adds an **Update now** button. The core itself downloads and
  replaces nothing.
- `kdx users grant NAME status|logs|metrics|config` and `kdx users revoke`: one right to read beside the role, for
  the console's routes and the matching MCP tools. It never allows a change, does not raise the role, and the path
  limits of a token still hold.
- `kdx secrets move OLD NEW`: a sealed secret follows its setting to a new name, without being shown or typed
  again. `kdx secrets rekey`: the vault opens again after the project's folder was renamed; the old key file stays
  for older copies of the vault.
- `kdx doctor` notes (`page-not-served`) a `web/index.html` of the project that no module serves.

- The `react` and `vue` templates draw what the console draws: bubbles on the areas and screens, tables with
  `status` (coloured chips, the View menu, kept in `layout.views` for both), row buttons with `when`, `confirm`,
  `secret` and `form = true`, the `detail` of a row, ids and hashes under "Technical details", and status colours in
  Settings. The Users screen therefore works in the app for an admin.
- Forms of the templates draw `kind = "textarea"`, a field's `label` and `hidden`, and name a required field that is
  empty. `web/src/kdx/testing.ts` is a made-up daemon for the tests of a project's own screens.

- Counted sentences have the forms of their language: `ntr("{count} file copied", "{count} files copied", n)` in a
  command, `context.translate_plural(...)` elsewhere. `kdx locale extract`, `add`, `todo`, `apply` and `check` know
  them; `todo --json` gives `plural` and `forms`, and `apply` takes a list of that many texts.
- `said("{path} is a file", path=path)` (`kdx_core.said`) marks the text of an error: English for logs, `--json` and
  stderr, in the reader's language when `write_error(exc)` prints it on stdout.
- A resource of the MCP server names the role it is for (`McpResource(..., role="operator")`, default `viewer`). A
  caller below it is neither offered the document nor given it.
- `run_process(..., end_whole_group=True)` (also `run`, `run_json`) ends what a finished child left running. The
  default is as before. A child that started a session of its own is out of reach.
- `kdx doctor` names words nobody reads: an unknown key in the `[module]` table of a manifest, a method
  `core.ui.sign_in` does not know, a `core.locale` nobody translated.

### Changed

- Home folds cards with 0 or no value and the program's own numbers, and has no table of modules any more; it is in
  System. It reads its numbers again every 30 s.
- The guide, `AGENTS.md` and playbook that `kdx init` writes name `kdx guide` and the address of the guide at the
  version's tag, where they named "the upstream docs" without an address. An existing project gets the playbook with
  `kdx docs update`; its own `docs/AGENTS_GUIDE.md` is named as different and replaced only after a yes.
- `guide` is a reserved command name: a module of that name must be renamed.
- On a phone the tables of the templates are cards, one per row, as in the console.
- `FormPanel`, `TablePanel` and `KeyValuePanel` of the `react` template moved from `panels.tsx` to files of their own
  (`form.tsx`, `table.tsx`, `technical.tsx`; the cells are in `cells.tsx`). An existing project keeps its own copy.
- The settings screen lists what you changed, old value and new, before anything is saved, and says what needs a
  restart. "Discard changes" takes it back.
- `updates` is a command and a module of the core. A project with a command of that name has to rename its own
  (`kdx doctor` lists it under `cli-collision`).
- In the `react` and `vue` templates a link to a screen no longer opens the side list over it on a phone.

- The internal wiki (`kdx://wiki/internal` and its schema) asks for `operator` over MCP.
- What `init`, `module new`, `config set` and `backup restore` answer to a mistake is translated, and counts no longer
  read "1 file(s)".
- The release and PyPI get the files the package job built and checked; nothing is built twice.

### Fixed

- Cards of the `react` and `vue` templates follow range keys (`states = { ">0" = "waiting" }`), as the console did.
- The `vue` template loaded a table again after every saved preference; it does so only when its source changes.
- A module whose `config_schema()` returns a plain list of `ConfigField` had its settings dropped without a word.

- The browser's Back button returns to the screen before instead of leaving the console. The same in the `react` and
  `vue` templates.
- Below 900 px (a 1440 px window at 200 % zoom, a small tablet) the side list lies over the page and closes on a pick;
  it used to leave the page a narrow strip.
- The console follows a job on for half a minute when the daemon does not answer; one failed request used to end with
  "lost track of". A closed console tab no longer writes a warning into the log.
- A daemon reached over `https` refuses writes from an `http` page of the same name, and writes a browser marks as
  another site's.
- Commands that start no module (`kdx config show`, `users list`, `--help`) leave no `var/` and `data/` behind, and the
  folders a writing command makes are for their owner only.
- The header of a `.po` file written by `kdx locale` held a real line break inside its quotes, which other gettext
  tools refuse. `kdx locale extract` writes it anew, with the language and its plural rule.
- `kdx backup plan` printed the hint of an error twice.

### For existing projects

- When `kdx doctor` shows `page-not-served`: move `web/` aside, run `kdx ui add static`, and put your page back into
  the new `web/`.
- An agent with a `viewer` or `contributor` token no longer sees `kdx://wiki/internal`. Give it an `operator` token if
  it should.
- `kdx locale extract` rewrites the header of your `.po` files once. `kdx locale todo --json` may hold an item with
  `forms`: answer it with a list. `parse_po()` returns entries with a plural, which it used to drop.
- A script that reads the English errors of `kdx init` on stdout with another `--locale` sees them translated; use
  `--json` or the exit code.
- `Chassis.create()` alone no longer makes `var/` and `data/`; `initialize()` does. The log file of a one-shot command
  starts with its first warning when the log folder does not exist.
- A page made with `--ui react` or `--ui vue` is a copy and works on. It gets the new screens, tables, Back and the
  patient job by taking `web/src/` (but for your own `overrides`) from a fresh `kdx init`.

## [0.21.1] - 2026-12-23

### Fixed

- Windows: a process that had ended counted as alive while its parent or a supervisor still held a handle of
  it, so the lock of a daemon that was gone could look taken. Its exit code is read now.
- `kdx config set` and the settings page keep the comments and the layout of `kdx.local.yml`: only the
  lines of the changed setting are touched. A file of a rarer shape (one-line tables, `a.b: 1`) is still
  written anew; the command then says that its comments are gone, and `--json` has `comments_lost`.
- `kdx service uninstall` with a name that is not registered says so and changes nothing. It stopped the
  running daemon and reported "removed".
- A control plane that could not open at start (a full disk, a busy port) is tried again every minute.
  The daemon used to run on without one until somebody restarted it.
- A start removes what killed writes left (`*.tmp.PID.TID`, over a day old, writer gone) in the
  project's own folders; among them could be a copy of `users.json`.
- A request body has a deadline of 30 s plus a second for each 64 KiB, answered with `408`. A signed-in
  client that sent a byte now and then could hold a connection for as long as it liked.

## [0.21.0] - 2026-12-23

The data, the look and the console can each be used alone, and a project picks how many menus its
pages have.

### Added

- `core.ui.frame`: `two` menus (default), `one` with the items as chips above the content, `tabs` with
  the areas in a row, or `none` for a wall display. The console and the `react` and `vue` templates
  follow it, without a restart.
- The second menu hides by itself while it would hold one item and returns with the second one.
  `core.ui.side_list: always` keeps it for the project, `kdx ui layout set --side-list always` (or the
  View menu, or Settings) for one person.
- `core.ui.console: false` turns the console page off. Themes, sign-in, preferences, routes and
  commands stay; `kdx ui` and the sign-in links open `core.ui.home`. The templates and the seeded page
  accept a one-time sign-in link themselves.
- Theme tokens `font`, `font-size`, `btn-radius`, `btn-weight`, `btn-border` and `shadow` beside
  `radius`. The console and the templates take every corner, text size and shadow from the theme.
- `GET /api/v1/ui/ui.css`: ready buttons, chips, cards, lists and fields for any page, without a script.
- `bare = true` on an `embed` panel with `height = "fill"`: no title bar above a page that names itself.
- `kdx ui theme check --page` also lists corners, text sizes and fonts written by hand.
- `kdx doctor` warns (`console-frame`) about a `core.ui.frame` or `core.ui.side_list` it does not know.

### Changed

- On a phone the areas are a row above the content instead of a strip of icons on the left, and every
  button in the top bar is at least 40 px high.
- An open console asks for the manifest once a minute, so a module loaded meanwhile shows its screens.

### Fixed

- A stop signal is never lost. When SIGTERM, SIGINT or SIGHUP came in the instant in which the daemon
  began or ended its wait, the handler waited for a lock its own thread held, and the daemon hung until
  a second signal or the service manager killed it.

### For existing projects

- Raise the cap: `kdx-core>=0.21.0,<0.22`.
- An area with one screen has no second menu any more. To keep it: `kdx config set core.ui.side_list
  always`.
- A project made with `--ui react` or `--ui vue` has its own copy of the template. It works as before;
  to get the frames and the sign-in link, take `web/src/kdx/`, `web/src/App.*` and `web/src/styles.css`
  from a fresh `kdx init`.
- `kdx ui theme check --page --json` has a new list, `shapes`, beside `colors`.
- Python code that imported console internals: `STATIC_DIR` moved from `web_console.module` to
  `web_console.front`; `console_url`, `reachable_urls` and `reachable_for` take the page's `path`.

## [0.20.1] - 2026-12-23

Fixes found while five projects moved to the current core.

### Fixed

- `kdx service uninstall` and `install` with the name of another project's service change nothing and
  end with exit 1; the message names that project and the command that removes its service. Before,
  `uninstall --service B` in the folder of project A stopped the daemon of A, removed the service of
  B and reported success, and `install --service B` overwrote it. On Windows the Task Scheduler is
  asked whose task it is.
- `kdx service status` names a systemd unit of the same name in the other scope (`--system` or user)
  that runs this project, also one written by hand. It said "register it with", which led to a
  second service.
- The message domain of a project made by `kdx init` is known to the chassis: titles of a `[ui]` table
  with `i18n = "<package>"` are translated in the console, and `kdx locale extract`, `add`, `todo`,
  `apply` and `tidy` work on the project's catalogue without `--domain`. They ended with exit 2.
- `kdx doctor` warns (`message-domain`) about a `[ui]` table whose `i18n` domain nobody registered.
- The MCP address in the console and in `kdx mcp config` is the one the control plane answers at:
  `https://` with TLS, the bound address instead of `127.0.0.1`, and the certificate to trust.
- `kdx docs check` and `update` cover `docs/AGENTS_GUIDE.md`, which stayed at the version that seeded the
  project. A guide that differs is named without failing the check; `update` shows the difference and
  asks before it replaces the file, and leaves it alone when there is nobody to ask.
- `kdx ui setup-code` and `kdx ui link` in a folder without a daemon say where they looked and name the
  folder and the command of a registered daemon that runs. The sign-in page says that the command
  belongs in the project's folder.

### For existing projects

- Run `kdx docs check`. It names an agent guide from an earlier core; `kdx docs update` in a terminal
  shows what differs.
- `kdx locale check` now includes the project's own catalogues, so it can end with exit 3 where it
  ended with 0: `kdx locale extract`, then `kdx locale todo LANGUAGE`.
- A workaround that writes the project's template with `scan_tree` and `render_pot` can go: `kdx locale
  extract` does it.

## [0.20.0] - 2026-12-23

`kdx-core` is on PyPI: `uv tool install kdx-core`.

### Changed

- `kdx init` writes a dependency on the package from PyPI, no longer on the git tag:
  `kdx-core>=0.20.0,<0.21`. `--chassis-source git` writes the git tag as before. A container of a
  project from PyPI needs no `git` in its build stage.
- `--chassis-source index` stops at the next version that may break a project (`<0.21`). It allowed
  everything up to 1.0, so an update could bring a breaking version unasked.
- `install.sh` and `install.ps1` install the release from PyPI when they do not run from the
  repository, and look for `git` only when `--source` names a git address.

### Security

- The CI step that uploads to PyPI is pinned to a commit of its action, not to a branch that can move.
  The package audit checks the metadata as PyPI does and installs a new project against the built
  wheel before a release.

### For existing projects

Nothing has to change: a pin to a git tag keeps working. To take the core from PyPI, replace the
dependency in `pyproject.toml` with `kdx-core>=0.20.0,<0.21`, delete `allow-direct-references` if
nothing else needs it, and run `uv lock`.

## [0.19.0] - 2026-12-22

A project decides which MCP tools its agents get, and `kdx service` no longer acts on the wrong
service when the name is wrong.

### Added

- `modules.mcp.tools_off: [NAME, ...]` takes single tools away from every agent, over stdio and over
  HTTP: they are neither listed nor callable, whatever the role. `kdx doctor` warns
  (`mcp-tools-off`) about a name that is no tool. It is no permission: a token still reaches the
  command through `/api/v1/rpc`; that is what roles are for.
- `kdx service status` and `kdx service install` name another service that runs the same project.

### Changed

- `kdx service install`, `uninstall` and `status` refuse `--name` (exit 2) and point to `--service`.
  `--name` is the display name of the console; it was accepted without a word and the command acted
  on the default service.
- `kdx service uninstall` with a name that is not registered, while another service runs this
  project, stops and removes nothing, lists that service with the command that removes it, and ends
  with exit 1. Before, it stopped the running daemon and reported success. With nothing registered
  at all it stays a success.
- The instructions of the MCP server mention `kdx_health`, `wiki_search` and `kdx_proposal_draft`
  only to an agent that gets them.

### Fixed

- `kdx reload` did not see a settings file written after the daemon had started (a first
  `kdx.local.yml`, `.env` or `kdx.yml`), yet reported success: a limit set there was not in force.

### For existing projects

1. A script that calls `kdx service ... --name NAME` needs `--service NAME`.
2. Since 0.12.0 an agent with the contributor role gets `kdx_proposal_draft`, which writes a note
   into the data folder of the daemon's user. A project that does not want it sets
   `modules.mcp.tools_off: [kdx_proposal_draft]`; a setting of `core.proposals.dir` made only to
   block the tool can go. Restart the daemon and the agents.

## [0.18.0] - 2026-12-22

The whole core was reviewed: access, data and secrets, running, commands, the console and the
project pages, and quality. This version fixes what the review found. Read "For existing projects":
a few answers and exit codes tell the truth now where they did not.

### Security

- **A new project committed the keys that sign people in.** The `.gitignore` of `kdx init` left out
  `data/session.key` and `data/owner.key`; with them anyone can sign in as the owner. New projects
  ignore them, and `kdx doctor` reports `secrets-in-git` in an old one. See below what to do.
- What a rotated-out token opened (a console session, a WebSocket, an event feed) ends with its
  grace. A new password ends open sockets and feeds too. A one-time sign-in code dies with the
  credentials it was made with, and with the admin who made it for somebody else. A new account does
  not inherit the jobs and preferences of a removed one of the same name.
- `kdx wiki new --lang` and `kdx wiki show --lang` take a language, not a path: an operator could
  write new `.md` files outside the project.
- Behind a proxy of `core.ipc.trusted_proxies` wrong tokens slow down the visitor who sent them, not
  everybody.
- **Signing out of the console** left the last person's tables and events in the page for the next
  one. The page loads anew now; an open page of an ended session asks to sign in by itself.
- The Vue and React pages showed a command's secret arguments in clear text and saved them in the
  preferences. They are masked, sent in the request body only and never saved.
- A syntax error in a configuration file no longer quotes the line, which could hold a secret, in
  the log. More names count as secrets (`secrets`, `pwd`, `jwt`, `smtp_pass` ...), and more of a URL
  is masked.
- Child processes no longer get the daemon's secrets under a project's own `KDX_` prefix or aliases
  either. Control codes in the audit log are spelled out. Unsealed secrets are written to an
  owner-only file. `kdx config set KEY --stdin` takes a secret without showing it to other users.
- A very long command of a signed-in viewer, though refused, could keep the daemon busy for minutes
  while it was masked for the audit log.
- JSON answers carry `Cache-Control: no-store`.

### Fixed: backups

- A SQLite database that was written to during a backup could be corrupt in the copy. It is copied
  as one consistent moment now, the queue too.
- A backup with failed files said `[✓]` and ended with `0`, and retention could then delete the last
  good copy. It ends with `1`, replaces and removes no finished copy, and the newest finished one
  always stays; where none finished, the newest and the fullest unfinished ones do.
- `kdx backup run --exclude X` adds to the configured excludes; it replaced them, so the live token
  and the TLS key went into the copy.
- A lock file is not copied. On Windows nobody can read one that is held, so a backup of `var/`
  would have failed there.
- `kdx reset --apply` leaves the folder of the backups alone. A named pipe no longer hangs an
  encrypted backup. Encrypted copies keep the mode and the time of a file. A project's own `*.age`
  file can be restored. Two first backups at once agree on one key, and a `.backup.pub` that is
  missing or belongs to another key is made from the key.

### Fixed: running

- Settings and secrets changed at the same moment by two processes are both kept; a vault whose key
  is missing refuses new secrets instead of losing the old ones, and the daemon says so when it
  starts.
- A finished queue task whose ending could not be written stayed `running` and ran again at each
  start. The ending is written later. `NaN`, huge numbers and wrong types in a task answer `400`.
- One bad part no longer takes the rest along: a webhook target that does not speak HTTP or has an
  impossible port, a module or handler that calls `sys.exit()` or is cancelled by asyncio, a client
  that stops reading (on Windows its thread stayed), an idle connection during a stop, a damaged
  side file, a deeply nested configuration file.
- A calendar rule whose next day is far away (`fri 13`) no longer runs on every tick, and a slot
  keeps its hour after a suspend or a corrected clock; one that was jumped over runs at once.
- A second SIGHUP during a reload is served. `core.reload.sighup: false` works. Of two daemons on
  one project the one that stops leaves the other its `var/chassis.ipc`. `kdx doctor` reports a
  damaged queue file.

### Fixed: commands

- With `--json` stdout holds one JSON document, for refusals too. `kdx doctor --json` has the exit
  code of `kdx doctor`. Ctrl+C at a prompt ends the command (`130`); a pipe whose reader left is no
  traceback (`141`).
- `kdx reload --target` and `kdx rpc --target` reach the target. The wizard takes new names and lets
  optional values be empty.
- `kdx module new` and `kdx init` refuse names that would break the project. `kdx locale extract`,
  `add`, `apply` and `tidy` never write into the installed core.
- `install.sh` piped into a shell installs the released core, never a project in the current folder,
  and its dry run no longer says "Installed.".
- Removing or demoting the last admin gives a warning. A project without a name of its own goes by
  its folder's (every one was `kdx`, with one shared folder of proposals).

### Fixed: the console and the project pages

- A table that refreshes keeps a half-filled row form, a running job and a result. The keyboard
  focus stays where it was, and inside an open dialog. A double click runs a command once.
- A stopped daemon is said again (the banner failed with a script error), pictures and sound load on
  a page signed in with a token, a mistyped address opens the start page, colours follow the theme.
- The Vue and React pages say why a command was refused, say "Loading…", show times and sizes in
  words and have "Sign out".
- Two windows of one person keep each other's pins, own buttons and status colours. An open page
  follows a changed role. A screen reader hears how a command ended.

### Added

- `scripts/console_state_check.py` checks the above in a real browser. The command reference lists
  every command, flag and core setting, and a test keeps it so.

### Changed

- At a stop the control plane gets half of `core.lifecycle.stop_timeout`, so that the modules have
  the other half: a request that needs longer than 2.5 seconds then is cut (raise the setting to
  wait).
- A module whose `depends_on` names an unknown or failed module, or a cycle, is not started.
- Dependencies start at versions without known advisories: `cryptography>=50`, `pytest>=9.0.3`.
- `is_secret_key` and `mask_url_credentials` moved from `kdx_core.config.layered` to
  `kdx_core.config.secret_names` and `kdx_core.config.url_secrets`; `from kdx_core import
  is_secret_key` stays.
- A cooldown of a limiter lasts at most 3650 days, the grace of a rotated token 365.

### For existing projects

1. Run `kdx doctor`. If it reports `secrets-in-git`, add these lines to `.gitignore`: `data/*.key`,
   `data/users.*`, `data/audit.jsonl*`, `data/jobs/`, `data/limiters/`, `data/db/`, `data/ui/`,
   `data/txn/`. If the files were ever committed, take them out and commit:

   ```sh
   git rm --cached --ignore-unmatch data/session.key data/owner.key data/users.json data/users.seen.json
   ```

   Then delete the two `.key` files, restart the daemon (everybody signs in again) and give each
   user a new token (`kdx users rotate NAME --now`) and a new password (`kdx users passwd NAME`).
   The old commits still hold the keys; they are worthless then.
2. Scripts: `kdx backup run` ends with `1` when a file could not be copied, `kdx doctor --json` with
   `1` when it found an error, and refusals with `--json` are JSON on stdout, over `--remote` too.
   An option must be written in full.
3. A module that is `failed` after the update: `kdx doctor` names the dependency to add or remove.
4. Proposals from a project without `core.project.name` or `core.name` lie in
   `<user data>/kdx/proposals/kdx/` (`.../korodexios/` when it came from 0.16.0); new ones go to
   `<user data>/kdx/proposals/<folder>/`. Move yours, or set `core.project.name`.
5. A page made by `kdx init --ui vue|react` is the project's own code: take over `web/src/kdx/`,
   `FormPanel`, `ActionButton`, `TablePanel` and the sign-in page (`panels.tsx`, `App.tsx`) from a
   freshly seeded project, or a secret field stays visible there.

## [0.17.0] - 2026-12-22

The core is called `kdx-core`, everywhere. There are no old names left, so
every project on it has to follow the steps below when it moves to this version.

### Changed

| Before | Now |
| --- | --- |
| distribution `korodexios-core` | `kdx-core` |
| `import korodexios_core`, `python -m korodexios_core` | `import kdx_core`, `python -m kdx_core` |
| commands `kdx` and `korodexios` | `kdx` |
| `KorodexiosError`, `KorodexiosLogger` | `KdxError`, `KdxLogger` |
| `korodexios.yml`, `.yaml`, `.json`, `korodexios.local.*`, `.korodexios-root` | `kdx.yml`, `.yaml`, `.json`, `kdx.local.*`, `.kdx-root` |
| environment `KORODEXIOS_*` | `KDX_*` |
| service `korodexios-<project>`, or `korodexios` for a project without a name | `kdx-<project>` (a project already called `kdx-...` keeps its name); without a name the folder's, so two projects never share one |
| Windows task folder `\\Korodexios`, macOS label `dev.korodexios.<name>` | `\\kdx`, `local.kdx.<name>` |
| translation domains `korodexios`, `korodexios-web` | `kdx`, `kdx-web` |
| proposals in `<user data>/korodexios/proposals/` | `<user data>/kdx/proposals/` |
| `core.name` when a project sets none, the MCP server's name, `Server:` header: `korodexios` | `kdx` |
| repository `korodexios/korodexios-core` | `korodexios/kdx-core` |

### Added

- CI can publish a tag to PyPI through trusted publishing. It is off until the repository variable
  `PUBLISH_TO_PYPI` is `true`.

### Fixed

- `kdx logs -f` no longer misses a line written at the moment it starts.

### Migration

1. Before the update, while the old version is still installed, remove the service by its present
   name: `kdx service uninstall --service NAME`. Otherwise two services run one project.
2. Uninstall the old distribution first, then install the new one:
   `uv pip uninstall korodexios-core`, then in `pyproject.toml`
   `kdx-core @ git+https://github.com/korodexios/kdx-core.git@v0.17.0` and `uv sync` (the tags up
   to `v0.16.0` hold the old name). In the
   other order the uninstall takes the new `kdx` command with it.
3. In your code, tests, `pyproject.toml`, `Makefile`, CI and Dockerfile replace `korodexios_core` with
   `kdx_core`, `korodexios-core` with `kdx-core`, `KorodexiosError` with `KdxError` and
   `KorodexiosLogger` with `KdxLogger`; `i18n = "korodexios"` in a manifest becomes `"kdx"`. Then
   `kdx docs update` writes the seeded documents anew, or `make check` calls them out of date.
4. Rename `korodexios.yml` and `KORODEXIOS_*` variables when you use them: they are not read any
   more, and nothing warns about them.
5. `kdx service install`, then `kdx doctor`. Accounts, sessions, sealed secrets, backups and
   everything in `data/` and `var/` stay as they are: no stored name changed. Proposals written before
   lie in `<user data>/korodexios/proposals/`; move the folder to `<user data>/kdx/proposals/`.

## [0.16.0] - 2026-12-22

The console can be for admins only, and a project's own page for the people who use it.

### Added

- **Who may read the console.** `core.ui.console_role` (`viewer` by default, so nothing changes
  by itself) is the least role that reads the status, the job list, the metrics, the logs, the
  configuration, the manifest and every other route of a chassis module. The server refuses the
  rest: over HTTP, rpc, the WebSocket and MCP, and the event feeds then carry only what the
  project's modules publish. `/ui/` says "This console is for admins" and links to the
  application. `GET /api/v1/whoami` says `console` and `home`.
- **A port of its own for the console.** `core.ui.port` and `core.ui.host`. The main port then
  answers `404` to the console for everybody; the role is checked on both ports.
- **`core.ui.home`**: the page `/` leads to. New projects with a page get `/app/`.
- **A token for one module.** `kdx users add NAME --role ROLE --only PATH` (repeatable), or
  `UserStore.add(name, role, paths=[...])`: everything but those paths answers `403`.
- `kdx users list` and the Users screen say what each account opens. `kdx doctor` warns when
  accounts below admin can read a console the network reaches.
- **Themes** `amber` and `amber-light`; `modules.web_console.theme` and `theme_light` set the
  project's own default; `GET /api/v1/ui/theme.css` gives any page the colours without a script
  and before signing in; themes may set `raise`, `love`, `veil` and `radius`;
  `kdx ui theme check --page PATH` lists the colours a page writes by hand.
- **An embedded page can fill the screen**: `height = "fill"`. Every `embed` panel has *Open on
  its own*, a link to the page in a new tab.
- `IpcRoute(..., console=True)` and `IpcStaticMount(..., console=True)` put a route or a mount of
  a project behind the same gate.

### Changed

- The `vue`, `react` and `static` seeds link the theme, show their page inside the console over
  the whole screen, sign people in on a centred card, and say so when a role sees nothing. Until
  the page is built, `/app/` says how to build it.
- Of the 64 feeds (events, WebSocket) a daemon keeps open, 8 are left for admins; everybody else
  shares 56.
- `ui.sign_in` names `web_console` as its source (it was `ui`). Below the console's role nobody
  hears `ui.*` events, also those of a project module named `ui`.
- Over the control plane only an admin without a limit names a backup `--dest` outside the
  configured one, and `wiki ingest` reads nothing from the data folder and no `kdx.yml`: a token
  for rpc could copy the daemon's own secrets to where others read them.
- An unknown path below `/` still answers `404`; `/` itself answers `302` when a home is set (on
  the console's own port it leads to `/ui/`).

### For existing projects

Nothing has to change. To use the new parts:

1. Keep people out of the console: `kdx config set core.ui.console_role admin` and
   `kdx config set core.ui.home /app/`. If your page reads the status, the manifest or the
   metrics, people below the role get `403` there: read your own routes instead. A Prometheus
   scraper needs a token of at least that role (`--only /metrics`).
2. Pair programs on other machines with `--only /api/v1/YOUR_MODULE`; users you already have keep
   what they open today.
3. Follow the theme: `<link rel="stylesheet" href="/api/v1/ui/theme.css">` in your page, then map
   your names once, `--accent: var(--kdx-accent, #f2a950)`. `kdx config set
   modules.web_console.theme amber` makes amber the default. A theme file of yours in `themes/`
   named `amber` or `amber-light` still wins over the built-in one.
4. Show the page over the whole screen: `height = "fill"` in its `embed` panel, and drop any
   script that resized the frame from inside.
5. Do not go back to an older version while you have users made with `--only`: it does not know
   the limit and would open everything their role allows. Remove those users first.

## [0.15.0] - 2026-12-15

`kdx service install` sets how systemd stops the daemon.

### Added

- `kdx service install --kill-mode control-group|process|mixed|none` writes `KillMode=` into the
  systemd unit, system or user. With `process` only the daemon gets SIGTERM, so a short command
  it started and waits on finishes. Without the option nothing is written (systemd's default,
  `control-group`). Refused with exit 2 on Windows and macOS, like the other unit options.

### Fixed

- A unit named by `--after`, `--before` or `--wants` is written once, also one the unit already
  lists: `--after network-online.target` no longer gives
  `After=network-online.target network-online.target`.

## [0.14.0] - 2026-12-15

A daemon that other services need at boot gets a systemd system unit; Czech says "admin".

### Added

- `kdx service install --system` (Linux, root only): a systemd system unit in
  `/etc/systemd/system` that starts at boot with nobody logged in, runs as root and is wanted by
  `multi-user.target`. `kdx service uninstall --system` and `kdx service status --system` work on
  the same unit; `--print` and `status` need no rights. Without `--system` nothing changes.
- `kdx service install --after|--before|--wants UNIT` (repeatable) order the unit against other
  units (`--before pve-guests.service` on a Proxmox host), and `--timeout-stop SECONDS` sets
  `TimeoutStopSec=` [30]. A user unit takes them too. A name systemd would not accept, `--system`
  without root, and any of these on Windows or macOS are refused with exit 2.

### Changed

- Czech: the admin role reads "admin" everywhere ("Admin" as a label), never "správce"; the
  package manager and the service manager keep their English names, as in Slovak. The catalogue
  test covers both languages.

## [0.13.1] - 2026-12-15

Fixes from the 0.13.0 final review: no typed secret in an answer or the audit, whatever way a
command reaches the daemon; times in the person's language; one wrap fixed at 1440 px.

### Changed

- Slovak: the admin role reads "admin" everywhere ("Admin" as a label), never "správca"; the
  package manager and the service manager keep their English names in Slovak. A test guards the
  catalogues.

### Fixed

- A command with a secret or body_only argument (`ui users add`, ...) that is refused or does not
  parse shows no token. This holds over `/api/v1/rpc` (argv, inline command, background, `args` as
  a mapping or as a list, or split between the two, as `kdx --remote` sends it), over the
  WebSocket `rpc` message and over MCP. The answer is a generic message that quotes no token
  (argparse's own text carries values). The echoed command and `audit.jsonl` keep only the
  command's path words and the names of its declared options (`--role`, `--password`); every
  other token becomes the marker, wherever it sits: the value of any option (a harmless one too),
  unknown or mistyped options (`-p`, `--passwrod`), a bare word such as the name, a value that
  looks like an option (`-p --V`), and everything after a literal `--`. In `args` as a mapping
  every other value becomes the marker and only the keys stay (an `argv` list in it follows the
  rule above), so a mistyped key (`pasword`) hides its value too.
- The audit decides this in one place, for every route: only a known success (`ok`, `exit N`,
  `started ID`, `finished exit N`, `status 2xx`) keeps values readable. Every other outcome
  (`refused`, `denied: needs operator`, `failed`, `status 4xx/5xx`, any new wording) gets the
  strict masking, and so does a viewer refused at the route before anything is parsed, also as
  the first caller of a freshly started daemon. A command that ran is audited as before. Commands
  without a secret argument keep their values readable in an error.
- A dotted or slashed word after the first (`ui users.add`, `ui users/add`), or a path word with
  whitespace around it (`" add"` in argv, which the daemon runs as `add`), is read as the secret
  command it names, and any text glued to its end (`ui users.add.NAME`) is a token and is masked.
- Times in tables, cards, the inspector and Details follow the person's page language (a Slovak
  person sees "6. 12. 2025 1:00:00"), not the browser's default.
- At 1440 px with the inspector open a size, a length and a time stay on one line, and the
  long-text box clips between two lines, never through one. A row's buttons wrap inside their
  cell, so none is cut off at that width.

## [0.13.0] - 2026-12-14

The console finished for people (cards on narrow screens, the inspector and forms in words and in
the person's language), a quiet terminal for newcomers, and the sign-in and users loose ends left
from 0.11.0.

### Breaking

- **`core.locale` no longer overrides the person's language in module routes; it is the
  default.** `request_locale()` now answers `?locale=`, then the request's `Accept-Language`
  matched against the module's catalogues (the shell sends the person's page language), then a
  set `core.locale`, then the chassis language. Migration: set the language per person in
  Settings; `core.locale` only sets the default for people who chose nothing.
- **`kdx ui users add|passwd` take no password typed on a command line.** `--password` is now
  sent by the console's Users screen only (a named value in the `/api/v1/rpc` body): help no
  longer lists it, a typed `--password VALUE` (terminal, `kdx --remote`, an argv token over RPC)
  is refused, and both commands refuse to run in a terminal. Migration: in a terminal use
  `kdx users add NAME --role ROLE --password` (asked twice) or `kdx users passwd NAME`, with
  `--password-stdin` in scripts; a client of `/api/v1/rpc` sends `{"argv": ["NAME"],
  "password": "..."}`, as the console does.
- **The submodule `korodexios_core.kernel.request_locale` is now `kernel/page_locale.py`.** It
  shared its name with the function, so importing it first left the package attribute
  `korodexios_core.kernel.request_locale` bound to the module; now it is the function after any
  import order. Migration: import the names from `korodexios_core.kernel`, or from
  `korodexios_core.kernel.page_locale`.
- **`core.ui.public_url` with a query (`?`) or a fragment (`#`) is refused** like any malformed
  value (reported once, read as unset). Migration: give the address alone,
  `https://console.example.com` or `https://example.com/console`.
- **One-shot commands are quiet.** Every `kdx` command that does not start a daemon prints only
  warnings and errors from the logging system on the console; its INFO lines stay in the log
  file and appear with `-v` or `--log-level`. A daemon (`kdx run`, or `kdx ui` starting one in
  the foreground) keeps its console output unchanged. Migration for a script that read those
  INFO lines from stderr: pass `-v`.

### Added

- The console's tables become cards below 900 CSS px (phone and tablet), module tables and the
  built-in ones alike: one card per row, the first column as its title, the other columns under
  their labels, the row's buttons wrapped inside the card, nothing past the viewport. A card is
  focusable and Enter opens the inspector. At 900 px and wider the table is unchanged.
  `K.rows.cardTitle(columns, row)` names the title; rows carry `data-row-key`.
- The inspector and "Details" speak like the table: a `time`, `bytes` or `duration` column shows
  as a date, a size or a length (not `1764547200`), and `prose` is wrapped paragraphs with the
  same "more"/"less" button (the detail's own `kinds`, `text` or `line`, still win for their keys).
- Form fields are headed by words, not flags: a field without `label` shows its argument name
  ("note_text" -> "Note text", `--actor` -> "Actor"), translated with the module's messages and
  then the console's; the flag stays in "Same in a terminal". "Actor is required." names the
  field the same way; the `--json` switch is headed "JSON output". The words of the core's own
  forms (Role, Max attempts, Delay, ...) are in the console's catalogues; a module's own argument
  words belong in its catalogue.
- `kdx users repair [--yes]` rescues a `users.json` that holds unreadable records (the store
  refuses every write to it): it lists the records it keeps and the ones it cannot read with the
  reason, asks (or takes `--yes`; without a terminal it writes nothing without it), keeps the
  original as `users.json.bad-<UTC time>` (owner-only) and writes the readable records in its
  place in one step. An undamaged file is left alone ("nothing to repair", exit 0). A file with
  no readable record at all (empty, cut off, not JSON) is never written, not even with `--yes`:
  it says so, exits 1 and leaves the file as it is.
- `CliArgument(action="body_only")`: a secret the console form sends in the request body. It is
  hidden from `--help`, and a value typed on a command line (terminal, `kdx --remote`, MCP) is
  refused with the argument's help as the hint (in the surface's language).
- `kdx status --host H --port P` (and `--target`) takes the token from this home's discovery file
  when `H` is a loopback address (`127.0.0.1`, `localhost`, `::1`), `P` is that file's port, the
  file's daemon is alive and the file's own host is loopback or all interfaces, so the local
  example needs no `--token`. Any other host or port neither reads nor sends the discovery token
  and still needs `--token`. `--host ::1` works (the address is bracketed).
- A `choices_from` field without `text` is reported by the manifest (the field is kept and the
  option text falls back to the value). Since 0.12.0 `label` is the caption, no longer the option
  text; migration: add `text = <column>`.
- Refused sign-in, setup and password-change attempts (`429`) are in the audit log
  (`too many wrong tries`), not one line per request: per route the first refusal is written at
  once, the rest of its minute as one summary with `detail` `{"refused": N, "by": [{"user",
  "address", "refused"}], "others": N}` (at most 10 pairs named). The summary is written by the
  next attempt after the minute, or when the daemon stops, so no refusal is lost and none is put
  under someone else's name.
- A daemon bound to loopback (`core.ipc.host` `127.0.0.1`, `::1` or `localhost`) warns at
  start-up when `core.ui.public_url` is set (and accepted) and `core.ipc.trusted_proxies` is
  empty (every visitor would share the proxy's address and one sign-in throttle), with the fix
  `kdx config set core.ipc.trusted_proxies 127.0.0.1`.

### Changed

- `translate()` reads a module catalogue again when its file changed (modification time and
  size; no restart); the page's header lookup is the kernel's `accept_language()`, one
  implementation. `docs/TRANSLATING.md` and the AGENTS_GUIDE say how a module route treats
  `Accept-Language` outside the shell.
- `state.inspected` is `{ area, module, panelId, key }`, so two areas with a panel of the same id
  do not disturb each other's inspector.
- Password inputs in the console accept the server's 1024 characters (was 256).
- Saved form values and pinned defaults drop every field whose name looks like a secret
  (`is_secret_key`: `password`, `token`, `api_key` ...), also in a preferences file written by an
  older shell, which is cleaned when it is read.
- TUTORIAL part 3 is one module from the first command to the screen: `kdx modules create
  tickets`, a route, a card and a table; part 4 proves the same module (no more `sampler`,
  `greeter` and `metrics` mixed together). Its commands pass `scripts/cli-walkthrough.sh`. It
  points to the AGENTS_GUIDE for scheduled tasks, locks, static mounts and the durable module
  directory.
- The `static` template page (`web/`) says "Sign in to the console first" with a link to the
  console when the daemon answers 401, instead of "chassis: answered HTTP 401".
- The Vue and React sign-in is headed "Welcome" while it makes the first account (as the console
  is); the Area type of the templates and `declaredAreas()` carry `counts`; the templates'
  `state-done` uses the console's grey (`--state-done`) instead of the line colour.
- The first-run tour bubble on a phone sits below the "Your modules" heading instead of covering
  it. `scripts/ui_check.py --only tour` runs that check alone.
- `docs/SECURITY.md` and the `owner_secret` / `session_keys` docstrings say what protects
  `data/owner.key` and `data/session.key`: they are plain owner-only (0600) files, not sealed.
- cs, de, es, fr and pl entries added since 0.11.1 read again against the English: one word for
  the same thing within a catalogue, command descriptions in the catalogue's form (de, fr),
  French straight apostrophes, a few awkward or wrong phrasings; the Slovak `kdx users repair`
  messages say "správca" throughout.

### Fixed

- A person whose token was switched off for idleness got a cookie at sign-in and was sent back to
  the sign-in page by the next request, with no reason. The sign-in now answers `403` with the
  reason ("switched off after too many days without use") and the hint `kdx users enable NAME`
  (after the right password only), and audits it.
- The sign-in limiter forgets names and addresses whose quiet hour has passed at the next
  attempt instead of keeping them until the table is full; a right password no longer moves an
  address out of the order of the last failure.
- An argument list sent over the control plane that does not parse no longer shows a secret
  typed after a shortened flag (`--pass VALUE`, `--pass=VALUE` for `--password`),
  neither in the error answer nor in `data/audit.jsonl`; the control plane's answer to `rpc`
  repeats the command with secret values masked.
- A click on a row's action button (or "Details") no longer makes that row the inspected row:
  with row A inspected, "Resolve" on row B leaves A (showing its new state) in the inspector.
- `docs/CLI_REFERENCE.md`: two over-long lines re-wrapped.

## [0.12.0] - 2026-12-11

The web console is made for people who work a queue: they see only the buttons that apply,
read labels and words in their own language, fill forms that ask only what a person must
answer, and see at once that their action worked. Core proposals no longer live in a project.

### Added

- **The console after a person acts.** When a command started from the console finishes, the
  area bubbles are counted again at once (success or failure), and a live event of a panel in an
  area with `counts` triggers one debounced count. When a table reloads, the inspector follows the
  row with the same key (its first column) or closes when the row is gone; an inspector of another
  panel is left alone.
- **Row actions only where they apply.** A row action takes `when = { status = ["open", "stale"] }`:
  the button is drawn only on rows whose column value (as text) is in the list; a row without the
  column gets no button. The actions cell is always drawn, so columns keep their place. A `when` of
  another shape is reported and dropped; a misspelt row-action key gets a "did you mean" hint.
- **Forms for people.** `[ui.panels.fields.<argument>]` and a row action's own `fields` take
  `hidden = true`, `label = "Why"` (translated with the module's i18n domain) and
  `kind = "textarea"`. Hidden arguments, the arguments the row filled and `--json` (unless
  `hidden = false`) fold under "Technical details"; a required argument left empty is named, the fold
  opens and the field gets focus. "Same in a terminal" still shows every flag.
- **Card and chip colour by range.** `states = { "0" = "done", ">0" = "waiting" }` on a Home card or
  a chip column: a key with `>`, `>=`, `<` or `<=` and a number colours numbers by range (the exact
  key first, then the first range that holds; "n/a", "", null and "12 GB" stay uncoloured). A card
  now shows the state's word and icon, not only a colour.
- **Problems tile says what, Diagnostics says where.** The Problems tile on Home names up to three
  of the worst checks as "module · name"; each check in Diagnostics whose module has an area gets an
  "Open {area}" button.
- **Tables for people.** The inspector names a field by its column label (`Opened`, not `opened_at`);
  new cell kind `prose` (wrapped human text, paragraphs kept, six lines with a keyboard-reachable
  "more"/"less") and column kind `open` with `opens = "panel"` or `"module:panel"` (a cell that jumps
  to a panel; an own-module panel that does not exist is reported, an unknown other module draws text).
- **Module words in the page language.** With an `i18n` domain a module's manifest entry carries
  `messages` (its catalogue for the page language); chip values, the keys of a details view and the
  help of a command argument in that module's forms read from it first. Module routes get
  `request_locale(context, request, domain)` (`?locale=`, a set `core.locale`, `Accept-Language`
  matched against the domain's locales, the chassis language) and `translate(message, domain,
  locale, context)` from `korodexios_core.kernel`; the shell sends the page language as
  `Accept-Language` on every call.

### Changed

- **Breaking:** core proposals never live in a project. `kdx proposal` and the MCP tool
  `kdx_proposal_draft` write to the user's data folder,
  `~/.local/share/korodexios/proposals/<project>/` (`$XDG_DATA_HOME` respected; Windows
  `%LOCALAPPDATA%\korodexios\proposals\<project>`, macOS
  `~/Library/Application Support/korodexios/proposals/<project>`), or to the new config key
  `core.proposals.dir` (a relative value is read against the project root). A folder inside the
  project, also through a symlink, is refused with exit code 3 and nothing is written.
  `docs/core-proposals/` is gone from code, docs and templates; the template and guides say a
  proposal is handed to the owner, never committed. `kdx_proposal_draft` now needs only the
  contributor role. Migration: move `docs/core-proposals/*` to the default folder above (or set
  `core.proposals.dir` to a folder outside the project and move them there), then delete
  `docs/core-proposals/`.
- **Breaking:** in a form field fed by `choices_from`, the key naming the column that gives each
  option's text is now `text` (was `label`); `label` always means the text a person reads next to
  the field. Migration: rename `label` to `text` in every field that has `choices_from`.
- A panel's `status.map` reports a range key (`">0"`) instead of keeping it; ranges work on cards
  and chip columns.

## [0.11.1] - 2026-12-10

### Fixed

- The daemon starts at once when it listens on every address (`0.0.0.0`): binding no longer
  waits on a reverse name lookup, which took over 30 s on macOS.
- The sign-in attack tests say why their daemon did not start (exit code and its output).
- The sign-in attack tests skip with a clear reason when the loopback alias they send from
  is missing, instead of sharing 127.0.0.1; macOS CI adds those aliases.
- A file-privacy test counts only its own files, so a leftover thread cannot fail it.

## [0.11.0] - 2026-12-10

People sign in to the console with a name and a password, the first account is made in the
browser, and every project shows what needs a person with the same six status words.

### Added

- **Password sign-in.** The console's sign-in page takes a name and a password, with
  "Remember me" (without it the session ends when the browser closes). Passwords are stored
  as scrypt hashes; a wrong name and a wrong password answer alike; after five wrong tries
  each further one makes the name and the address wait (30 s, doubling, at most 15 minutes,
  forgotten after a quiet hour). `kdx users add NAME --password` (asked twice) or
  `--password-stdin`, and `kdx users passwd NAME` set a password; a new password ends the
  person's other sessions. Everyone changes their own password in Settings. Routes:
  `GET /api/v1/ui/sign-in`, `POST /api/v1/ui/password-login`, `POST /api/v1/ui/password`.
- **The first account in the browser.** While no admin exists the sign-in page offers to make
  one (a name and a password typed twice, `POST /api/v1/ui/setup`). From another device it
  also asks for the 6-digit setup code the daemon prints at start; `kdx ui setup-code` prints
  it again on the daemon's machine. The code stops working once an admin exists.
- `kdx init --ipc-host HOST`: an interactive `kdx init` asks who may open the console (this
  computer, or devices on the network). A network address prints a warning and offers to make
  the first admin in the terminal; `--admin NAME --password-stdin` does it in a script.
  `kdx config set core.ipc.host` prints the same warning.
- `kdx ui` and `kdx ui link` print every address another device can open (the public
  address first, then this machine's addresses), not only `127.0.0.1`.
- **Users screen** (Settings, Users; admins): add people, set their passwords, change roles,
  remove them. Terminal twin: `kdx ui users add|passwd|role|remove`. A command argument whose
  name is a secret (`password`, `token` ...) is a masked field in the Commands form and is
  sent only in the request body, never in `argv`, the preview, saved values or a Home button.
- **Status bubbles.** A ribbon entry shows a small bubble with a count for each state that
  needs a person (`error`, `waiting`, `warning`, `running`). Each person picks the colour of
  each state, which bubbles they see and whether a bubble shows a number or a dot (Settings,
  Look; `kdx ui look --state-color STATE=#rrggbb --bubbles STATES|none
  --bubble-style number|dot --states-reset`). A colour must reach 3:1 against the panel of the
  theme the person uses, or it is refused naming the ratio; a state always keeps its icon.
- **Rows by state, on request.** A table panel declares `status = { column, map, since }`
  and `counts = "/api/v1/..."`. Its **View** menu lets a person colour the rows by state and
  sort them (what waits first, longest waiting); nothing changes until they ask. Terminal
  twin: `kdx ui layout set --panel AREA/PANEL --highlight on|off
  --sort original|waiting_first|oldest_first`. The chip of the status column, the row colour
  and the sorting read one state: `status.map` first (in any letter case), then the six words
  and their usual synonyms; a value nothing names has no colour.
- **Technical details fold.** Ids, hashes, ETags, revisions and values that look like a hash
  fold under "Technical details" (panel keys `technical` and `show`). An admin can show one
  field to everyone ("Show to everyone", stored in `core.ui.show_fields`); a person can keep
  them all open (`kdx ui look --technical always`).
- A row action with `form = true` opens the command's form with the row's values filled in;
  only what is left to fill shows, the rest sits under "Technical details". A secret argument
  is never filled from a row.
- The `vue` and `react` app tiers sign in with a password and make the first account:
  `signInInfo()`, `signInWithPassword()`, `createFirstAccount()`, `changePassword()` and
  `SignInError` in `resources/app/common/src/kdx/auth.ts` (a scaffolded project has it as
  `web/src/kdx/auth.ts` in the project), and the `State`, `Counts` and `StatusSpec` types;
  `PanelSpec` types `counts`, `status`, `technical` and `show`, and `ModuleSpec` types `counts`.
- New configuration keys: `core.ui.sign_in` (`["password", "link", "token"]`),
  `core.ui.setup_code` (`true`), `core.ui.public_url` (`""`), `core.ui.show_fields` (`[]`),
  `core.ipc.trusted_proxies` (`[]`).
- `scripts/cli-walkthrough.sh` runs every `kdx` line of `docs/CLI_REFERENCE.md` and
  `docs/TUTORIAL.md` in a fresh project and reports each exit code.

### Changed

- **Breaking:** one status vocabulary, `tones` becomes `states`. A chip column and a Home card
  take `states = { ... }` instead of `tones = { ... }`, with the six words in severity order:
  `error`, `waiting`, `warning`, `running`, `ok`, `done`. Migration, value by value: `ok` ->
  `ok`, `warn` -> `warning`, `bad` -> `error`, `busy` -> `running`, `muted` -> `done`. The old
  key is listed under `issues` with a hint. In Python, `korodexios_core.kernel.ui_cells.TONES`
  is gone (use `kernel.ui_states.STATES`); in the app tiers the type `Tone` is now `State`.
- **Breaking:** a tree node's `tone` is now `state` (manifest, `ui_tree.node(state=...)` and
  the route answer); a node that still carries `tone` is refused with a hint.
- **Breaking:** `[ui] badge` becomes `counts`, and the route answers a count per state,
  `{"waiting": 3, "error": 1}`, instead of one number. Migration: rename the key and return
  `{state: n}`.
- **Breaking:** theme tokens `warn` and `bad` are now `warning` and `error`, and two new
  tokens exist, `waiting` and `running` (CSS variables `--kdx-warning`, `--kdx-error`,
  `--kdx-waiting`, `--kdx-running`; aliases `--warning`, `--error`, `--waiting`,
  `--running`). `running` is blue in every built-in theme and no longer borrows the accent; a
  theme sets it like any other token, and `kdx ui theme check` measures it on the panel. A
  custom theme that still says `warn` or `bad` is refused with "did you mean 'warning'?".
  Migration: rename the two keys in your theme files.
- **Breaking:** the CSS classes `.tone-*` are now `.state-*` (`.state-error`, `.state-waiting`
  ...). Migration: rename them in any stylesheet that targets the console or a seeded app.
- The job queue's states map onto the six words: `queued` -> `waiting`, `running` ->
  `running`, `done` -> `done`, `failed` -> `error`, `cancelled` -> `done`. Failed tasks turn
  red, finished and cancelled ones grey.
- **Breaking:** the command catalogue: a group hidden from the wizard (`show_in_wizard=False`)
  no longer hides its children. Migration: set `show_in_wizard=False` on each child that must
  stay hidden.
- **Breaking:** `POST /api/v1/ui/setup`, `/api/v1/ui/password-login` and `/api/v1/ui/password`
  accept only `Content-Type: application/json` and answer `415` to anything else.
- **Upgrade:** everyone signed in to the console is signed out once, because sessions are now
  signed with new keys (the owner's with `data/owner.key`). Sign in again.
- Slovak texts in the terminal and the console speak to the person formally (vy).

### Security

- A reverse proxy on the same machine must be declared (`core.ui.public_url` or
  `core.ipc.trusted_proxies`); otherwise its visitors look local. Forwarding headers are
  believed only from `core.ipc.trusted_proxies`. With `core.ui.public_url` alone every
  visitor shares the proxy's address and one sign-in throttle; `kdx config set` and
  `kdx doctor` warn and name the fix, `kdx config set core.ipc.trusted_proxies 127.0.0.1`.
- Plain http from another device shows a warning on the sign-in page;
  `core.security.level: strict` refuses a password sign-in, a first account, a password
  change or a password set on the Users screen over it.
- `data/owner.key` is never copied into a backup; passwords never reach a log, an event, the
  audit log, an error message or a backup in clear.
- `docs/SECURITY.md` explains the limits: throttling per name lets anyone delay a named user's
  sign-in (at most 15 minutes, reset after a quiet hour), and the setup code printed at start
  reaches the journal under systemd until the first admin exists.

## [0.10.2] - 2026-12-09

### Fixed

- A daemon no longer shows a module's diagnostics as they were at the first read for the
  rest of its life: collected checks are kept 30 seconds, and are forgotten at once when the
  module takes a lifecycle step (init, start, stop, a reload), is marked failed, or the
  configuration is reloaded. A ticker that parks while its module keeps running now shows
  in `kdx doctor` and `kdx_health` within that time.

## [0.10.1] - 2026-12-09

### Fixed

- MCP takes a command's outcome codes from the module that runs it: when two modules
  declare the same top-level name, the shadowed one no longer turns the served one's
  failure into a result.
- A module's `diagnostics()` that breaks while its answer is read (a generator that raises,
  or an answer that is not iterable) is logged and reports no checks, once; it no longer
  breaks `kdx doctor`, `kdx status`, `kdx_health` or a command result on every read.
- Reading a module's checks no longer holds a lock while its `diagnostics()` runs: a hook
  that reads the chassis report (and so its own checks) gets no checks instead of hanging
  the process, and a slow check no longer blocks `forget_checks()`.
- `CliCommand.outcome_codes` accepts only a mapping, kept as a copy, of codes 4-127: 1-3
  are the chassis's own failures and 128 and up are signals, so neither can be declared a
  result. A list of pairs, which emptied the whole MCP tool list, is refused when the
  command is built.
- `tests/test_no_downstream_names.py` also splits camelCase words and finds networks written
  as `a.b.c.x` or `a.b.c.*`; without git it skips what `.gitignore` names, such as
  `CLAUDE.local.md`.

## [0.10.0] - 2026-12-09

### Added

- `CliCommand.outcome_codes` (`{10: "NO_WORK", 30: "HELD"}`): exit codes that are a normal
  result, not a failure. The MCP tool lists them in its description, reports such a code
  without `isError`, and adds `outcome` to the structured result; a group's codes cover its
  children (#4).
- MCP `kdx_health` takes `module` (one module in full) and `detail` (the whole report) (#5).
- `ModuleRegistry.failed()` and `RegisteredModule.forget_checks()`.

### Changed

- **Breaking:** MCP `kdx_health` returns a short summary by default (version, modules by
  state, daemon on or off, only the checks that are not ok) instead of the whole report,
  which was about 81 000 characters in a 29-module project. Migration: pass
  `{"detail": true}` for the old answer; `kdx doctor` and `/api/v1/status` are unchanged (#5).
- A module's `diagnostics()` no longer runs while the chassis loads (it ran twice per module
  on every command): the first reader of the checks runs it, once per process. A failure in
  a check is logged when it is read, not at boot (#3).
- **Breaking:** `RegisteredModule.checks` is a read-only property backed by `check_cache`,
  and `collect_diagnostics` moved from `korodexios_core.kernel.registry` to
  `korodexios_core.kernel.hooks`. Migration: build a record without `checks=`, call
  `record.forget_checks()` instead of assigning `record.checks`, and import
  `collect_diagnostics` from `korodexios_core.kernel.hooks`.

## [0.9.25] - 2026-12-09

### Changed

- Versioning rule, in `AGENTS.md`, `docs/CONVENTIONS.md` and the `AGENTS.md` that `kdx init`
  seeds: `MAJOR.MINOR.PATCH` applied for real (PATCH fixes only, MINOR a new capability or,
  while `0.x`, a break; `1.0.0` is the owner's decision) and one release per request, not
  per phase; docs, tests or CI alone make no release.
- While `0.x` a rename is complete: the conventions and the playbook no longer ask for a
  deprecation alias; `CHANGELOG.md` names the break and its migration.
- "Ask first" allows a standing permission the owner writes into `AGENTS.md`; it covers only
  what it names.
- `make lint` (and so `make check`) also runs `ruff format --check`; the code base is
  formatted with `ruff format`, and the size ratchet got a one-time new baseline for it.
- The coverage floor rises from 90 to 91 (measured 92.1%).

## [0.9.24] - 2026-12-08

### Fixed

- The control plane refuses a response header that holds a line break (CR or LF), so no
  value can start a header of its own (CodeQL py/http-response-splitting).

## [0.9.23] - 2026-12-08

### Added

- `core.security.level` (`basic` | `standard` default | `strict`): one setting for session and
  key lifetimes, sleeping tokens, rotation grace and what is encrypted (`docs/SECURITY.md`).
- Master key in the OS store (systemd-creds, DPAPI, Keychain, owner-only file as fallback);
  config secrets sealed in `kdx.local.vault` (AES-256-GCM); `kdx secrets list|seal|unseal|reset`.
- Queued secrets sealed at rest at `strict`; backups encrypted with age at `strict`,
  `kdx backup key` (recovery phrase) and `kdx backup restore COPY TARGET`.
- Idle user tokens fall asleep (`kdx users enable`); `kdx users rotate --grace/--now`.
- Browser safety headers on every answer: full Content-Security-Policy (no inline script),
  Cross-Origin-Opener-Policy, Cross-Origin-Resource-Policy, Permissions-Policy.
- `[ui] permissions = ["microphone"]`: a module opens a browser device for its own pages; the
  console shows a red dot naming the device while in use; `kdx status` has a `browser` line.
- Security chapter for agents in `docs/AGENTS_GUIDE.md` and `llms.txt`.
- Optional CORS for a web app on another origin (`core.ipc.cors_origins`).
- The static GUI tier is served by the daemon and calls its own origin.
- n8n step-by-step guide (`docs/N8N.md`) with two tested example workflows.
- Two-phase config reload: modules may refuse first, and a failure undoes it all.

### Changed

- Console sessions are signed with the daemon secret and survive restarts; a session counts
  only as its cookie, never as a token; user names with a dot work.
- A viewer sees queue tasks, live events and the daemon command line with secret values masked.
- One-shot commands keep the console quiet; the log file keeps everything.
- Outbound requests follow no redirects and no loopback proxy; package imports are lazy.
- The control plane listens with a queue as long as its connection limit.
- 20 wrong tokens per address in 60 s are answered 429; error answers carry the safety
  headers, HTTP/0.9 and 501 are gone, `Server` no longer names the Python version.
- `kdx doctor` warns about a static `core.ipc.token` and secrets in clear text.
- New dependency `cryptography>=42` (vault, age backups).
- Breaks: project pages with inline `<script>` or `onclick=` must load scripts from files;
  `kdx secrets reset` needs `--confirm`.

### Fixed

- A config reload cut short by Ctrl+C or SystemExit is undone.
- An unfinished backup copy is marked and not counted as a copy.
- A malformed webhook target is reported without its secret.
- The chassis log says when the audit log cannot be written.
- Windows system programs start by their full System32 path.

## [0.9.22] - 2026-12-07

### Changed

- Short `kdx` commands start about 20 % faster (Linux, 2 cores: `status` 382 to 305 ms,
  `--version` 279 to 227 ms): `asyncio` and `rich` are imported only when used, and argparse's
  headings are looked up in the catalogue once instead of for every subparser.

## [0.9.21] - 2026-12-07

### Changed

- `kernel/ipc.py` is split by job: `ipc_wire.py` (paths, limits, route types), `ipc_client.py`
  (discovery file and calls), `ipc_handler.py` (the HTTP handler), `ipc.py` (the server). Code
  moved unchanged; the imports from `kernel.ipc` keep working.

### Fixed

- `run_forever(duration=0)` ends at once instead of running until a signal.

## [0.9.20] - 2026-12-07

### Fixed

- A `KeyboardInterrupt` raised by a task on the scheduler's own thread no longer ends that thread.
- The job queue's count of run tasks is guarded: two workers finishing together are both counted.
- `kdx mcp serve` delegating to a running daemon is audited as `mcp-agent`, no longer as `owner`.
  It is a label only; the rights are unchanged. **Upgrade note:** filters on `kdx audit --user owner`
  no longer show these calls.
- README lists the `module_admin` module.

## [0.9.19] - 2026-12-06

### Fixed

- A refused config reload no longer half-applies. `reload_config` used to swap the new config in
  and count the reload before the log level and control plane were applied, so a value such as
  `core.log.level: banana` was reported as "keeping the running one" while the new config was
  live and modules had not been told. It now rolls back config, counter, log level and control plane.
- `backup` refuses a destination that is the source folder (also through a symlink or another
  spelling). Each run used to copy the earlier copies: 1 file became 2, 4, 8.
- `redact_value` masks numbers and other non-string values under a secret key (a number was shown
  in clear). A bool is never masked, so `core.ipc.ui_token_cookie` stays readable.
  **Upgrade note:** an ordinary numeric setting whose key looks secret (a name with token or
  password in it) now shows as masked in `kdx config show` and the console.
- A task that raises a `BaseException` (for example `SystemExit`) no longer ends the scheduler
  thread; it counts as a failed run. Ctrl+C still passes through.
- `VersionInfo` compares `0.7.2rc1` below `0.7.2`, as its documentation says.
- `kdx publish` URL-encodes the event name; `argv_for` emits no bare flag for an empty list;
  `run_forever` measures its duration on the monotonic clock; the daily budget counts real
  midnights across a DST change; `queue.py` and `cli/jobs.py` check instead of using `assert`.
- `kdx.yml` header lists the five config layers; a stale ruff ignore for a deleted file is gone.

### Documentation

- `docs/CLI_REFERENCE.md` says when to leave the console's token memory at `always` (the
  default, kept by the owner's decision) and when to pick `ttl`, `tab` or the cookie mode.

## [0.9.18] - 2026-12-02

### Security

- `run_process` / `run_json` no longer hand the daemon's secrets to the child. Every
  `KDX_`/`KORODEXIOS_` variable that maps to a secret config key (`KDX_CORE__IPC__TOKEN`,
  `KDX_MODULES__WEBHOOKS__SECRET`, anything named like a token, password or API key) is dropped
  from the inherited environment; the rest passes as before. A variable named in `env={...}`
  still reaches the child.
  **Upgrade note:** a project whose child tool reads such a variable passes it in `env=` or sets
  `env_inherit_secrets=True`. Variables under a private `core.env.prefix` are not recognised.

## [0.9.17] - 2026-12-02

### Security

- MCP over HTTP (`POST /api/v1/mcp`) is capped at `modules.mcp.role` (default `operator`),
  like `kdx mcp serve` already was and as the AI agents screen says. An agent connected with
  the shared (admin) token saw and could run `danger` tools.
  **Upgrade note:** an agent that needs `danger` tools over HTTP now needs
  `modules.mcp.role: admin`. New `Caller.capped(role)`.

## [0.9.16] - 2026-12-02

### Added

- `korodexios_core.modules.webhooks.replay.ReplayGuard(window=300)` for the receiving side of a
  signed webhook: `guard.check(delivery, timestamp)` accepts a delivery id once inside the
  window and refuses a repeat, an empty id or a stale stamp; bounded (`max_entries`, oldest
  first), thread-safe. `verify` proved a delivery genuine and fresh but passed the same request
  twice inside its window, so every receiver had to write its own id cache.
  `docs/INTEGRATIONS.md` shows it in Python and in an n8n Code node. `verify` is unchanged.

## [0.9.15] - 2026-12-02

### Fixed

- A child process that prints one endless line (a blob, a progress bar, output with no newline)
  no longer grows one string in the daemon until it runs out of memory. `run_process` reads
  each line at most 64 KiB at a time (`kernel.process.MAX_LINE_CHARS`); the rest of a longer
  line is counted and dropped, and the kept part ends with "... [N more characters cut]" in
  the log and the result's tail. `tail_lines=None` (output parsed whole) still gets whole
  lines; only the log copy is cut.

## [0.9.14] - 2026-12-02

### Security

- `IpcStaticMount(..., untrusted=True)` (also `context.register_static_dir(..., untrusted=True)`)
  for a directory of user content. A mount shares the console's origin, so an `.html` or `.svg`
  a user put into a mounted folder ran script with the console's rights and could read the
  stored token. An untrusted mount answers every file with `Content-Security-Policy: sandbox`
  and downloads the active types (html, svg, xml) with `Content-Disposition: attachment`;
  images, audio, video and text still show inline. Existing mounts are unchanged (opt-in).

## [0.9.13] - 2026-12-02

### Security

- A seeded web app (`kdx init --ui react|vue`) keeps to its lockfile. `kdx ui test --install`
  runs `npm ci` / `pnpm install --frozen-lockfile` / `bun install --frozen-lockfile` when a
  lockfile exists (it ran a plain install, which re-resolves the caret ranges), and a first
  install that writes the lockfile says to commit it.
- The seeded CI workflow of an app tier gets a `web` job: the same lockfile install (a warning
  and a plain install while no lockfile is committed) and the package manager's audit at
  `high` (`npm audit`, `pnpm audit`, `bun audit`). Projects seeded earlier keep their workflow;
  `cli/seed_web.py` holds the job to copy.
- The seeded app tiers move to Vite 8, Vitest 5, `@vitejs/plugin-react` 6 and `@vitejs/plugin-vue` 6:
  the audit found the earlier ranges (Vite 5, Vitest 2) pulling in critical advisories
  (tinypool, `@vitest/mocker`, esbuild's dev server), so a new seed's CI would have been red.
  Checked with react/npm, react/bun and vue/pnpm: install, audit, typecheck, tests, build and
  the Playwright smoke against a real daemon.

## [0.9.12] - 2026-12-02

### Security

- The audit log masks the command string itself, not only `args`: a command sent with its
  arguments inline (`"deploy push --token VALUE"`, `--api-key=VALUE`, `https://user:pass@host`)
  was recorded in clear for every admin reading `kdx audit` or the console. `AuditLog.record`
  now masks it word by word like an argv list (`kernel.audit.mask_command`), and the outcome too (an error may quote the arguments back), so every call site
  (rpc and its refusals, jobs, WebSocket, MCP, settings) is covered. Records written before the
  upgrade are not rewritten.

## [0.9.11] - 2026-12-02

### Security

- An open WebSocket (`/api/v1/ws`) follows the user store. The caller was fixed at connect, so
  a user removed with `kdx users remove`, or demoted with `kdx users role`, kept running
  commands and receiving events on a socket opened before the change. Every message and every
  event now re-reads the store (one `stat` while the file is unchanged): a removed user or a
  rotated token closes the socket with 1008, a changed role applies to the next message.
- A deeply nested WebSocket message is answered "messages are JSON objects" instead of ending
  the connection's thread with a `RecursionError` (`receive_json` uses `jsonio.loads`).

## [0.9.10] - 2026-12-02

### Security

- A command run while serving a control-plane request with no signed-in caller is refused.
  A module route opened with `auth=False` (a status page, a webhook drop box) that called
  `chassis.dispatch_rpc(...)` ran the command with full rights for anyone who reached the
  port, because "no caller" meant "a terminal on this machine". Inside a request it now means
  "anonymous", and `prepare_rpc` answers `PermissionError` ("needs a signed-in caller").
  Terminals, the scheduler, bus handlers and jobs are unchanged.

## [0.9.9] - 2026-12-02

### Security

- `kdx backup plan|run --source/--dest` over the control plane must name a folder inside the
  project (or the configured `modules.backup_engine.source`/`dest`) unless the caller is an
  admin. An operator could run `backup plan --source ~/.ssh` over rpc and read the file names
  and sizes of any folder the daemon can see (review 2026-11-08, S6). A terminal is not limited.

## [0.9.8] - 2026-12-02

### Security

- The console's session cookie (`core.ipc.ui_token_cookie: true`) no longer holds the token.
  Browsers send a `localhost` cookie to every port, so every other local server (another
  project's daemon, a dev server, any tool) received the admin token. The cookie now holds a
  signed session - who signed in, until when, and an HMAC keyed by a hash of their token - and
  the daemon checks the expiry itself (12 h for a cookie kept only until the browser closes).
  Rotating a user's token, or a new shared token, ends the sessions it signed.
- The cookie is named after the port the browser dialled (`kdx_session_<port>`), so two daemons
  on one host no longer overwrite each other's session, and it is `Secure` with `core.ipc.tls`.
- After the upgrade a cookie-mode console asks for the token once: the old cookie is not read.

## [0.9.7] - 2026-12-02

### Security

- The control plane limits slow and numerous clients before any token is checked. The request
  line and headers (the TLS handshake included) must arrive within 10 s in total; before, each
  read had its own 30 s timeout, so a client sending one byte at a time kept its thread forever.
  At most 256 connections are served at once (streams included); one more is answered `503`
  and closed without starting a thread. Both matter most on a LAN bind
  (`core.ipc.host: 0.0.0.0`), where anyone who reaches the port could exhaust the threads.

### Fixed

- A connection that timed out before sending a request line printed a traceback to the
  daemon's stderr (the request log read a path the request never had); it is a log line now.

## [0.9.6] - 2026-12-02

### Added

- `IpcFile(path)` (exported from `korodexios_core` and `korodexios_core.kernel`): a route answer
  that is a file on disk, sent in 256 KiB chunks with the request's `Range` (206/416) and
  `If-None-Match` (304) handled by the chassis. Use it for media, exports and anything large;
  `IpcResponse.file()` still reads the file into memory and stays for small files.

### Security

- Static mounts no longer read a whole file into memory for a GET (or a `HEAD`, or
  `Range: bytes=0-`). A few parallel requests for a multi-GB file could exhaust the daemon's
  memory; the file is now copied in 256 KiB chunks straight to the socket.

## [0.9.5] - 2026-12-02

### Security

- `kdx ui` (the console opener) refuses to run over rpc, MCP or the WebSocket. Over the control
  plane it printed the console URL with the shared admin token, so any operator could become
  admin; it also opened a browser on the daemon's machine. It still works in a terminal there.
- `kdx ui prefs|layout|look|menu --user NAME` over the control plane may name only the caller,
  unless the caller is an admin. An operator could plant a harmless-looking button that runs a
  `danger` command into the owner's console. A local terminal still names anyone.

## [0.9.4] - 2026-12-02

### Added

- Any screen can be pinned to the bottom panel ("Pin to the bottom panel" beside its title, or
  `kdx ui layout set --dock AREA/PANEL`, `--undock`; prefs `layout.docked`). Pinned screens stay
  there in every area, each with an Unpin button.

### Changed

- The bottom panel and the inspector, turned on in View (or `kdx ui layout set --show`), stay on
  screen while empty and say how to fill them (prefs `layout.shown`); before, they stayed hidden
  until a module docked something or a row was picked, so turning them on seemed to do nothing.
  The View boxes now show what is on screen.

### Fixed

- A long key in the inspector ran into its value.

## [0.9.3] - 2026-12-02

### Added

- An **AI agents** area in the web console (module `mcp`, `GET /api/v1/mcp/agents`): how an
  agent connects over MCP (stdio and HTTP), the most it may do, the tools it sees with that role,
  and the configuration to paste for Claude Code, Cursor, VS Code, Windsurf and n8n. A Home card
  counts the tools. Terminal twins: `kdx mcp config`, `kdx mcp tools`.

### Fixed

- A `code` table cell with several lines (a configuration to paste) kept them in one line; the
  shell and both app tiers now show it as a block.
- Turning tabs off right before closing the browser could leave them on (the save is debounced).

## [0.9.2] - 2026-12-02

### Changed

- Tabs are off by default: a screen picked in the side list replaces the one shown, and each area
  still reopens its last screen. Turn them on in View (Tabs) or with
  `kdx ui layout set --tabs on` (prefs `layout.tabs`).

### Added

- A tab menu (the button at the end of the tab row, or a right click on a tab): close this tab,
  the other tabs, the tabs to the right, all tabs, or turn tabs off.

### Fixed

- The tab row showed up and down arrows from its first tab and a scrollbar that took its height
  once it filled up; it now scrolls only sideways (wheel and keys), with no scrollbar, a fade at
  the cut edge, and the current tab kept in view.
- In a narrower window the Ctrl+K hint of the search button overlapped the View button.

## [0.9.1] - 2026-12-02

### Added

- The page speaks the browser's language: without a personal choice and with `core.locale` only
  the default or `auto`, `/api/v1/ui/i18n` and `/api/v1/ui/manifest` pick from the browser's
  `Accept-Language` (`kernel.i18n.accepted_locale`, `modules/web_console/page_i18n.py`). A
  `core.locale` that someone set still wins, and the person's own choice wins over both.
- State words in tables (`running`, `failed`, `queued` ...) are shown translated in the shell and
  both app tiers; the data and `--json` keep the English word.

### Changed

- `/api/v1/ui/i18n` needs no token, so the sign-in page is translated too (its "Remember"
  label and durations included).

## [0.9.0] - 2026-12-02

The GUI overhaul: one shell that anyone can use, the same frame in the vue and react app tiers,
and modules that look at home in it without front-end code.

### Added

- One front end: the shell at `/ui/` holds everything the classic console did (Home, Commands,
  Activity with logs, events, jobs and audit, System with daemon, modules, diagnostics, tasks and
  config); `/ui/console.html` forwards to it. Deep links `#/<area>/<panel>`; `scripts/ui-check.mjs`
  walks every area and screen headless in light, dark and phone modes.
- A shell anyone can use: names beside the icons, opens on Home, a Help area (what each area is
  for, the same commands in a terminal, shortcuts), a five-step first-run tour, plain error texts
  with Try again, an offline banner.
- Make it your own: `kdx ui look` (theme, accent colour with its contrast, density, text size,
  start area) and `kdx ui menu` (order, rename, hide, favourites); the Settings area does the same
  in the browser; favourites and own command buttons on Home. Everything is kept per user in
  `/api/v1/ui/prefs`.
- One View menu (panes, focus, split, theme, language, density), a Connection popover (address,
  state, up time, version, user, sign out) and a status bar with state, up time, version, saving
  state and user.
- Phones and keyboards: a drawer that opens only when there is a choice, real tabs (arrow keys,
  Delete closes), arrow keys on the areas strip, a skip link, reduced motion, an accent colour
  checked against 3:1.
- The vue and react app tiers draw the shell's frame from the shared client (`web/src/kdx/frame.ts`):
  areas, side list, Home, Settings (Appearance, Menu) and a status bar, from the same prefs.
- Module authors declare, in `[ui]`: an `icon`, a one-line `help`, Home cards (`[[ui.cards]]`: a value
  from a route, a tone, the panel a click opens), a side-list `heading` and a `terminal` line per
  panel. Unknown keys are reported with the nearest known one. A seeded project's own module shows
  on Home from the first run.
- `kdx locale extract` reads the `[ui]` table of a `kdx_module.toml` that says
  `i18n = "<domain>"`.

### Changed

- The seeded app module lives in real files (`resources/seed/app`).
- Every text of the shell and the app tiers is in `korodexios-web` (sk by hand, cs, de, es, fr, pl
  machine translated); a test fails on a new text without a message.

### Fixed

- The vite dev and preview proxy of the app tiers sent the page's own Origin, so the daemon refused
  every write; it now passes requests from the app's own page with the daemon's host and origin.
- A terminal without `--user` wrote prefs for `default` while the browser used `owner`.

## [0.8.3] - 2026-11-30

### Changed

- CI: a release waits for Linux and the package audit only. macOS and Windows still run, in a job of
  their own (`portability`), so a macOS leg without a machine no longer holds the packages back.

### Documentation

- README pictures (`docs/images/`): an architecture diagram, two terminal captures and the web console.

## [0.8.2] - 2026-11-30

Downstream proposals 001-005.

### Added

- `get_mapping(key, default)` on `LayeredConfig` and `ScopedConfig`, and `ConfigKind.MAPPING`: a
  block such as `modules.leases.clients` is read back as a nested mapping. Leaves merge with the
  usual precedence; a whole mapping given by a higher layer (a CLI override, a JSON object in an
  environment variable) replaces what the layers below said. Entry names may contain dots
  (`0000:04:00.0`). The settings editor shows a mapping but does not edit it in the browser (005).
- `log_level=` on `context.run_process` and `context.run_json` (001).
- A seeded project checks `ruff format --check` in `make lint`, CI and pre-commit (002).

### Changed

- A project module under `<root>/src/<package>` is imported by its real dotted name, so the live
  module is the `MODULE` its package exports and `isinstance` holds. A later boot in the same
  process gets a fresh instance of the same class when the class takes no arguments; module-level
  state is shared between boots. Loose plugin directories, and a second project whose package has
  the same name, keep the synthetic `korodexios_ext_*` name (003).
- A leaf shadowed by a whole mapping from a higher layer is no longer listed or returned (005).
- `kdx --remote ... --json` prints only the command's own output; an error goes to stderr and the
  exit code is as before (004).

### Fixed

- The seeded `tests/test_smoke.py` is `ruff format` clean, and the test `kdx modules create` writes
  passes `ruff check` (002).
- A mapping passed as one configuration value has its secrets masked in reports, and everything
  below a key declared `secret=True` is masked too.

## [0.8.1] - 2026-11-22

### Changed

- MCP tools built from CLI commands need the same role as the command on `POST /api/v1/rpc`
  (downstream proposal 17). `required_role` and the tool walk start from `viewer` instead of
  `operator`, so a command marked `role="viewer"` or `role="contributor"` is a tool for that
  role. Unmarked commands stay `operator`, `danger` stays `admin`, a group's role is a floor
  for its children (an unmarked group is an operator floor), and `modules.mcp.role` is still
  the ceiling. Nothing changes for a project that marks no roles.

### Fixed

- The budget test uses a fake clock instead of real sleeps.

## [0.8.0] - 2026-11-19

### Added

- Module scopes (`kernel/scope.py`): `context.scope("<module>")` returns a `ModuleScope` whose
  `subscribe`, `schedule`, `schedule_at`, `register_ipc_route`, `register_static_dir` and
  `on_dispose` each record their own undo. The chassis runs them newest first as soon as the
  module's `stop()` ended (done, failed or timed out) and closes the rest on `core.stopped`. A
  failing disposer never blocks the others; a route another module replaced is left alone.
  `metrics`, `backup_engine`, `heartbeat`, `job_queue` and `webhooks` use it. New exports:
  `ModuleScope`, `Disposables`.
- `kdx module-reload NAME [--cascade] [--json]` and `POST /api/v1/modules/reload` (admin; new
  built-in module `module_admin`): reload one module of a running daemon without restarting it
  (`kernel/module_reload.py`). The new code is imported and checked first, so a syntax error, a
  broken contract, a rename or a changed `depends_on` leaves the running module untouched; only
  then it is stopped and replaced, and it is started again with the old code if the new instance
  cannot come up. Running dependents block the reload unless `--cascade` restarts them too.
  Modules that register through a scope must do so in `start()`.

### Fixed

- `scripts/distro-check.sh` on Arch Linux upgrades the image fully (`pacman -Syu`) before
  installing Python; the partial upgrade (`-Sy`) broke the CI `distros` job once Arch split
  OpenSSL 3 into its own `openssl-3` package (`conflicting files`).

## [0.7.4] - 2026-11-14

The rest of the review of 2026-11-08 and small follow-ups to 0.7.3.

### Added

- `kdx config show --json` carries `typed` beside `value`: the declared kind decides, so `"false"`
  from the environment is `false` and a port is a number (review V2). `value` is unchanged.
- Windows: closing the console window, logging off and shutting down now ask for the clean stop
  (`SetConsoleCtrlHandler` in `kernel/win_console.py`); before, `stop()` was skipped (V7).
- `kdx ui guide` shows the tier summaries, rules and limits in the chosen language; `--json` stays
  English. `kernel.i18n.N_()` marks text kept as data for the catalogue.
- `kdx doctor` translates its "nothing here" values (`(none)`, `(free)`, `(not running)`) and the
  data labels of the paths, logging and signals sections.

### Fixed

- A child process that ignores the polite stop can no longer hang `context.run_process`: the wait
  is bounded and Windows gets a polite CTRL_BREAK before `taskkill /T /F` (V9,
  `kernel/process_group.py`).
- A scheduled task is never run twice at once by the clock and a manual trigger (V11).
- The durable queue's `fail()` reads and writes in one `BEGIN IMMEDIATE` transaction, and a late
  `fail()`/`complete()` never revives a task that was cancelled or settled (V10).
- A blocking Windows file lock (`lock_descriptor(block=True)`) waits as long as POSIX `flock`
  instead of giving up after ten seconds (V13).
- The seeded `tests/test_rules.py` (and the core's own) also catches `importlib.import_module()`
  of a sibling module (V3).
- Shell: the live `refresh_on` stream retries once on the session cookie after a stale token, as
  every other call does; fetched media blobs are dropped on the token gate and the cache is smaller.

### Changed

- Coverage floor raised from 88 to 90 % (measured 91.8 % on Linux); `windows-check.ps1` keeps 88
  until a Windows run measures the current total (V4).
- Core-only report words go only into the chassis catalogue, never into a project's domain.

## [0.7.3] - 2026-11-14

From a downstream proposal (006: Vue tier, adding a tier to a project, cookie/embed auth in the app
client); only the general parts, nothing project-specific.

### Added

- GUI tier `vue`: Vite + Vue 3 + TypeScript (`vue-tsc`, Vitest with `@vue/test-utils`, Playwright),
  the same contract as `react` (draws `/api/v1/ui/manifest`, honours `/api/v1/ui/prefs`,
  `overridePanel()`, `web_app` serves `web/dist` at `/app/`). Listed by `kdx ui guide` and
  `kdx ui doctor`.
- `kdx ui test` names the fix when Playwright wants a browser build that is not downloaded
  (`npx` / `pnpm exec` / `bunx playwright install chromium`).
- A framework-neutral client shared by every app tier, `web/src/kdx/`: `api()`, `manifest()`,
  `prefs()`, the auth rules, the embed handshake (`askHost()`, `serveEmbed()`), `events()` /
  `onTopics()` and media cells, with its own tests. The templates now ship as real files under
  `resources/app/` (`common/`, `react/`, `vue/`, `module/`) instead of strings in Python.
- `kdx ui add static|react|vue [--pm] [--dry-run] [--path] [--json]`: an existing project adopts a
  tier; the files are the ones `kdx init --ui` writes, nothing is ever overwritten.
- `kdx ui types [--out FILE] [--check] [--from FILE]`: TypeScript route types (`RoutePath`, `ROUTES`,
  `route()`) generated from `GET /api/v1/schema`, so conventions section 16 has a command behind it.
- Embed protocol v1, documented in `kernel/ui_embed.py` and AGENTS_GUIDE 8.1 and published by
  `kdx ui guide --json` (`embed`): the answer carries `version: 1` and `cookie: <bool>`, so a framed
  page can tell "the session cookie authenticates you" from "nobody is signed in". Additive.
- Manifest: optional panel field `refresh_on` (bus event prefixes that reload the panel; the shell
  and both app tiers share one `/api/v1/ui/events` stream) and cell kind `media` (a path under a
  static mount: plays or shows it; cookie -> the path itself with Range, header token -> a blob).
  `MANIFEST_VERSION` stays 1.

### Changed

- The shell and the app client send `X-Kdx-Token` only while they hold a token. A 401 to a request
  that carried it drops that token and retries once, so a stale kept token no longer hides a valid
  session cookie (the shell does this when cookie sessions are on). `#token=` is removed from the
  address in the app tiers as in the shell; the app tiers gained a sign-in form.
- With `--pm pnpm` the app tiers seed `web/pnpm-workspace.yaml` allowing esbuild's build script;
  newer pnpm refused the install without it. npm, pnpm 12 and bun 1.4 were verified with both
  app tiers (install, typecheck, component tests, headless e2e).
- The app tiers draw `embed` and `settings` panels (before, those types had no drawing there).
- `kdx ui guide` known-limit notes for both app tiers say `applies_to: "app"` (was `react`).
- Moved, no behaviour change: tier data to `kernel/ui_tier_data.py`, table cells to
  `kernel/ui_cells.py`, the GUI-tier subcommands of `kdx ui` to `web_console/tier_commands.py`;
  `cli/ui_react.py` became `cli/ui_app.py`. The size debt went down.

## [0.7.2] - 2026-11-11

### Added

- The console remembers its token the way the server allows: `core.ipc.ui_token_store`
  (`always` default, `ttl`, `tab`, `none`), `core.ipc.ui_token_ttl` (`45m`, `12h`, `7d`; empty is no
  expiry) and `core.ipc.ui_token_cookie` (an `HttpOnly; SameSite=Lax` session cookie, so no script
  can read the token). The token gate offers only the durations the policy permits and has a
  Forget button. `GET /api/v1/ui/token-policy` (no token needed, nothing secret) tells the page the
  ceiling; `POST|GET|DELETE /api/v1/ui/session` sets, checks and clears the cookie. The default
  changed from "this tab only" to `always` (`localStorage`); set `ui_token_store: tab` for the old
  behaviour. All of it is settable from the terminal (`kdx config set`).
- `static/token-store.js`: one helper both consoles use, so they can no longer disagree.
- `kernel/ipc_hosts.py`: the `Host`, `Origin` and cookie rules as plain functions.

### Fixed

- `kdx reload` now applies a changed `core.ipc.allowed_hosts` (and `ui_token_cookie`) to the running
  control plane; before it reported the change and answered 403 until a restart.
- Listing a first `core.ipc.allowed_hosts` entry no longer locks out this machine's own host name.

## [0.7.1] - 2026-11-10

### Fixed

- Shell, narrow window (under 700 px): the areas ribbon stays on the left as a 44 px bar and the side
  list slides over the content from beside it (hamburger, the crumbs or an area opens it; a pick, Back
  or a tap on the content closes it; the shell starts on the content). A panel picked from the list now
  takes the page; before, the list stayed on screen and the panel never showed.
- The shell's links to the classic console (System area, command palette) pointed at `./`, which is the
  shell itself since 0.7.0; they go to `console.html`.

## [0.7.0] - 2026-11-10

### Changed

- The shell follows the system's light or dark setting until a person picks a theme (it was always
  dark `graphite`); its token gate and first paint have the light fallback too.
- `/ui/` serves the one-window shell; the classic console moved to `/ui/console.html` (it was
  `index.html`). `modules.web_console.frontend = shell | console` (default `shell`) picks the page
  `/ui/` serves, `kdx ui --shell` and `kdx ui --console` open either by name, and the two pages
  link to each other. `/ui/shell.html` stays as an alias.

### Added

- A static mount answers `/ui` (no slash) with a 301 to `/ui/` (query kept); until now relative
  assets resolved against `/` and the page came up unstyled.
- `Range` on static mounts and on `IpcResponse.file(path, range_header=...)`: 206 with
  `Content-Range`, 416 past the end, `Accept-Ranges: bytes` on every file answer. Helpers in the new
  `kernel/http_files.py`, which also took over the content-type table from `ipc.py`.
- Panel type `embed` (`src`, `height`): a page of a static mount another module registered, framed
  in a sandboxed same-origin iframe. The page asks for the token with a
  `{type: "kdx-embed-ready"}` message and receives `{type: "kdx-embed-token", token}` only when it
  is the frame the shell made, on the same origin; the token is never in the URL. The shell's CSP
  gains `frame-src 'self'`. A mount can be framed only when registered with `embeddable=True`
  (it then sends `frame-ancestors 'self'` and `X-Frame-Options: SAMEORIGIN`); every other page keeps
  `DENY`.
- `register_static_dir(..., **options)` and `IpcStaticMount.create(...)`: one factory for the chassis
  and the control plane (a signature of seven arguments is gone from the size debt).

## [0.6.9] - 2026-11-09

### Fixed

- CI on Linux and macOS (red since 0.6.7, so 0.6.7 and 0.6.8 published no release artifacts): the
  process-creation probe of the durable queue no longer names `ctypes.WinDLL` outside a
  `sys.platform == "win32"` branch, which `mypy --strict` refused on every other platform; and the
  seeded size-ratchet test runs its subprocess with `-B`, because it rewrote the ratchet twice
  within one second at the same size and the second run read stale bytecode. Nothing else
  changed since 0.6.8.

## [0.6.8] - 2026-11-08

### Changed

- `kdx docs check`, `kdx conventions --check` and `kdx playbook --check` exit `1` when a seeded document differs or is missing (they exited `3`, the configuration-error code, so CI could not tell a stale document from an unloadable `kdx.yml`, which still exits `3`). `kdx locale check`, `kdx contracts check` and the other released verdicts keep their codes. The exit-code tables in the CLI reference and the agent guide list which command uses which.

### Fixed

- The seeded `.gitignore` ignores `data/db/` (every database under it, with its `-wal` and `-shm` files), not only `data/db/backups/`.
- The seeded `Makefile` resolves its Python itself, `uv run python` when uv is on `PATH` and `python3` (an active virtual environment) otherwise, as the core's own Makefile does.
- The conventions and the playbook list all four roles, `viewer < contributor < operator < admin`; run `kdx docs update` in a seeded project to take them over.
- On Windows the instance lock and the named locks lock one byte at the end of the first 4 KiB instead of the whole of it, so another process can read who holds a lock: `kdx doctor` and `kdx status` no longer report a held lock as free, and a second daemon names the first in its refusal. The byte lies inside the range 0.6.6 locked, so an old and a new daemon still exclude each other during an upgrade. The POSIX-only markers on the lock tests are gone.
- Stopping the control plane waits, inside the shutdown budget, for the requests being answered (an RPC, a module route) instead of cutting their threads at exit; streams (server-sent events, WebSocket) are not waited for.
- A second stop signal more than 1.5 s after the first, while the shutdown is still running, ends the process at once with `128 + signal` (130 or 143) after flushing the log. A task that never returns can no longer make the daemon unkillable from its own terminal.
- A secret file (`users.json`, the discovery file, the audit log) is made owner-only before its first byte is written, not after: the temporary sibling is created empty (`O_EXCL`), restricted, then filled. On POSIX a write that cannot be made owner-only is refused; on Windows the `icacls` step stays best effort (a drive without ACLs must not stop the daemon). A rewrite without `private` keeps the mode of the existing file, so `kdx config set` no longer opens a hand-locked `kdx.local.yml`.
- Documentation: the seed section of the README, the system_info and web_console module READMEs (keys, routes, CLI, the load watcher thread), the MCP tool list, the roadmap (phases 36 and 39), the exit-code tables, `--json` coverage, TLS in the control-plane note, section numbers and version tags in the agent guide, and the shape of `kdx docs check --json` match the code.
- The static-mount traversal test asserts the refusal of percent-encoded and double-encoded `..` paths against a secret that exists (it accepted a 200 before), and a symlink out of a mount is covered on POSIX.
- More of what a person reads is translated: the global options in `kdx --help` and its description and epilog, the interactive layer (`ux.note/status/error/heading/confirm`: the confirmation questions, the wizard's hints), the table headers given positionally (`reset`, `proposal`, `ui theme`), and the sentences that carried a value in an f-string (`config check`'s unknown key and its "did you mean", the log rotate/truncate and module replace questions, a job's summary line, `ui theme` and `ui guide` lines). The extractor reads `add_argument(help=)`, `ux.*` calls and positional table headers; command and flag names, `--json`, stderr and logs stay English. `kdx ui guide`'s tier texts, the doctor's value labels and argparse's own "usage:" stay English.
- A released named lock reads as free (the lock file is emptied on release, as the docstring said) instead of "held by pid X". A UTF-8 byte-order mark no longer breaks a `kdx_module.toml` manifest or a `kdx.yml` / `.env` file. An atomic write flushes the directory entry on POSIX, so a renamed file survives a power cut. The WebSocket frame reader no longer re-copies a large frame for every chunk.

## [0.6.7] - 2026-11-08

### Added

- `kdx docs check|update`, `kdx conventions --check` and `kdx playbook --check`: compare the documents `kdx init` seeds (conventions, playbook, spec template) with the installed core; exit 3 and a diff when one differs, `update` rewrites them.
- `kdx init` seeds `make check-docs` (part of `make check`), a CI step for it and `tests/test_size_ratchet.py` (baselines at zero; the size excess may only shrink).

- `kdx init` also seeds `tests/test_rules.py` (modules never import each other; no stub, no `TODO` comment; the test itself uses only the standard library), a coverage floor (`pytest-cov`, `fail_under` in `pyproject.toml`), `pip-audit` in CI and `make audit`, `.pre-commit-config.yaml` with `make hooks`, and `kdx agents sync --check` in CI. The seed files live in `cli/seed_quality.py`.
- The core runs the same `tests/test_rules.py` and `tests/test_size_ratchet.py` against itself; its recorded size excess (33 files, 132 functions, 29 signatures) may only shrink.
- `tests/test_snapshots.py` pins the public shapes as `tests/snapshots/*.json` (trees of keys and types, no values): the `--json` output of `doctor`, `status`, `modules list`, `config check`, `docs check` and `locale show`, the core routes, the `ExitCode` values and the signatures of the functions in `korodexios_core.__all__`. Refresh with `KDX_UPDATE_SNAPSHOTS=1` and add a CHANGELOG line.
- `tests/test_seed_commands.py` seeds a project (plain, `--container`, `--ui static`) and checks that every `kdx ...` command its Makefile, CI and pre-commit run exists in this core, so a seed can no longer call a command its pinned tag lacks unnoticed.
- `kdx whoami`, `kdx api schema`, `kdx publish NAME [--payload JSON]` and `kdx daemon logs|audit|config show|set|unset` (all with `--json`, `--target URL --token T`): the terminal twins of `/api/v1/whoami`, `/api/v1/schema`, the inbound webhook route and the web console's log, audit and configuration routes, so a remote daemon can be read and tuned without a browser.

### Changed

- The conventions name only tools that really are in a seeded project as "in place" (the coverage floor and `pip-audit` were claimed but missing), and sections 13 and 16 are shorter.
- The size numbers in the conventions and the playbook are triggers for a decision, not caps: splitting a module is a decision about jobs, never about lines.

### Security

- `kdx wiki ingest` over the control plane (RPC, MCP, WebSocket) reads a relative path against the project root and only accepts a file inside the project: runtime state (`var/`), `data/users.json`, `data/audit.jsonl`, `data/db/`, `kdx.local.*` and dotfiles are refused, and a missing file and a refused one answer alike. A local terminal call is unchanged. Before, an operator token could copy `var/chassis.ipc` (the admin token) into the committed wiki.
- `kdx config show`, the web console and the MCP config tool mask string values under `modules.<name>.*` while module `<name>` is not loaded (disabled, or `--no-autodiscover`): its schema is what says which values are secret.

### Fixed

- Named locks exclude the threads of one process as well: a second thread asking for a held name waits up to its `timeout` (or is refused at once with `timeout=0`) instead of entering the critical section; the owning thread asking again still gets its handle. `hold()` waits likewise. The transaction manager now plans (and hashes `before`) under its lock, so two concurrent transactions serialise and the later one can still be undone.
- A configuration that fails to load on `kdx reload`, `POST /api/v1/reload` or SIGHUP is refused and the daemon keeps running with the old one. The control plane answers `422` with `{"reloaded": false, "error", "hint"}` (audited as `refused`), `kdx reload` exits 3, the bus carries `core.config.reload_failed` (error class only) and reloads run one at a time. Before, a SIGHUP with a typo ended the daemon with exit 3 and the HTTP reload dropped the connection.
- `kdx rpc` and `kdx --remote` exit with the daemon command's own code (`result.exit_code`: 0, 1, or a module's verdict such as 4) instead of always 0 for an answered request; a failed request stays 1. The reply JSON is unchanged: `ok` still means the handler ran.
- A calendar task runs once per allowed day: after `schedule_at("daily 04:00-05:00", ...)` ran, the next slot is searched from the end of that day (it used to roll a new random instant inside the same window, about 15 runs a day), and a wall clock stepped back before a slot no longer runs it twice. A manual `run_task` still leaves the day's slot alone.
- `--json` without a running daemon (`jobs`, `events`, `stop`, `rpc`) prints `{"ok": false, "error": "no daemon is answering", "discovery_file": ...}` on stdout and exits 1, in English whatever the locale; `brief --check --json` with no brief file prints JSON too. Before, they printed prose.
- `GET /api/v1/schema` declares the real keys: `allow_anonymous_shutdown` on the schema route, `jobs` and `running` on `/api/v1/jobs` (the job fields are in its summary), and the reload summary keys.
- `webhooks.verify` returns `False` for a `nan`/`inf` timestamp and for a non-ASCII timestamp or signature instead of passing the freshness check or raising. A replay inside the five-minute window is still accepted by `verify`; `docs/INTEGRATIONS.md` says to drop a repeated `X-Kdx-Delivery`.
- Atomic file writes wait up to a second for a reader on Windows (sharing violation, `WinError 5`/`32`) instead of failing; when the control plane cannot write its discovery file it stops listening instead of keeping a port nobody can find.
- A task left `running` by a crashed worker whose process id was reused by an unrelated process is requeued by `recover()`: a process created after the claim cannot be the worker (`kernel/proc_start.py`, Windows and Linux; elsewhere the old pid-only rule stays).
- `core.lifecycle.stop_timeout` is now the budget of the whole shutdown (it was the budget of every step and every module, so 3 slow modules took 3x as long); a stop requested during module start-up stops the remaining modules from starting.
- Data that only passes through the CLI is no longer run through the translator: a delegated command's output (`kdx rpc`, `kdx --remote`, job output, `kdx logs`), `kdx playbook`, `kdx conventions` and the diff of `kdx docs check` print as written, so `kdx --locale sk rpc mod status | grep running` works (`write_line(..., raw=True)`).
- Diagnostics on stderr (`agents sync`, `brief`, `conventions`, `playbook`, `docs`) stay English whatever the locale (`render.plain`), as the stderr rule says; their catalogue entries became obsolete.
- `kdx locale extract` said `no translation of {domain} ...` with a `{domain}` field that `translate(domain=)` swallowed, so the note was never filled; it is `{name}` now. It also refuses a source without Python strings (the web domain's strings are in JavaScript) instead of replacing its template with the fixed words and turning the web translations obsolete.
- The `.po` reader (`kernel/po.py`, behind the same `parse_po`/`PoEntry`) no longer pastes the lines of a `msgid_plural`, `msgstr[n]` or `msgctxt` onto the entry above it, an entry with a context no longer replaces the plain one of the same text, and a byte-order mark no longer hides the first entry. Plural and context entries are still not used by the chassis.
- `kdx events` follows `GET /api/v1/events`, a core route (role viewer, `kernel/event_feed.py`), instead of the web console's `/api/v1/ui/events`: it works with `web_console` disabled. The browser route stays.
- `kdx modules create` (and the tutorial's own example) refuses a name the core owns, a built-in module such as `metrics` or a top-level command such as `status`; the tutorial module is `sampler`. Before, a project module called `metrics` was rejected at start-up.
- A prerelease version sorts below its release (`0.7.0rc1 < 0.7.0`), so a module that needs `>=0.7.0` no longer loads on a release candidate.
- `kdx config schema` labels the path of the local layer `local file` instead of `file written`; nothing is written.
- Documentation: no TUI is promised any more (the terminal is first, the web console an add-on), `kdx users add NAME --role ROLE` in the integration guide, `kdx stop` as the operator stop, the list of built-in modules and their key counts, quoting and the neutral `nestdb` example in the CLI reference, and the `persistence layer` boundary now says SQLite only, opt-in.
- Two tests that could not fail (`... or True`) assert something.

## [0.6.6] - 2026-11-07

### Added

- Panels may use `{node}` (the tree node chosen in the side list) in `source`, `detail` source and `args`; the shell redraws them when the choice changes.
- Tree answers can page: a `more` node with a `next` cursor, `?after=<cursor>`, `kernel.ui_tree.page_nodes`; the shell shows "Load more".
- Row and key/value views draw long text as a wrapped block and fold lists and objects; `detail.kinds` forces `text` or `line` per field.
- Phone layout under 700 px: bottom bar of areas, side list as its own page with a back button, language next to the theme under Settings, 40 px touch targets.

### Fixed

- A table column without a `kind` (plain text) raised `plain is not defined` in the shell and stopped drawing the rows.
- The shell page was 4 px wider than the window at 768-1099 px (splitter hit areas); the body now clips them.
- On a phone the main column grew to the height of its content and pushed the bottom bar out of view.

## [0.6.5] - 2026-11-07

### Added

- Shell: command palette (`Ctrl+K`: areas, panels, view toggles, themes), shortcut sheet (`?`),
  split main surface (off, vertical, horizontal; prefs `layout.split`, `kdx ui layout set
  --split`), language selector, and every shell text in the `korodexios-web` catalogue (sk, cs, de,
  es, fr, pl; machine translations, not reviewed by a native speaker).

### Changed

- The shell's icon names are a general set (`home`, `list`, `document`, `folder`, `task`, `shield`,
  `chip`, `pulse`, `chart`, `database`, `bell`, `user`, `play`, `search`); the core names no
  project, and a test keeps the shell files free of project names.

## [0.6.4] - 2026-11-07

### Added

- Backend for a one-window shell, usable from the terminal first:
  - Themes: `kernel/ui_theme.py`, `GET /api/v1/ui/theme`, `kdx ui theme list|show|set|check`.
    Built in `graphite`, `light`, `contrast` (+ `system` for the browser), plus `.css`/`.json` token
    files from `<root>/themes/` and `data/ui/themes/`; `--kdx-*` variables with aliases for the
    older names; WCAG contrast check (AA 4.5:1, AAA 7:1).
  - Window layout: prefs section `layout` (pane sizes, hidden panes, ribbon mode, open tree nodes,
    active area), `kdx ui layout show|set|reset`.
  - Manifest: `[ui] position`, `badge`, `[[ui.sections]]` (one lazy tree each), panel `dock` and
    `locked`; `kernel/ui_tree.py` fixes the node shape a tree route answers with.
  - The shell itself: `kdx ui --shell` opens `/ui/shell.html` (`shell.html`, `shell.css`,
    `shell.js`, no inline script or style). Ribbon (areas from the manifest, badges, System and
    Settings), side list with lazy trees per section, tabs, bottom panel for docked panels,
    inspector, splitters (pointer, touch, arrow keys, double click resets), per-pane hide and a
    Focus toggle, theme picker, responsive down to a phone. It draws every panel type:
    tables with typed cells, row actions and details, forms built from the command's own
    arguments (remembered values, saved defaults), action buttons that ask twice when dangerous,
    command output followed as a job, and the typed settings editor. Role limits are respected.
    The classic console stays at `/ui/` for commands, events and audit. Shell texts are English
    only for now.

## [0.6.3] - 2026-11-07

### Added

- Settings editor: `kdx config set|unset|schema`. Writes only the local layer (`kdx.local.yml`),
  refuses secrets and undeclared keys, validates against the declaration (type, `choices`,
  `minimum`/`maximum`) before anything is written, and asks a running daemon to reload, reporting
  per key `live`, `restart`, `shadowed` or `saved`. `ConfigField` gains `live`, `minimum`,
  `maximum`; chassis keys carry sane bounds (`core.log.level` choices, `core.ipc.port` range).
- Console: `GET /api/v1/ui/config/schema` (declared keys joined with value and layer),
  `POST /api/v1/ui/config/edit` (admin, audited, the same writer as the terminal) and a `settings`
  manifest panel (`module = "name"` or `group = "core.log"`) drawn as a typed form.
- Manifest tables: column `kind` (`chip` with `tones`, `bytes`, `duration`, `time`, `link`,
  `code`), per-row `actions` with `{column}` placeholders, and a `detail` route opened from a row.
- Manifest forms: `[ui.panels.fields.<argument>]` with `choices_from` (a select filled from a
  route), `textarea`, `number` and `slider`; `CliArgument` gains `minimum`, `maximum`, `step`,
  enforced by the parser as well as shown by the form.
- `AGENTS_GUIDE.md` states that `/ui/` and `/api/v1/ui/` are the reserved UI prefixes.

### Fixed

- A daemon that booted without a `kdx.local.yml` never read one created later; an edit now teaches
  it where the file lives, so the reload sees it.

### Not in this release

- File upload fields, `Range` requests, the status strip, panels that subscribe to events, shared
  theme tokens and the sandboxed `embed` panel from the same proposal were left for later.

## [0.6.2] - 2026-11-07

### Added

- GUI manifest: a module declares a `[ui]` table (or `Module.ui_spec()`) and the web console draws a
  tab for it (`GET /api/v1/ui/manifest`, `kdx ui manifest`); table, keyvalue, log, text, form and
  actions panels. `job_queue` ships one.
- Remembered GUI choices per user on the daemon (`/api/v1/ui/prefs`, `kdx ui prefs`): rename, hide
  and reorder tabs and panels, own shortcut buttons, remembered and pinned form values, last tab.
- GUI tiers for agents: `kdx ui guide` and `kdx ui doctor` (Node, Bun, browsers, display, headless
  and headed testing) and `kdx init --ui none|static|react [--pm npm|bun|pnpm]`. The `react` tier
  seeds a Vite + React + TypeScript app with Vitest and Playwright and a `web_app` module serving
  `web/dist` at `/app/`.

- Opt-in durable database: `context.db(name)` (SQLite in `data/db/`, ordered transactional
  migrations, `query`/`execute`/`transaction`) and `kdx db list|show|query|backup`. Nothing is
  created unless a module asks; `kdx ui guide` says when a database earns its place.
- `kdx init --container`: Dockerfile (multi-stage, unprivileged user, healthcheck, Node stage for the
  react tier), `compose.yaml` (token required, loopback port, state volumes) and `.dockerignore`, for
  Docker and Podman. `kdx ui doctor` reports container engines and whether it runs inside a container.
- `kdx container doctor|env`: reads uid/gid, the user-namespace id map, `/etc/passwd`, `/etc/subuid`
  and the engines, and proposes a free subordinate id range (never one another user or account owns;
  it changes nothing itself). The seeded image takes `KDX_UID`/`KDX_GID` build arguments and reuses an
  existing account; base images are fully qualified so Podman can resolve them.
- `scripts/distro-check.sh` and a CI `distros` job: ruff, mypy and pytest in clean Debian, Ubuntu,
  Fedora, Alpine, Arch and python-slim images with the distribution's own Python.
- `kdx ui test [--headed] [--install]`: one command for the manifest check, the web app's type
  check, component tests and headless e2e; `--headed` adds a visible-window run when a display exists;
  steps that cannot run here are reported as skipped with the reason.
- `kdx ui guide` lists known limits (`notes`) and where each kind of state belongs (`storage`);
  `kdx ui doctor` recommends the Playwright settings for this machine.

### Fixed

- A LAN control plane no longer asks DNS for its own names (`socket.getfqdn`): the reverse lookup
  stalled the first request carrying a foreign `Host` header for seconds on macOS. Its own names are
  now the local hostname, its short form, and `<name>.local`; a DNS name the machine is reached by
  belongs in `core.ipc.allowed_hosts`.

## [0.6.1] - 2026-11-06

### Fixed

- `system_info`: the Windows memory probe is defined per platform, so `mypy --strict` passes on
  Linux and macOS again (`ctypes.WinDLL` exists only in the win32 stubs). The `v0.6.0` tag failed
  that CI step and published no release; `v0.6.1` is the first published 0.6 release.

### Changed

- The wiki follows the LLM-wiki layout, so it opens in Obsidian and merges with an existing
  LLM-wiki: each scope has `SCHEMA.md`, `raw/` (immutable sources), `index.md` (generated catalog of
  `[[wikilinks]]`, grouped by page type; replaces `INDEX.md`, which `kdx wiki index` removes) and an
  append-only `log.md` (`## [YYYY-MM-DD] <op> | <description>`). Page headers carry `type`, `tags`,
  `sources`, `created`, `updated` with inline lists; types have folders (`sources/`, `concepts/`,
  `entities/`, `synthesis/`, `decisions/`, `guides/`); the default language has no suffix
  (`deploy.md`, `deploy.sk.md`) so `[[deploy]]` resolves in any LLM-wiki or Obsidian tool.

### Added

- `kdx wiki ingest FILE` (raw copy plus a source page), `kdx wiki log [OP TEXT]`,
  `kdx wiki new --type --sources`, `kdx wiki check --record`; the check now reports broken
  `[[wikilinks]]`, unknown `sources`, missing raw files, raw files no page names, orphans, missing
  `type`/`tags`, duplicate names, and pages over 800 lines.
- `kdx wiki export DIR` merges the wiki into a wiki its user runs (LLM-wiki, Obsidian, a git wiki):
  one namespace folder, raw files beside the target's own, `--prefix` against name clashes, a
  manifest so re-exports update, remove and never overwrite edited files, one link in the target's
  `index.md` and one `import` line in its `log.md`; `--format json` prints a bundle for API pushes.
  The wiki schema is an MCP resource (`kdx://wiki/public/schema`).

## [0.6.0] - 2026-11-06

### Added

- MCP server (built-in module `mcp`): every module command is a tool for AI agents, built from the
  declarative CLI contract (names, arguments, choices, roles, `danger` as `destructiveHint`), plus
  `kdx_health`, `kdx_logs`, `kdx_config` and the playbook/conventions/AGENTS.md as resources.
  Transports: `kdx mcp serve` (stdio; delegates to a live daemon) and `POST /api/v1/mcp`
  (Streamable HTTP, for n8n's MCP Client node and remote agents). `kdx mcp tools`, `kdx mcp config
  [--write]` (Claude Code, Cursor, VS Code, Windsurf, n8n).
- Webhooks (built-in module `webhooks`): matching bus events POSTed to `modules.webhooks.targets`
  (`URL` or `PATTERN URL`) from a background worker with retries, signed with HMAC-SHA256 over
  `<timestamp>.<body>` (`X-Kdx-Signature`); `POST /api/v1/webhooks/inbound` lets a contributor
  publish `inbound.<event>`; `kdx webhooks list|test`; doctor rows for invalid, plain-http and
  unsigned targets.
- WebSocket on the control plane (`kernel/websocket.py`, RFC 6455, stdlib) and the `realtime`
  module: `/api/v1/ws` with subscribe, rpc (also background jobs), publish and ping, each checked
  against the caller's role and audited.
- `Authorization: Bearer <token>` is accepted wherever `X-Kdx-Token` is; a browser WebSocket may
  offer `kdx.token.<token>` as a subprotocol.
- `kdx agents sync [--check] [--force] [--only]`: CLAUDE.md, GEMINI.md, `.cursor/rules/agents.mdc`,
  `.github/copilot-instructions.md`, `.windsurf/rules/agents.md` and `.clinerules/agents.md`
  generated from AGENTS.md; `kdx init` seeds them and `.mcp.json`. Playbook sections 10 (MCP
  tools) and 11 (integrations). `docs/INTEGRATIONS.md`.
- Measurements: `context.metrics` (`kernel/metrics.py`: counter, gauge, summary, collectors, the
  Prometheus text format), built-in module `metrics` (`GET /metrics`, `?format=json`, `kdx metrics`,
  optional `core.metrics.snapshot` events), host metrics from `system_info` (`kdx_host_*`, with
  memory and uptime now read on Windows too), queue metrics from `job_queue`.
- Project wiki (built-in module `wiki`): `kdx wiki init|new|list|show|search|index|check`, public
  `docs/wiki/` and git-ignored `docs-dev/wiki/`, one file per language (`page.sk.md`), indexes as
  MCP resources; modules may offer MCP resources through an optional `mcp_resources()` hook.
- Core proposals: `kdx proposal show|export|send` (shows the text, leaves the project name out,
  lists similar issues, asks, creates the issue with `gh` and records it; without `gh` a form
  link), MCP tool `kdx_proposal_draft` (local note only), `kdx_metrics` tool; template sections
  "Why it belongs in the core" and "Implementation offered"; `CONTRIBUTING.md`, an issue form and a
  pull-request template.
- `declare_secret_keys`, `mask_url_credentials`, `redact_for_display`; `MAX_STREAMS` bounds open
  SSE/WebSocket streams (503 beyond it); queue tasks record their `owner`.

### Fixed

- `run_process` with `stdin`: a child that does not read its input no longer blocks the timeout,
  the cancel flag and the chassis stop (the input is fed from a thread).
- `kdx init`: an author or description with `"` or `\` no longer produces an invalid
  `pyproject.toml`; the default author is `git config user.name`; the `index` pin floor is the
  seeding version.
- `ConfigField(secret=True)` now masks the key in `kdx config show`, the web console and the audit;
  list values are masked item by item; URL passwords (`scheme://user:pass@`) are masked under any
  key; `signing_key`, `encryption_key`, `cookie`, `bearer`, `connection_string` count as secret.
- Durable queue: `recover()` leaves tasks a live process on this machine still runs; a queue whose
  file was deleted recreates its schema instead of failing with "no such table".
- Backups: two runs planned for the same folder never share it (the folder is claimed atomically);
  a file that vanishes before a dry run is an error row, not a crash.
- `kdx service`: systemd `%` specifiers are escaped, Windows task arguments are quoted the way the
  scheduler splits them, the launchd log follows `core.paths.log_dir`.

### Security

- `kdx status|jobs|... --target` no longer sends the local `core.ipc.token` (the built-in admin)
  to a non-loopback host; pass `--token` for a remote daemon.
- A LAN bind without `core.ipc.allowed_hosts` now answers IP addresses and this machine's own
  names only, closing DNS rebinding; list any other name in `allowed_hosts`.
- Process command lines in the log and in `core.process.finished` events mask secret flags and
  URL passwords. `/api/v1/schema` no longer lists static mount directories. A module route that
  raises tells an anonymous caller the exception type only.

## [0.5.6] - 2026-11-06

### Changed

- Default control-plane port is now `18123` (was `8123`, which Home Assistant uses). A project that
  sets `core.ipc.port` or `--port` is unaffected; one that relied on the default must pin `8123`.
- The `cli-collision` hint points at the core guide (`AGENTS_GUIDE.md` section 7 / `llms.txt`).
- Guide: rerun `uv sync --extra dev` after bumping a dependency, or the dev tools disappear.
- Internal Slovak notes moved to the git-ignored `docs-dev/`; public docs are English only.
- README: removed the TUI plan, the duplicated fence and the stale module list.
## [0.5.5] - 2026-11-05

### Added

- `kdx locale tidy`; `locale extract` keeps translations of removed strings as obsolete `#~`
  entries (revived when the string returns) instead of dropping them, and says when a domain has
  no translation to update.
- `kdx doctor` and every other command report a `cli-collision` when a module claims a verb the
  chassis or another module owns; the reserved names are documented in the agent guide.
- `get_bool_opt`, `get_int_opt`, `get_float_opt`, `get_str_opt` (tri-state: `None` when unset).
- `kdx module new NAME`: scaffold into the project's `src/<pkg>/modules/`, with a pinned
  `requires_core`, `config_schema()` and a test; `ProcessSupervisor.run(tail_lines=)`.
- `context.run_json(argv, timeout=)`: supervised child process, stdout parsed as a JSON object.

### Fixed

- `CliArgument(type="int"|"float"|"path")` now converts positionals and `append` values too (they
  arrived as strings).

## [0.5.4] - 2026-11-05

### Changed

- Conventions section 16: recommendation for building a larger GUI (extend the web console first,
  Python stays the runtime, bun + Vite + TypeScript + Biome, types from `/api/v1/schema`).
- Conventions, playbook and agent guide (`llms.txt`): uv and ruff are the standard tools; new
  rules for not breaking working code (safety nets and a tool list), for one core driven from
  CLI, GUI and API, and for parking bugs (`docs/BACKLOG.md`, `docs/STATUS.md`) so an agent keeps
  the project's direction. Fixed a garbled precedence rule in the agent guide.

## [0.5.3] - 2026-11-03

### Added

- `kdx brief`: terminal interview (or flags) that writes `docs/BRIEF.md`, the project's goal;
  `kdx brief --check` exits 1 while a required answer is missing. `kdx init` seeds an empty brief.
- `kdx proposal new|list`: numbered notes in `docs/core-proposals/` for changes to the core, from
  `resources/core-proposal-template.md`.

### Changed

- Conventions and playbook: read the brief first and ask instead of guessing; a project never edits
  the core, it writes a proposal and marks its workaround `WORKAROUND(core-proposal NNN)`.

## [0.5.2] - 2026-11-03

### Added

- `resources/conventions.md`: the rules every Korodexios project follows, and
  `resources/spec-template.md`: the feature spec template.
- `kdx conventions` prints the conventions; `--write FILE` drops them into a project.
- `kdx init` scaffolds `docs/CONVENTIONS.md` and `docs/specs/TEMPLATE.md` and points the
  generated `AGENTS.md` at the conventions.

### Changed

- The agent playbook points to `docs/CONVENTIONS.md` and the spec template, and gains rules on
  cross-platform code, re-runnable setup, exit codes and recording out-of-scope findings.

## [0.5.1] - 2026-11-03

### Added

- The limiter, process and queue types are exported from the package root.
- `limiter.finish()` (gap counted from the end of a call) and `limiter.refund()`.

### Changed

- `context.limiter(name)` without limits is a read-only handle: it no longer resets stored limits
  and enforces them; a partial call changes only the limits it names.

## [0.5.0] - 2026-11-03

All additions are additive inside core API v2.

### Added

- **Scheduler spread and slots**: `schedule(..., jitter=0.3, window=("02:00", "05:00"),
  days=("mon",))` and the new `schedule_at("mon 02:00-05:00" | "1st 04:30" | "weekdays 06:00")`
  (also `context.schedule_at`). Slots follow the wall clock and survive restarts.
- **Rate limiter**: `context.limiter(name, min_interval, jitter, daily_budget)` with
  `acquire()`, `try_acquire()`, `cooldown()` and `clear_cooldown()`; state in
  `data/limiters/`, shared between processes, shown by `kdx doctor`; `kdx limiter
  list|cooldown|clear`; `LimiterBlocked`; event `core.limiter.cooldown`.
- **Supervised child processes**: `context.run_process(cmd, timeout, cwd, env, name, check)`
  logs output, kills the whole process group on timeout or shutdown, publishes
  `core.process.finished`; `ProcessError`, `ProcessResult`.
- **Durable queue**: `context.job_queue()` (SQLite, states, attempts, exponential backoff,
  restart recovery), the built-in `job_queue` module, `/api/v1/queue` routes and
  `kdx queue list|show|submit|cancel|retry|purge`.
- **Secrets outside the repository** are documented (`KDX_ENV_FILE`, `--env-file`) and the
  seeded `.env.example` shows the recipe.

### Fixed

- `kdx init` wrote a `pyproject.toml` that `uv sync` refused (a direct `git+` reference needs
  `[tool.hatch.metadata] allow-direct-references = true`); the table is now generated, and a
  test checks the generated file.

## [0.4.2] - 2026-11-02

### Added

- **The authenticated caller is public API**: `Caller`, `current_caller` and `acting_as` are
  exported from `korodexios_core`; a module may rely on them. `IpcRequest.caller` and
  `CliRequest.caller` carry the identity explicitly (`None` on an `auth=False` route and on a
  local terminal, where the OS user is the identity).
- **Background jobs keep the caller**: a job runs in a copy of the submitting thread's
  context, so `current_caller()` inside a job started over `POST /api/v1/rpc` is the user who
  started it, not `None`.

### Fixed

- **Retention sees same-second copies**: a folder named `<stamp>-1` (two runs in one second)
  is a backup stamp too, so `auto_prune` removes it and `kdx backup retention` counts it.
- **Destination guard is a path**: a destination inside the source is skipped by its path
  only; a folder elsewhere in the tree that merely shares its name is copied again. The
  guard also holds for a destination that does not exist yet.
- **`413` on module routes**: an oversized body is refused before a module handler runs
  (it used to reach the handler as the integer `413`), and on `POST /api/v1/jobs`.
- **RPC arguments are validated**: a mapping value (`{"mode": "x"}`) must name a declared
  argument and pass its type and choices, exactly like a token; otherwise `400`.
- **Clean shutdown with jobs**: running jobs are cancelled and awaited before the modules
  stop; one that ignores the cancel is audited as `abandoned at shutdown`.
- **`kdx users` across processes**: edits take an advisory lock on `data/users.json.lock`,
  so two terminals cannot lose each other's change; a rotated token is noticed even when
  the file keeps its size and time stamp.
- **Reload uses the boot environment**: `reload_config()` reads the environment the chassis
  was created with, not always `os.environ`.
- **`kdx reset` accounting**: a file that vanished before deletion is not counted as freed.
- **Seeded `i18n.py` follows `core.locale`**: projects from `kdx init` call `use_locale()`
  from the app module, so `--locale`, `kdx.local.yml` and `kdx.yml` apply.

### Security

- Every control-plane response sends `X-Frame-Options: DENY`,
  `Content-Security-Policy: frame-ancestors 'none'`, `X-Content-Type-Options: nosniff` and
  `Referrer-Policy: no-referrer` (a module's own header wins); the `<meta>` CSP could not
  stop framing.
- New `core.ipc.allowed_hosts`: on a LAN bind, a request whose `Host` is not listed (or a
  loopback name) is refused with `403`; an empty list logs a warning at boot.
- Audit records mask secret-looking arguments; a job's output is visible only to its owner
  and admins; captured command output is capped at 1 MiB while written, not only on read.

### Changed

- `requests` in the control-plane status counts every HTTP request, under a lock.
- The Windows coverage floor in `windows-check.ps1` is 88, the same as everywhere else.

## [0.4.1] - 2026-11-01

### Changed

- **One name**: every link, install line, and seeded dependency now points at the repository
  `korodexios/korodexios-core` (it was `kdx-core`); `kdx` stays the short command everywhere.

### Added

- **`contributor` role and `IpcRoute(role=...)`**: a role between `viewer` and `operator` that
  may call exactly the module routes declaring `role="contributor"` (a drop-box for sensors,
  CI uploads, webhooks, bots) and runs no command, job, reload or stop. An empty `role` keeps
  the old rule (viewer reads, operator writes); an unknown role is refused at registration.
  `IpcRoute.as_dict()` lists it. A `users.json` holding a `contributor` is rejected by an
  older core (unknown role); there is no migration. A refused write to a module route (and any
  refused call to a route naming a role) is now one line in the audit log.
- **`korodexios_core.kernel.txn`** and **`kdx txn list|show|recover|undo`**: a reusable
  phase-checkpointed file transaction (`prepared` -> `backed_up` -> `applied` -> `committed` ->
  `finalized`) with a crash-safe journal, backups, recovery that finishes or compensates, and
  an `undo` that refuses when the result hashes moved. Pluggable `allow` and `reason`
  callbacks; journals live in `data/txn`.
- **`kdx reset`**- **`kdx reset`**: lists the disposable development data (`core.reset.disposable`, default
  `var/lib`) and, with `--apply`, deletes it. Durable roots (`data/` plus
  `core.reset.durable`) are never touched, unsafe roots are refused, `.gitkeep` markers stay,
  links are never followed, and it will not run while the daemon is up.
- **`korodexios_core.fsio`** (`atomic_write_text`, `atomic_write_bytes`): atomic, fsynced,
  LF-only writes; the user store and the discovery file use them, and the audit log appends
  with `newline="
"`, so the same record has the same bytes on Windows and Linux.
- **`korodexios_core.text`** (`normalize_eol`, `sha256_text_file`) and
  `sha256_file(path, text=True)` / `verify_contracts(rows, root, text=True)`: opt-in hashing
  that reads CRLF as LF, so a line-ending-only change is not drift (`sha256-lf`). Binary files
  always hash raw.
- **`paths.id_path` / `is_safe_id` / `existing_id_path`**: the one join for per-id records
  (`<folder>/<id>.json`). An id is one ASCII label (letters, digits, `_ - .`, at most 128
  characters): no separators, `..`, colon, leading or trailing dot, or Windows device name
  (CON, NUL, COM1...). `id_path` raises `ValueError` for anything else, so a write or delete
  cannot leave the folder; `existing_id_path` returns None for hostile or missing ids.
- **`korodexios_core.jsonio`** (`loads`, `load_path`, `JsonLimitError`): untrusted JSON never
  raises `RecursionError`; deep nesting and (optionally) oversized input arrive as
  `ValueError`. Every JSON read in the core uses it, including the control-plane request
  body, so a deeply nested POST gets a clean 4xx instead of a traceback.
- **Language service (phase 36)**: `kdx locale show|list|set|check|extract|add|todo|apply`,
  `--locale`, config key `core.locale`, `.po` catalogues read directly (no compile step).
  Help text, tables, labels and messages are translated; command names, flags, `--json`,
  logs and stderr stay English. Catalogues: sk, cs, de, es, fr, pl (machine translations, not
  reviewed by native speakers). `docs/TRANSLATING.md` describes how a person or an agent adds
  a language. The web console has a language selector (`/api/v1/ui/i18n`), `KDX_LOCALE` selects
  the language, and `kdx init` projects read `.po` catalogues through the same service (no
  `msgfmt` step).
- `kdx init` also seeds a CI workflow (ruff, mypy, pytest on Linux and Windows).
- **`AGENT_PLAYBOOK.md`** (also `kdx playbook`): how an AI agent proceeds in any
  project built on the core - architecture limits, the spec/test/gate loop, security, what to
  ask first, how to report. `kdx init` seeds it and points `AGENTS.md` at it.
- **Guided installers** `install.sh` / `install.ps1`: coloured, four separated steps, English or
  Slovak; they check Python, git and an existing `kdx`, reuse what is present, ask before
  installing anything, and `--dry-run` previews the steps.

## [0.4.0] - 2026-10-31

A security review and what grew out of it, additive on the frozen `v2` line. The control
plane is safer by default, a team can share one chassis with personal tokens, roles, and
an audit log, and everything a daemon does is reachable from the terminal first - with a
browser console (`kdx ui`) as a thin layer on top. One behaviour changed on purpose:
`core.ipc.auth: false` opens status reads only; RPC and reload now always need a token.

### Security

- **Owner-only secrets on Windows**: the discovery file (it holds the token) and the TLS key
  are restricted to the current account with `icacls` before they reach their final path;
  POSIX keeps mode `0600`. Previously Windows ignored the mode and the file inherited the
  folder's ACL.
- **`core.ipc.auth: false` no longer opens `POST /api/v1/rpc` and `POST /api/v1/reload`.**
  The setting was documented as "anonymous reads", but it also let any client run module
  commands with caller-chosen arguments - `backup run` with any `source` and `dest`, for one -
  and, because the body was decoded whatever its `Content-Type`, a foreign web page could do
  the same with a CORS "simple" POST. Both routes now always require the token.
- **Browser guard**: a request whose `Origin` is not the daemon's own is refused with `403`,
  and on a loopback bind so is a `Host` that is not a loopback name (DNS rebinding).
- **An empty token matches nothing**: a control plane holding an empty secret no longer lets
  a request that sends none through a guarded route.
- **Slow clients time out**: each connection's socket reads and writes are bounded at 30 s,
  so a client that never finishes its request no longer pins a server thread.

### Added

- **`kdx service install|status|uninstall`**: the daemon starts at logon through the host's
  own service manager, as the current user, no administrator rights - a Task Scheduler task
  defined by XML and run through `pythonw.exe` on Windows, a systemd user unit on Linux, a
  LaunchAgent on macOS, each restarting the daemon if it fails. `--print` shows the
  definition and commands without changing anything; `uninstall` stops the daemon cleanly
  first. `python -m korodexios_core` runs the console client.
- **Terminal parity for daemon work**: `kdx rpc --background` / `--follow` (live output, no
  timeout), `kdx jobs list|show [--follow]|cancel`, `kdx events [PATTERN] [--all] [-n N]
  [--json]`, and `kdx stop`; all take `--target` / `--token`.
- **Cooperative cancel**: `POST /api/v1/jobs {"cancel": id}` (owner or admin),
  `CliRequest.cancelled()` for handlers; `backup run` stops between files, keeps the partial
  copy, reports progress every 2 s on long runs, and exits `130`. The web console has a
  Cancel button on running jobs.
- **Users and roles**: `kdx users add NAME --role viewer|operator|admin` issues a personal
  token (stored only as a SHA-256 hash in `data/users.json`, owner-only); `list`, `role`,
  `rotate`, `remove` manage it, and a running daemon sees changes on the next request. Reads
  need viewer, commands operator, `danger` commands / reload / stop admin;
  `CliCommand(role=...)` can ask for more. The shared token remains the admin `owner`.
- **Audit log**: every command, job, reload, stop, and refused attempt over the control
  plane is recorded in `data/audit.jsonl`; `kdx audit [--user] [--action] [--json]` reads
  it, and admins see it in the web console. `GET /api/v1/whoami` names the caller.
- **Command permissions**: `CliCommand(remote=False)` keeps a command on the daemon's own
  terminal (RPC answers `403`); `CliCommand(danger=True)` makes the web console ask twice.
  `backup configure` (an interactive wizard) is terminal-only, `backup run` is marked danger.
- **Background jobs**: `POST /api/v1/rpc` with `"background": true` answers `202` with a job
  id; `GET /api/v1/jobs[?id=]` reports state and live output; `core.job.started` /
  `core.job.finished` on the bus. The web console runs every command this way.
- **Streamed responses** (`IpcStream`) and a live **Events** tab in the web console
  (`GET /api/v1/ui/events`, server-sent events read with `fetch` so the token never sits in
  a URL).
- **https control plane**: `kdx tls init` (self-signed P-256 certificate via openssl),
  `kdx run --tls` / `core.ipc.tls`, `core.ipc.tls_cert` / `tls_key`, and `--tls-ca` /
  `core.ipc.tls_ca` for remote clients. Local clients verify through the discovery file.
- **Web console (`kdx ui`)**: the new built-in `web_console` module serves a browser GUI from
  the daemon at `/ui/` - overview, every module command as a form generated from its
  declared arguments, log tail with follow, configuration with provenance (secrets masked),
  diagnostics, reload and stop. `kdx ui` opens it with the token in the URL fragment, and
  boots the daemon first when none is running. Pure stdlib plus static files: no new
  dependency, no CDN, a strict Content-Security-Policy.
- **RPC replies carry the command's output** (`result.output`), so `kdx --remote` and
  `kdx rpc` print what the command printed instead of only its exit code.

- **`kdx backup retention`**: an operator can now ask what the retention policy has done
  without reading JSON by hand. The report answers from three honest sources: the window
  and sweep beat from the configuration, the stamped copies standing in the destination
  (count, bytes, oldest, newest, and how many already stand past the window - the same
  stamp-name rule a sweep deletes by, and the report never removes anything), and the
  sweep record (runs, last sweep, removed, reclaimed). The counters name the answering
  process; a running daemon's own record answers through `kdx status`, `kdx doctor`,
  `kdx --remote backup retention`, or the new read-only control-plane route
  `GET /api/v1/backup/retention`.

### Fixed

- **A delegated command never prompts**: a command run over RPC inside a daemon that was
  started from a terminal could block on the daemon's keyboard; its `UserExperience` is now
  non-interactive under RPC and takes the defaults.
- **`kdx modules list` says `discovered`** instead of the registry's `new` for modules the
  one-shot command never started, and points at `kdx status` / `kdx ui` for live state.
- **A console-less daemon no longer dies on its first log line**: started through
  `pythonw.exe` (Task Scheduler), `sys.stdout` and `sys.stderr` are `None`; they now point at
  the null device and the log file keeps the record.
- **RPC arguments arrive whole**: `kdx rpc backup run -- --source C:/data/v1.2` used to send
  the arguments inside the command string, where the daemon split them on `/` and `.`; any
  path broke. The command path and its arguments now travel separately, and only real
  subcommand names are walked.
- **RPC argument errors say what was wrong** (`invalid choice: 'x'`) instead of
  `did not parse (exit 2)`, and argparse no longer writes usage to the daemon's stderr.

## [0.3.2] - 2026-10-27

A small patch on the frozen `v2` line: one cross-platform defect found by running the
chassis on real Windows hardware, and the harness that found it. Nothing in the frozen
surface changed shape.

### Fixed

- **`.csv` answers `text/csv` on every platform**: Windows' `mimetypes` reads the OS
  registry, which maps `.csv` to `application/vnd.ms-excel`, so a dashboard served over
  the control plane carried a different `Content-Type` on Windows than on any other host,
  breaking client assumptions and caching. The chassis' own `_EXTRA_CONTENT_TYPES` table
  now pins `.csv` next to the existing `.js` pin, and the content-type test locks the
  answer on every platform.

### Added

- **`windows-check.ps1`** (repo tooling, not package code): a PowerShell 5.1-compatible
  manual Windows validation harness. It runs the static bar (ruff, mypy strict, pytest
  with the coverage floor - 88 on POSIX, 87 on Windows, where 22 POSIX-only tests skip)
  and the runtime smoke: daemon boot, control-plane reads, `kdx status` over the win32
  `pid_alive` path, `kdx --remote` RPC, the single-instance lock (a second daemon must
  exit `1`), and a clean operator shutdown (exit `0`, verified through the chassis' own
  `chassis stopped exit_code=0` line). Everything lands in `var/windows-report.md` with
  step verdicts and a machine-readable JSON summary. Validated green on Windows 11 and
  Linux; it found the `.csv` defect above.

### Docs

- Roadmap: Windows closed in CI and on real hardware; PyPI publishing parked by the
  owner's choice. `AGENTS.md`'s coverage floor now matches the Makefile (88).

## [0.3.1] - 2026-10-26

A portability patch on the frozen `v2` line: the Windows and macOS CI legs that `v0.3.0`
left red are green again, and the fixes are in the chassis, not the runners. Nothing in the
frozen surface changed shape - no new package-root export, no changed signature, no renamed
configuration key; the changes are additive behaviour on the platforms the chassis already
claimed to support.

### Fixed

- **`pid_alive` is now honest on Windows**: POSIX asked the kernel with `kill(pid, 0)`, but
  Windows `os.kill` routes through `TerminateProcess` and answers nothing useful for a
  probe, so a dead high PID read as *live* and a stale instance lock was never detected
  (six tests in `test_instance_lock` failed on every Windows leg since `v0.2.9`). On `win32`
  the answer now comes from `OpenProcess` - the same primitive `tasklist` uses, via stdlib
  `ctypes`, no new dependency - and `IpcDiscovery.is_process_alive` reuses the shared
  `pid_alive` instead of carrying a second copy of the buggy `os.kill` logic, so a stale
  discovery file no longer makes `kdx status` hang reaching a daemon that is gone.
- **The control-plane shutdown is requested before it is promised**: the `POST /api/v1/shutdown`
  handler committed its `200 {"accepted": true}` reply before calling `request_shutdown()`,
  so a client that saw `accepted` could not rely on the shutdown having been asked for. On
  a slow runner (the macOS arm64 legs) the response landed first and `calls["shutdown"]` was
  still `0` when the test checked, failing `test_shutdown_post_asks_the_chassis_to_stop` and
  `test_anonymous_shutdown_when_configured`. The handler now asks, then replies, so the
  contract the payload advertises holds on every host.
- **The backup engine and its tests stop assuming the host separator**: `plan.files` and the
  size assertions compared `Path.relative_to` output, which carries `\` on Windows, against
  forward-slash strings (and the fixtures wrote text that Windows translated to CRLF, drifting
  the byte count by two). The assertions now compare in `.as_posix()` form and the fixtures
  write bytes, so a backup plans and sizes the same on every platform.
- **The IPC tests respect the platforms they run on**: `process_memory` on Windows answers
  `unavailable` (no `/proc`, no `getrusage`), which the test now accepts; the discovery-file
  tests that assert `0o600` mode bits and `os.replace` over a live file are marked `posix`, the
  marker this suite already uses for exactly that kind of behaviour.

### Known limitation

- **Windows lock-owner identification is best-effort**: the `instance_lock` and `named_lock` payload
  (the JSON that names the live owner) is written through the byte-range-locked descriptor. Windows
  `msvcrt.locking` creates a sharing state where a fresh handle on the locked range is refused, so the
  payload can be lost or unreadable while the lock is held. The chassis now reads the payload through
  its own descriptor when it holds the lock (the common case) and writes it with `os.write` instead of a
  re-opened text handle, which covers the single-process and same-process cases. The ten tests that
  verify cross-process owner identification (a second daemon, a dead owner's takeover, a named lock's
  live-owner payload) are marked `posix`: they exercise the Windows sharing path that is not
  reproducible on the CI runners. The lock itself (mutual exclusion) works on Windows; only the
  *explanation* of who holds it is best-effort there.

### Added

- Regression tests: `pid_alive` routes to the `win32` probe (not `os.kill`) and the probe's
  answer flows out; the shutdown handler requests before it replies, so `accepted: true` is a
  promise the runner cannot race past.

## [0.3.0] - 2026-10-26

A consumer minor on the frozen `v2` line, additive in every direction: a project can state
one identity and hear it back the same way - `core.project.name`, `.version`, `.contract_dir`,
answered from `core.name`, the version of `core.distribution`, and the home when the project
stays silent, and printed identically by `kdx doctor`, `kdx status --json`, and `kdx contracts
check`; a value can now mean *no opinion here* - `core.config.sentinels` and a module's
`ConfigField(sentinel=...)` let a layer fall through to the layer below, whose provenance reads
`inherit sentinel`, while `kdx config show` prints `(unset)` instead of presenting the token as
a set value and schema validation stops calling the token an invalid value; and a project or
its modules can declare a verified file set through the optional `contracts()` hook or
`ChassisOptions.project_contracts`, which `kdx contracts check` hashes, reporting drift or a
missing file at exit `3` and rewriting nothing - the classification and merge-policy words stay
the project's own. New exports: `ProjectIdentity`, `project_identity`, `ContractRow`,
`ContractDrift`, `ContractReport`, `contract_rows`, `verify_contracts`. No import moved, no
signature changed, no configuration key renamed.

## [0.2.10] - 2026-10-25

A consumer patch on the frozen `v2` line: the two shapes of `core.env.aliases` both work,
a version-mismatched module can no longer boot past the chassis that promised not to run on
it, the chassis says out loud which modules it skipped and which keys it owns, a project can
ship plugins as an installed distribution, and the bootstrap documentation finally admits
that uv (Astral) owns the virtualenv. Nothing in the frozen surface changed shape - no new
package-root export, no changed signature, no renamed configuration key; two documented
opt-in configuration keys were added.

### Fixed

- **Both environment-alias shapes are read, at the same time**: a mapping written under
  `core.env.aliases` in `kdx.yml` reaches the chassis flattened to
  `core.env.aliases.NAME` leaves, which `_aliases_from` never looked at, so the alias was
  declared, valid to `kdx config check`, and silently inert. The loader now reads the exact
  key and its leaves from the file, local and CLI layers, and reads the `NAME=key` list an
  operator exports as `<PREFIX>_CORE__ENV__ALIASES` for the resolved prefix instead of the
  two hard-coded variable names - so `KDX_CORE__ENV__ALIASES=LEGACY=core.key` and
  `core: env: aliases: {LEGACY: core.key}` are two spellings of one decision. The status
  snapshot prints `LayeredConfig.env_aliases()`, the effective map, instead of
  `dict(config.get("core.env.aliases") or {})`, which raised `ValueError: dictionary update
  sequence element #0 has length 1` on the list shape and took `kdx doctor` down with it.
  Provenance still names the variable that carried the value, and a properly prefixed
  variable still outranks an alias mapped to the same key.

### Added

- **`core.modules.strict_discovery` (default `false`)** is the loud version gate a consumer
  asked for: `requires_core` was enforced by discovery and then only logged, so a module
  needing a core the installed chassis is not produced a boot that exited `0` on three of
  four modules. With the switch on, `Chassis.start()` raises a configuration error -
  `kdx run --once` exits `3` with one line naming the module, the stage, and the spec it
  required - while `kdx doctor` and `kdx status` still run and report the same finding as an
  `error` severity check, so `kdx doctor` exits `1`. Inspection commands never refuse. The
  `requires_core` grammar is unchanged: `==`, `>=`, `<=`, `!=`, `>`, `<` and
  comma-separated sets.
- **`core.modules.foreign_roots` (default `[]`)** names the import roots a project ships as
  an installed distribution, so `llmwiki_ext.plugins.x` is someone else's missing package
  and stays an optional-dependency hint with an install command - including when that root
  collides with the module's own package name. The set is read through the typed getter, so
  one variable can carry it (`KDX_CORE__MODULES__FOREIGN_ROOTS=llmwiki_ext,other_ext`).
  Nothing is foreign until the project says so: the chassis' own roots stay hard failures.
- **A module the chassis did not load is announced at boot** - one folded line naming each
  skipped module with the reason the chassis actually decided on (`disabled by its
  manifest`, `not listed in core.modules.enabled`, `listed in core.modules.disabled`,
  `modules.<name>.enabled is false`), replacing one reason string that covered four
  decisions - and `kdx modules list` repeats the same rows, with the optional-dependency
  rows, below the table. `kdx modules list --json` gained the additive `skipped`,
  `optional`, and `failures` keys beside the health block.
- **A module that declares a chassis-owned key is named, not skipped in silence**:
  `modules.<name>.enabled` and `modules.<name>.priority` are read before a module is
  imported, so a module that declared `enabled` for itself handed the chassis a lifecycle
  decision - the behaviour switch went false, the module vanished from the registry, and its
  remaining keys were then reported as unknown configuration. Registration warns per
  collision, `ModuleRegistry.settings_collisions()` reports them, `kdx doctor` carries them
  as a `module-setting` warning, and `kdx modules list --json` / `kdx modules show` carry a
  `settings_collisions` row per module.

### Changed

- **The bootstrap documentation leads with uv (Astral)**, because the venv is uv's:
  `uv venv`, `uv sync --extra dev`, `uv run kdx ...`, `uv tool install korodexios-core`,
  `uv pip install "korodexios-core @ git+…@v0.2.10"`, and `uv lock` for a consumer's own
  pins, with `python3 -m venv` + `pip` kept as the documented fallback and a note for the
  PEP 668 `EXTERNALLY-MANAGED` host that has neither `pip` nor `ensurepip`. `kdx init` now
  prints `next: … && uv sync --extra dev && uv run <name> run` followed by the one-line pip
  fallback, the agent guide's verification loop runs under `uv run`, and
  `--chassis-source git` is documented as needing network plus uv at install time.

## [0.2.9] - 2026-10-25

Test-only patch: two lock assertions measured wall-clock time tighter than a shared CI
runner can deliver, which is how a Linux suite that passes on the reference machine lost
a `make check` leg on one host. The semantics stay the same - a claim that cannot take the
lock fails at once, and a claim with a timeout waits it out - only the tolerance moves.

### Fixed

- **The lock timing bounds stop measuring the runner**: `test_locks` demanded a same-name
  claim fail inside 50 ms and `test_named_locks` demanded that a 200 ms timeout measure at
  least 150 ms, so a descheduled thread on a loaded runner could fail the suite with no
  chassis defect. The bounds now carry runner-sized slack - 500 ms for a call that must not
  wait at all, a 120 ms floor and a 1.2 s ceiling for a 200 ms wait - and each assertion
  says in its message which semantic it is really protecting.
## [0.2.8] - 2026-10-25

Maintenance patch on the platform edges: the two places that reached for a POSIX-only
call now answer for their platform once, at import, so a Windows type check is clean with
no `type: ignore` left on a POSIX attribute, and a tag's release artifacts stop waiting on
hosts that only report. Nothing in the frozen surface changed shape - no new package-root
export, no changed signature, no renamed configuration key.

### Fixed

- **The instance lock and the memory probe resolve their platform at import**:
  `instance_lock` maps one private pair of calls onto `msvcrt.locking` on Windows and
  `fcntl.flock` on POSIX, and `ipc.process_memory()` reads `resource.getrusage` only where
  that module exists, so `mypy --strict --platform win32` reports no errors for a daemon
  that only ever runs there. The lock also stopped carrying a platform module reference it
  never called.

### Changed

- **A release follows the Linux bar**: the CI matrix marks a macOS or Windows failure
  `continue-on-error`, so a tag publishes its wheel and sdist once the Linux legs and the
  package audit pass instead of publishing nothing because one host went red. The
  portability hosts keep running, keep reporting, and keep their diagnostics branch.
## [0.2.7] - 2026-10-25

Maintenance and hardening patch: retention stops being a side effect of a copy, a
threaded scheduler says which task it could not stop, a malformed route declaration is
refused before it ever reaches the socket, and the distribution artifacts are audited by
the suite. Nothing in the frozen surface changed shape - no new package-root export, no
changed signature, no renamed configuration key.

### Added

- **`backup_engine` retention sweeps on its own clock**: `modules.backup_engine.prune_interval`
  (float, default `0.0`, disabled) declares an independent `auto_prune` maintenance task through
  `context.schedule()` whenever it is above `0` and `auto_prune_days` is above `0`, so archives
  age out on the retention interval even when copies are weekly, manual, or never happen at all.
  The sweep takes the same `backup_engine` named lock a copy takes, so an archive is never
  deleted beside a copy that is still landing; a sweep that finds the lock busy steps aside,
  counts the refusal, and says so in `kdx doctor` rather than reporting a failing task. The old
  inline behaviour is untouched at `0.0`. `health()` carries `prune_interval_seconds`,
  `prune_scheduled`, `prune_sweeps`, `prune_sweeps_refused`, `prune_first_due_seconds`,
  `prune_last_run_seconds_ago`, `prune_last_removed`, `prune_reclaimed_bytes`, and
  `prune_reclaimed`; `diagnostics()` answers with a `retention` row for each honest state - left
  to the copy, armed with no window to age out, no clock to run on, task withdrawn, alive and
  reporting what it took back. `backup.pruned` now carries `reclaimed_bytes` beside `days` and
  `removed`, because a retention window an operator cannot measure is a guess.
- **The scheduler reports the callback it is running**: `TaskScheduler.active_task` and
  `active_seconds()` name the task a worker is inside and how long it has been there, and
  `scheduler.stats()` gained `active_task`, so `kdx status` and `kdx doctor --json` can say who
  is holding a stop open instead of leaving the operator with a thread name.
- **The distribution audit is declared, not remembered**: `pyproject.toml` names what must never
  ship for the wheel and the sdist (`var/`, `*.log`, `*.tmp`, byte code, the dev caches,
  `.coverage`, `dist/`, environments) instead of relying on `.gitignore`, which a container that
  builds from a tarball has no way to read.

### Fixed

- **A threaded shutdown names the task it could not stop**: with `core.scheduler.threaded: true`,
  `stop(timeout)` used to report only that the `kdx-scheduler` thread was still alive. It now
  reports the callback that is still running - its name in the message, with `task` and
  `running_seconds` on the log record - and says so plainly when a live thread has no task in it,
  so a stop that overran its budget points at work instead of at a thread.
- **A stop is never answered with new work**: `run_due()` checks the stop flag again immediately
  before it launches each callback, so a task queued behind a slow one is skipped rather than
  started past the shutdown budget. Skipping is not losing: the queued task keeps its schedule
  and runs the next time the clock is open.
- **An `IpcRoute` can no longer smuggle a header**: `IpcRoute.__post_init__` refuses a path
  carrying whitespace, a CR, an LF, NUL, or DEL, and refuses a `methods` entry that trims to
  nothing or sits outside `GET`, `POST`, `PUT`, `DELETE`, `PATCH`, `HEAD`, `OPTIONS` - each with
  an `IpcError` and a hint at declaration time, so the refusal lands at registration and a
  malformed route never enters the server table.

### Changed

- **`IpcRoute` methods are normalised rather than guessed**: entries are trimmed and upper-cased,
  duplicates collapse, and an empty tuple keeps the documented `GET` default
  (`DEFAULT_ROUTE_METHODS`). What used to be a silent default - a blank entry vanishing into
  `GET` - is now a refusal, which is what the tuple said it meant.
- **The suite audits what ships**: `tests/test_packaging.py` builds the wheel and the sdist and
  refuses any `var/`, `.log`, `.tmp`, byte-code, or dev-cache entry, while requiring `py.typed`,
  the module manifests, `docs/`, `llms.txt`, `LICENSE`, and `Makefile` inside them.
- **The version moves to `0.2.7`** with the above; `docs/`, `llms.txt`, and `docs/ROADMAP.md` are
  synchronized to the patch, and `modules.backup_engine` declares 10 configuration keys.

## [0.2.6] - 2026-10-25

Maintenance patch: the four edges a running daemon and a second copy of the CLI
could find are closed. A stamp that once meant "the same folder" now means a
fresh one, a lock a killed process left behind is adopted instead of forcing a
manual delete, the control plane stops buffering an unbounded body, and a
test that leaned on POSIX mode bits now knows when the platform will not honour
them. Nothing in the frozen surface changed shape - no new export, no changed
signature, no renamed configuration key.

### Fixed

- **A same-second backup no longer clobbers its neighbour**: `STAMP_FORMAT`
  carries one second of resolution, so two runs inside one second - rapid CLI
  invocations, a sub-second schedule interval, a fast test run - planned the
  identical `dest/<stamp>` folder and overwrote each other. `build_plan()` now
  appends an incrementing suffix (`-1`, `-2`, ...) whenever `dest / <stamp>`
  already exists, so every planned backup owns a distinct, isolated destination
  directory.
- **A dead PID no longer strands the lock file**: a daemon killed by `kill -9`,
  a power loss, or an OS crash left its lock file in `var/` with the old JSON
  payload inside, and `acquire()` raised `InstanceLockError` / `LockTimeoutError`
  because the file still claimed the name, even though `holder.is_alive` was
  `False`. Both `InstanceLock` and `NamedLock` now check, after the OS-level lock
  succeeds, whether the recorded owner is gone; when it is, the lock is taken
  over, the payload is atomically rewritten with the current process, and the
  acquisition proceeds cleanly. A lock whose owner is still alive is still
  refused, because its descriptor is the one the other process actually holds.
- **An oversized IPC body is refused before it is buffered**: `_ControlHandler`
  read whatever `Content-Length` announced straight into memory, so an untrusted
  or malformed request could exhaust the daemon before any handler ran. The
  control plane now defines `MAX_IPC_PAYLOAD_BYTES` (10 MiB) and answers a body
  over the limit with HTTP `413 Payload Too Large` without reading a byte of it.
- **A permission-refusal test no longer assumes POSIX**: a test that asserts a
  write is denied by a `0o400` / `0o500` directory skips on Windows, where
  directories ignore POSIX mode bits (NTFS maps them onto the read-only flag),
  instead of failing on a platform that never honours the mode.

### Changed

- **The version moves to `0.2.6`** with the four fixes above; `docs/`,
  `llms.txt`, and `docs/ROADMAP.md` are synchronized to the patch.

## [0.2.5] - 2026-10-26

The last primitive pairing lands in shipped code: a built-in module now takes a named lock from a
task the chassis clock started. Three rough edges that only a running control plane and an editor
could find are smoothed. Nothing in the frozen surface changed shape - no new export, no changed
signature, no renamed configuration key.

### Added

- **`backup_engine` copies on the clock, under the lock**: `modules.backup_engine.schedule_interval`
  (default `0.0`, which leaves copying to the operator) declares an `auto_sweep` periodic task, and the
  copy that task starts takes the same named lock a manual `kdx backup run` takes. That is the pairing
  the roadmap asked for - `context.schedule()` and `NamedLock` proven together by shipped code - and it
  changes what a collision means: a sweep that arrives while a copy is running steps aside by
  decision of the lock, counts the refusal, and says so in `kdx doctor` rather than reporting a task
  that keeps failing. `modules.backup_engine.auto_prune_days` (default `0`, keep every copy) ages stamped
  copies out of the destination after a copy lands: only a child whose own name is a backup stamp
  is a candidate, so a folder the operator made by hand is never a backup, and the copy that just
  landed is always kept. `health()` carries `sweep_interval_seconds`, `sweep_scheduled`, `sweeps`,
  `sweeps_refused`, `sweep_first_due_seconds`, `auto_prune_days`, and `pruned`; `diagnostics()` answers with a `sweep` row
  for each of the four honest states: left to the operator, waiting for a clock, gone, running.

### Fixed

- **The discovery file is published in one filesystem step**: `IpcServer` truncated `var/chassis.ipc`
  in place, so a reader that polled the file during boot - `kdx status`, an external health check -
  could find zero bytes, fail to decode them, and conclude the daemon was dead. The payload now
  lands in a `0600` sibling the process owns and is renamed into place with `os.replace()`, so a reader
  finds a complete announcement or the previous one, never a half-written one.
- **A socket that closes during teardown stops raising**: stopping the control plane closes the
  listening socket while a worker thread may still be answering a client, and `BrokenPipeError`,
  `ConnectionResetError`, or an `OSError` carrying `EBADF` escaped the handler to stderr. The handler
  recognises those endings, ends the connection, and records one line - `debug` while the chassis is
  stopping, `warning` while it is still running. A fault that is not a socket is still left to rise:
  `kdx doctor` loses no sleep over a peer that hung up, and nobody hides a real bug.
- **A locks scan answers with locks**: `AppPaths.named_lock_files()` and
  `NamedLockRegistry` listed any file ending in `.lock`, so an editor's `.backup.lock` swap file, a dot
  file, and a stray `notes:bad.lock` appeared to `kdx doctor` as held or stale names. Both scans now ask
  `lock_name()` whether the stem is a name a lock could have written, and refuse the artefacts.

### Changed

- **Module counters describe the run the operator is looking at**: a chassis that re-initializes
  `backup_engine` starts counting again, so `runs`, `refusals`, `sweeps`, and `pruned` are today's numbers and
  `kdx doctor` never blames yesterday's refused copy on today's.

## [0.2.4] - 2026-10-26

The supervision dogfood closes: a shipped built-in module now runs a worker thread the
chassis watches, joins on shutdown, and can report when it dies. Two edges that only a
running system could find are fixed, and the coverage ratchet moves up a point. Nothing in
the frozen surface changed shape - no new export, no changed signature, no renamed
configuration key.

### Added

- **`system_info` samples the load average on a watched worker**: the module starts a
  `kdx-system-info-load` daemon thread that reads `os.getloadavg()` on an interval, caches the
  reading, and publishes `system.load.sampled`. It reports that thread through `workers()`, so for
  the first time `WorkerSupervisor`, `core.worker.lost`, and `kdx doctor` are pointed at shipped code
  rather than a test fixture: a sampler that stops on its own moves `system_info` to `failed` the
  way the roadmap always claimed it would. Two scoped keys control it - `watch_load` (default
  `true` where the platform has a load average, `false` where it does not) and `load_interval`
  (default `5.0` seconds, clamped) - and a platform that cannot answer the reading parks the
  watcher with one warning in the log instead of spinning a thread that reads nothing.

### Fixed

- **A scheduled task may withdraw itself mid-sweep**: a callback that called `unschedule()` on
  its own name, or on a neighbour, was acting on tables the running sweep was still reading.
  `run_due()` now takes its list of due tasks as a snapshot with the guard held, calls each
  callback with the guard released, and skips a task an earlier callback withdrew or replaced -
  so self-cancellation is a decision the sweep honours, not a missed beat, and `tasks()`,
  `task()`, `pending()`, and `next_due_in()` answer from an atomic copy even while the scheduler
  thread and a CLI thread both reach for the same tables.
- **The control plane means its own `Connection: close`**: `_ControlHandler` sent the header
  without setting `close_connection`, so an HTTP/1.1 client that offered keep-alive got its
  answer and then waited on a socket the chassis was never going to reuse. The handler sets the
  flag on every response: one request, one answer, one closed socket - a keep-alive client can
  hang up now instead of timing out.
- **The built-in modules report the state they are in**: `backup_engine` and `system_info` overrode
  `start()` and `stop()` without the base hooks, so a running module answered `initialized` to
  `health()`, `kdx doctor`, and `kdx modules show`, and a stopped one never answered `stopped`. Both
  call `super()` now, which is also what makes a supervision finding readable: a module whose
  worker died is `failed`, not a module that never started.

### Changed

- **The coverage floor moved from 86 to 87.**: the ratchet is one point under the measured
  total, `v0.2.3` measured 87.63%, so `COVERAGE_FLOOR` in the `Makefile` and the working agreement now
  read `87` and a new untested branch fails the bar.
- **`system_info` speaks for itself in `kdx doctor`**: the module declares `diagnostics()` - the
  configured disk path and the watcher thread, alive, parked by configuration, parked for the
  platform, or stopped - and its `health()` block carries `watch_load`, `load_interval_seconds`,
  `load_reads`, `load_average`, and `load_watcher`. Counters describe the current run: a chassis that
  re-initializes the module starts counting again.

## [0.2.3] - 2026-10-26

The last built-in habits move to chassis primitives, and the rough edges found by running
them are smoothed away. Nothing in the frozen surface changed shape - no new export, no
changed signature, no renamed configuration key.

### Fixed

- **Windows `SIGBREAK` exits 130**: `ExitCode.from_signal()` computes `128 + signum`, and `SIGBREAK` is
  `21` on Windows, so an interrupt that behaves exactly like Ctrl+C left the process with `149`.
  The coordinator records it as the `SIGINT` number now - one gate, one exit code - while the log
  line still names the signal that actually arrived. Where the platform has no `SIGBREAK` the
  mapping is a no-op, so no number is claimed for a signal that does not exist.
- **Relative `--config` and `--env-file` are anchored to `--home`**: the CLI resolved a relative path
  against the current working directory and path discovery asked `.is_file()` on that answer, so
  `kdx --home /srv/app --config kdx.yml` from another directory reported a file that does exist. A
  relative project file is now joined to the resolved root exactly once, an absolute path is
  used exactly as given, and the error names the path under the root that was really read.
- **A JSON log field keeps its type**: `JsonFormatter` ran every structured kwarg through
  `_shorten()`, so `"copied": "12"` reached the shipper and a filter had to parse strings. Scalars,
  mappings, and sequences keep their JSON types now; only what JSON cannot hold - a `Path`, an
  exception, a custom object - is shortened to text.
- **A named lock that cannot write its payload withdraws the claim**: the payload write
  swallowed the `OSError` after the `flock` succeeded, leaving a handle that reported `held=True` over a
  lock file naming nobody. The descriptor is released and the error re-raised, so the next
  acquirer starts from a clean claim.

### Added

- **`backup_engine` guards each run with a named lock**: the module takes `backup_engine` through the
  chassis lock primitive before it copies, so a scheduled sweep and a manual `kdx backup run` never
  write one destination at the same moment. The refused run raises `BackupError` naming the lock
  ("another backup is running: named lock 'backup_engine' is busy") with a hint, `kdx backup run`
  answers with exit `1` and that hint instead of a traceback, and `kdx doctor` grows a `lock` row once a run
  has stepped aside. The lock file stays behind with its payload, so `kdx doctor` can say who is
  copying right now.
- **`LockTimeoutError` is a real export**: the guide told module code to import it from
  `korodexios_core` and `korodexios_core.kernel`; the name is in both `__all__` lists now, so the documented
  import is the one that works.

### Changed

- **`heartbeat` ticks on the chassis clock**: the manual `threading.Thread` and its `_beat_loop` are gone,
  replaced by one `ticker` task scheduled through `context.schedule()` on the module interval. The
  built-in owns no thread, so `workers()` reports nothing, worker supervision has no thread to
  watch, and shutdown has nothing to join - stopping unschedules the task, so a stopped chassis
  leaves no ticker behind. `heartbeat status` and `health()` speak the same language now: `ticker`
  `scheduled`, `ticker runs`, and `ticker errors` replace `thread alive`, and `kdx doctor` answers whether the
  ticker is alive, parked after N ticks, or failing.

## [0.2.2] - 2026-10-26

A hardening and dogfooding patch on the core API `v2` line: three edge-case defects
closed, Windows path normalisation in static mounting made strict, and the built-in
proof modules finally eating their own dogfood. Nothing in the frozen surface changed
shape - no new export, no changed signature, no renamed configuration key.

### Fixed

- **Named-lock race**: `NamedLockRegistry.hold()` inspected the registry outside its guard
  and reserved inside it, so two threads could both pass the check and then race into
  `acquire()` - paying a timeout for a collision that was already decided. Inspection and
  reservation now happen in one guarded step: the loser of a same-name `hold()` raises
  `LockTimeoutError` immediately, and a claim that fails leaves no reservation behind.
- **Static mounts on Windows paths**: `IpcStaticMount.resolve()` unquotes the subpath before
  validating it (`%5c`, `%2e`, `%3a` are separators and modifiers, not file names), folds `/` and `\` to
  one separator, refuses Windows drive letters, alternate data streams
  (`report.txt:Zone.Identifier`), reserved device names (`NUL`, `nul.txt`, `com1.log`), and a
  stray NUL byte, and verifies containment on the resolved path - with a case-folded
  second look on case-insensitive filesystems, so a legitimate request is never
  answered with a spurious 404.
- **Per-tick platform probe**: `sys_is_linux()` no longer imports `platform` and calls
  `platform.system()` for every memory reading (one per status snapshot and heartbeat tick);
  the answer is cached in `IS_LINUX` from `sys.platform` at import.
- **Scheduler bookkeeping**: a task's `last_error` is capped at `MAX_ERROR_LENGTH` (500) characters,
  marked with `…`, because the traceback belongs in the log, and `unschedule()` now purges the
  task table, the declaration order, and the suffix bookkeeping with the task. A number
  the scheduler handed out is not recycled while another task of the same base is live,
  so `sweep-2` in an old log line is never a different task, and `MAX_NAME_SUFFIX` bounds the
  numbering instead of letting it grow quietly.

### Added

- **The built-in proof modules declare the v2 hooks themselves**, which is how the
  contract gets proven: `backup_engine` declares all seven of its scoped keys (`source`, `dest`,
  `include`, `exclude`, `max_size`, `dry_run`, `follow_symlinks`), reports whether its source tree is
  readable and its destination writable, and serves `GET /api/v1/backup/plan`; `heartbeat`
  declares `interval` and reports whether its ticker thread is alive while the module is
  running; `system_info` declares `disk_path` and `include_cpu_model` and serves
  `GET /api/v1/system/snapshot`. `kdx config check` validates three module schemas out of the
  box, and `GET /api/v1/schema` answers the two new routes.
- Nineteen regression tests: `tests/test_locks.py` (reservation, threaded claim races),
  `tests/test_v022_dogfood.py` (declarations, `kdx config check`, the live schema route), new
  cases in `tests/test_ipc.py` (Windows-style traversal) and `tests/test_scheduler.py` (the
  bounds), and updated expectations for the built-in schemas in `tests/test_cli_v2.py`.

### Changed

- `kdx config check` prints `backup_engine: 7 keys`, `heartbeat: 1 keys`, and `system_info: 2 keys` under
  `"Module configuration schemas"` instead of `"no module declares a configuration schema"`.
## [0.2.1] - 2026-10-25

A maintenance patch on the core API `v2` line: two defects found during downstream production
integration, and one exit-code invariant made explicit. Nothing in the frozen surface
changed shape - no signature, no route, and no configuration key was renamed or removed.

### Fixed

- **Subkeys under a mapping default are valid paths**: `core.env.aliases` - and any
  mapping-valued chassis key, derived from the defaults table rather than hard-coded - is
  read as a namespace, so `core.env.aliases.LEGACY_RUN_MODE` no longer fails
  `kdx config check` with exit `3`. A malformed subkey (`core.env.aliases.`) and a deeper path
  stay unknown, so a real typo still surfaces.
- **The `did you mean` answer is scoped to the key it names**: a typo inside a module
  namespace is suggested against that module's own keys
  (`modules.heartbeat.intervl` → `modules.heartbeat.interval`), an unloaded module suggests only a
  near namespace (`modules.backup.root` → `modules.backup_engine`), and an unrelated loaded module
  is never dragged in as the suggestion.
- **Hook ordering in inspection commands**: `kdx doctor` and `kdx modules show` initialize the
  discovered modules before asking `diagnostics()` or `health()`, so a module that reads its
  configuration, paths, or logger in those hooks no longer answers `ModuleContractError`:
  `used before init(context) ran`. The registry collects the declarative hooks
  (`config_schema()`, `ipc_routes()`, `static_dirs()`, `diagnostics()`) again once `init(context)` succeeded, so
  `kdx config check`, `kdx doctor`, and the control plane see the module's real declarations, and
  the expected first pass is logged at debug level instead of as a boot error. A module
  that needs its context answers those hooks with an empty or baseline report until then.

### Added

- **Verdict exit codes are part of the CLI contract**: `main()` returns the integer a command
  handler produced, so `kdx <module> <command>` may exit `4` (or `42`, `77`) and a deployment script
  branches on it; only the chassis' own failures map to `ExitCode`. Asserted end to end in
  `tests/test_patch_v021.py` and documented in `docs/CLI_REFERENCE.md`.
- Eleven regression tests cover the three fixes: alias subkeys through `kdx config check`,
  suggestion scoping, pre-init hook resilience, the collected-again-after-init path, and
  exit-code pass-through.

## [0.2.0] - 2026-10-22

Core API `v2` in production: an additive hardening pass that turns the chassis into a
daemon an operator can leave running. Nothing in the frozen surface changed shape - every
capability below is a new export, a new flag, a new route, or a new *optional* module
hook.

### Added

- **Single-instance lock**: `InstanceLock` claims `var/chassis.lock` in the state
  directory before any module starts; a second daemon on the same root raises
  `InstanceLockError` naming the live holder (pid, label, host, port, uptime) instead of
  binding a fallback port nobody asked for. `--instance-lock`/`--no-instance-lock`,
  `core.instance.lock`, and `kdx doctor` reporting.
- **Configuration reload without exit**: SIGHUP (POSIX) and `POST /api/v1/reload` re-read
  the layers, publish `core.config.reloaded` with the changed keys, and call each module's
  optional `on_config_reload(config)`. `kdx reload` is the client.
- **Command delegation**: `POST /api/v1/rpc` runs a registered module command inside the
  running daemon; `kdx rpc COMMAND` and `kdx --remote COMMAND` are thin clients that never
  boot a second chassis loop.
- **Declarative control-plane routes**: `IpcRoute(path, handler, methods, auth, module)`
  from the optional `ipc_routes()` hook or `chassis.register_ipc_route()`. Core paths are
  reserved at registration, and `GET /api/v1/schema` lists the module routes a client can
  expect.
- **Declarative module configuration schemas**: `ConfigSchema`, `ConfigField`,
  `ConfigKind`, and `ConfigIssue` from the optional `config_schema()` hook, validated at
  boot and by `kdx config check` (exit `3` on a violation, machine-readable with `--json`).
- **Secret hygiene**: `LayeredConfig.as_dict(redact=True)` masks secret-shaped keys with
  `***redacted***`; `kdx config show` masks by default and `--reveal` shows the value.
- **Environment aliasing**: `core.env.aliases` and `kdx --env-alias NAME=core.key` map a
  legacy variable onto a dotted key, with provenance `environment alias NAME`; a real
  `KDX_*` value always outranks the alias.
- **Managed asyncio loop**: `AsyncRuntime` runs one event loop on a named daemon thread
  (`--asyncio`, `core.async.enabled`); `context.submit_async()` returns a
  `concurrent.futures.Future` and `context.run_async()` falls back to a private loop, so
  module code never branches on the option.
- **Worker supervision**: `WorkerSupervisor` watches the threads modules declare through
  the optional `workers()` hook; the first death moves the module to `failed` in health
  reports and publishes `core.worker.lost` once per worker.
- **Module-contributed diagnostics**: the optional `diagnostics()` hook returns
  `DiagnosticCheck` objects; `kdx doctor` prints them next to the chassis' own checks and
  exits `1` when one is an `error`.
- **Path roles and injection**: `core.paths.state_dir` and `core.paths.data_dir` relocate
  the writable roles and `Chassis.create()` prepares them before any module starts;
  `ChassisOptions.config` accepts an already-resolved `LayeredConfig`.
- **Optional-dependency hints**: discovery records a module skipped for a missing
  importable as `DiscoveryOptional`, so `kdx doctor` says which extra to install.

### Added

- **Arbitrary-depth command nesting**: `CliCommand.subcommands` nests as deep as a CLI
  needs, and one tree drives the argparse surface, the wizard menus, and rpc:
  `CliCommand.walk()/find()/depth/leaves` describe it, `ArgparseSurface` renders it, and
  `POST /api/v1/rpc` dispatches `kdx db index rebuild` with the same walker, naming the group
  that has no such child. `CliArgument.required` is honoured for options (a missing option
  exits `2`) and refused for `store_true`, `count`, and `*_const` actions, and a positional
  `default` reaches argparse only when it is not `None`.
- **Custom control-plane content types**: a route handler may return `bytes` (labelled from
  the route's `content_type`, else from the path extension), a `str` with a declared
  non-JSON type (`text/html`, `text/css`, `application/javascript`, …), or an
  `IpcResponse(body, content_type, status=200, headers=())` that owns all three;
  `IpcResponse.text()/.html()/.file()` and `guess_content_type()` cover the common shapes, and
  `/api/v1/schema` reports `content_type` for every route.
- **Static directories on the control plane**: `chassis.register_static_dir(route_prefix,
  directory_path)` - or the optional `static_dirs()` hook - serves a module's files on the
  chassis port with index names, `Cache-Control`, a weak `ETag` with `304`, `HEAD` without a
  body, `405` for writes, opt-in `auth=True`, and a traversal guard that reads nothing above
  the mounted directory. `core.ipc.static` gates publication.
- **Named locks**: `Chassis.acquire_lock(name, timeout=0.0, blocking=True, metadata=None)`,
  `with chassis.lock(name)`, `context.paths.lock(name)`, and `NamedLockRegistry` over
  `var/locks/<name>.lock`: non-blocking, bounded, or blocking acquisition, `LockTimeoutError`
  naming the live holder, stale-owner detection for files left by a dead process, and
  `release_all()` as part of shutdown.
- **Durable project storage**: `core.paths.durable_dir` (default `data/`) is the project
  role, kept apart from the ephemeral `state_dir`: `paths.durable_dir`,
  `with_durable_dir()`, `durable_module_dir(name)`, and `context.paths.durable_dir`.
- **Periodic task scheduler**: `context.schedule(interval_seconds, callback, name=,
  first_delay=, repeat=, module=, run_now=)` and `TaskScheduler` (`run_due`, `run_task`,
  `unschedule`, `stats`). Tick-driven by default so tests need no sleeps;
  `core.scheduler.threaded` moves it to a named thread; a failing task is counted, logged,
  published as `core.task.failed`, and reported by `kdx doctor`; every task stops inside
  `core.lifecycle.stop_timeout`.

### Changed

- Naming purge: the console installs two entry points (`kdx`, `korodexios`); the
  `korodex` alias, the `KORODEX_` environment prefix, the `korodex.yml` config
  candidates, and the `.korodex-root` marker are retired.
- Module manifests are `kdx_module.toml`; the rotating log file defaults to
  `var/log/kdx.log`; the control-plane token header is `X-Kdx-Token`; loggers
  live under `kdx.*`; the internal record attribute is `kdx_fields`.
- Public API renames, moving the core API from `v1` to `v2`: `KorodexError` to
  `KorodexiosError` and `KorodexLogger` to `KorodexiosLogger`.
- `kdx doctor` grew "Instance and concurrency" and "Diagnostics" sections, reports the
  daemon behind the discovery file, and exits `1` for a failed module or an error
  diagnostic; `doctor --json` carries `instance`, `async`, `supervision`, and
  `diagnostics`.
- `kdx config check` reports module schema findings next to unknown keys and exits `3`
  for either class of problem.
- The control-plane token compare is constant-time (`hmac.compare_digest`).
- Coverage ratchet raised to 84% (measured 85% across 320 tests), then re-raised to 86%
  (measured 87% across 405 tests) with the new primitives under test.
- `kdx doctor --json` and `kdx status` gained `scheduler`, `locks`, and `static` sections;
  `context.as_dict()` gained `scheduler` and `locks`.
- `/api/v1/schema` gained `content_type` per route and a `static_mounts` list; the contract
  `schema` version stays `1` because the change is additive.

### Added

- `GET /api/v1/schema` on the control plane: the machine-readable contract
  (routes, auth flags, response fields), versioned by `IPC_SCHEMA_VERSION`.
- Global CLI flags for the remaining core settings: `--tick-interval`,
  `--stop-timeout`, `--ipc-timeout`, `--no-ipc`, `--allow-anonymous-shutdown`,
  `--logs-poll-interval`, `--log-max-bytes`, `--log-backup-count`, `--cli-width`,
  `--confirmations`/`--no-confirmations`, `--no-autodiscover`,
  `--enable-module`/`--disable-module`, and `--name`.
- Per-module READMEs, this changelog, and `.gitignore` coverage for
  `kdx.local.*` and `korodexios.local.*`.

### Fixed

- Windows portability of the memory probes: `os.sysconf`, `os.getrusage`, and
  `os.RUSAGE_SELF` exist only on POSIX, so page size and physical memory now
  resolve through `korodexios_core.units` helpers with an explicit fallback
  (4 KiB page, `unavailable` source) instead of bare attribute access that the
  Windows platform check rejects.
- CI: the Windows type-check step published nothing because the runner starts
  bash with `-e`; the mypy status is captured before errexit ends the step, and
  the output is published on the `ci/windows-mypy` branch.
- `kdx rpc` and `kdx reload` no longer print nothing when no daemon answers:
  `IpcDiscovery.load()` returns `None` for a missing discovery file, and both
  commands say so and exit with a hint.
- Command collection is a kernel lifecycle step, not a CLI side effect:
  `Chassis.initialize()` collects each module's `register_cli` tree into a headless
  surface, so `registry.commands()` is populated at boot and `POST /api/v1/rpc` answers
  an embedded daemon that never imported `cli/entry.py` (it used to answer `404`).
  `collect_cli(surface)` now replays the recorded commands instead of calling the hook
  twice.

## [0.1.0] - 2026-10-20

Production release of the chassis: microkernel lifecycle, layered configuration
with provenance, structured logging, the event bus, module discovery and the
registry, signal-safe shutdown, the argparse CLI with the rich wizard, the
built-in proof modules (`heartbeat`, `system_info`, `backup_engine`), the
loopback-by-default IPC control plane, the `kdx init` project seed, and the
3-OS x 3-Python CI matrix.
