# CLAUDE.md - kdx-core

@AGENTS.md

Everything in AGENTS.md (commands, layout, rules, versioning, verification) applies. This file
adds what AGENTS.md does not say: the owner's working preferences and the project state.
Keep it short: per-release history goes to `CHANGELOG.md`, not here.

## Project in one line

Headless microkernel chassis that seeds every kdx project. Python >= 3.11,
runtime deps only PyYAML, rich and cryptography. Console entry point: `kdx`.
Version lives in `src/kdx_core/version.py` (single source of truth).

## Working preferences

- **Terminal first.** Every capability must be fully usable from the `kdx` CLI (with
  `--json` where it fits). The web console (`kdx ui`, `modules/web_console`) is only
  an add-on layer, never the only way to do something. Audit new work for GUI-only
  paths before calling it done.
- **No TUI.** A Textual/TUI front end is explicitly not wanted.
- **Language (this project only).** The owner writes in Slovak; reply in Slovak. Every file
  of the project is English, with no exception: code, diagnostics, machine payloads, CLI text,
  public docs and internal notes. Slovak lives only in the translation catalogues and other
  deliberate i18n content (installer texts, language names, test data). Do not copy this to
  other projects.
- **i18n.** Language service `kernel/i18n.py` (stdlib only, reads `.po` directly), config key
  `core.locale`, catalogues in `src/kdx_core/locales/` (sk is reviewed; cs, de, es, fr,
  pl are machine translations), CLI `kdx locale show|list|set|check|extract|add|todo|apply`,
  web domain `kdx-web`. Rendering helpers (`print_section`, labels, table headers,
  static `write_line`/`write_status`, `help=`) are translated centrally; dynamic text needs
  `_t(request, "... {field}", field=x)` or `context.translate()`. After adding or changing UI
  text run `kdx locale extract`, then fill the new `msgstr` lines in `locales/sk/kdx.po`;
  `make check` fails when the template is stale or `sk` is incomplete. Translate only what a
  person reads; never command/flag names, `--json`, logs, stderr, exit codes, the
  `[✓] [?] [!] [i]` tags or config keys. Never `git checkout` the locales folder to undo an
  extract: it discards the branch's translations.
  The web domain is kept by hand: never run `kdx locale extract --domain kdx-web`, it drops the
  texts that live in the JavaScript. Add new ones to `kdx-web.pot` and every `kdx-web.po`.

## Releasing (owner's decision, 2026-11-30, versioning 2026-12-09)

- **One release per request.** When work the owner asked for is done and `make check` passes,
  bump the version, merge into `main` and push `main`; wait until CI on `main` is green, only
  then tag and push the tag (decided 2026-12-22); then report in a few plain sentences. CI builds
  the release from the tag, and a published tag is not moved, so a fault has to show before it.
- **`make check` in one process, exit code read.** Tests split into parallel parts are fine while
  working, but they miss tests that influence each other; `v0.16.0` failed in CI that way.
- The phases of one request are commits on its feature branch, not releases of their own: a
  plan of six phases ends in one version, not six.
- **Number by AGENTS.md "Versioning"** (MAJOR.MINOR.PATCH, 0.x rules). A release that only
  touches docs, tests or CI gets no version at all.
- A macOS CI job that got no runner is GitHub's capacity, not a fault.
- Still ask: force push, deleting or moving a published tag or branch, changing CI or release
  rules, `kdx proposal send`, and releasing anything the owner did not ask for or only called
  an idea.
- Never run `kdx service install` (registers a logon task on the owner's machine);
  offer it, do not do it unasked.
- Never commit control-plane users or the audit log (see commit f78f747); keep
  `var/` and runtime state out of git.

## Current state (2026-12-23)

- Since `0.20.0` a `v*` tag also publishes to PyPI (job `pypi`, on while the repository variable
  `PUBLISH_TO_PYPI` is `true`; the owner approves it in the environment `pypi`). A version there can
  never be replaced: tag only what is finished.
- Latest release: see `CHANGELOG.md`. The core got its present name in `0.17.0`.
- Open, owner decides: macOS back as a release bar (`docs/ROADMAP.md`, "Open: macOS as a
  release bar"; job `portability` runs macOS and Windows but holds no release);
  local CI on own hardware is only an idea.
- Not done on purpose: a lazy package `__init__` (would speed only `--version`-like calls).
- Decided: `core.ui.console_role` is `viewer` by default, so a viewer sees the console and its
  events until the owner of a project raises it; the CLI's PyYAML import coupling stays.

## Environment notes

- Where the development machine is and where the internal notes live is in
  `CLAUDE.local.md`, which git ignores: no host, address or private repository is named in
  this repository (`tests/test_no_downstream_names.py` guards it). Other projects install
  the core from GitHub, never from a development checkout.
- The repo has a local git identity (`.git/config`).
- Lessons: run `mypy` and the tests on Linux before a release (`make typecheck` also checks
  win32 and darwin); Windows-only code is type-checked, not run - say so. On a shared test
  host never kill processes or containers that are not your own; `kdx container fix` is the
  only thing that touches system ids and it always asks first.
