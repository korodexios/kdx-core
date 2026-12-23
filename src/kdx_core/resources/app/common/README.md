# @TITLE@ - web app

@FRAMEWORK@ + TypeScript + Vite (GUI tier `@TIER@`). It is a client of the chassis control plane (`/api/v1/*`): it reads
`/api/v1/ui/manifest` and draws the same frame as the built-in shell (`kdx ui`): a strip of areas
on the left (Home, one per module that declares a `[ui]` table in its `kdx_module.toml`, Settings),
the area's screens beside it, the chosen screen in the middle and a status bar below
(docs/AGENTS_GUIDE.md section 8.1). Nothing here holds core logic.

## Commands (package manager: @PM@)

```bash
@INSTALL@          # once; commit the lockfile it writes (CI installs exactly that)
@RUN@ dev          # http://127.0.0.1:5173, proxies /api to the daemon (KDX_DAEMON overrides)
@RUN@ typecheck
@RUN@ test         # Vitest, jsdom: no browser, no daemon
@RUN@ build        # web/dist, served by the daemon at /app/ once built (module web_app)
@RUN@ e2e          # Playwright against a real daemon; headless unless PW_HEADED=1
```

Open the app with the token in the URL fragment: `kdx ui` prints such a link, or use
`http://127.0.0.1:5173/#token=<token from var/chassis.ipc>`. The fragment never reaches a server
and is removed from the address bar at once; without it the app shows a sign-in form.

## The shared client (`src/kdx/`)

Every app tier (`react`, `vue`) carries the same framework-neutral client; only the panel
drawing differs. Keep project code out of it, so a newer core can replace it as a whole.

- `api.ts` - `api()`, `manifest()`, `prefs()`, `catalog()`, `whoami()`, `locales()`; one request
  path for everything.
- `frame.ts` - the frame without a framework: `declaredAreas()` and `visibleAreas()` (the
  person's names, order and hiding over Home, the modules and Settings), `startArea()`, the deep
  link `#/<area>/<panel>`, `loadTheme()` and `applyLook()` (the daemon's `--kdx-*` theme tokens,
  accent colour, density, text size), `contrast()`, `upTime()`.
- `counts.ts` - bubbles: `pollCounts()` asks the `counts` routes every 15 seconds (not in a hidden
  tab; a route that fails is asked less often), `bubblesOf()` and `ribbonBubble()` say what to draw.
- `states.ts` - rows by state: `valueState()`, `sortRows()`, and the person's colour and order of a
  table (`viewOf()`, `viewChange()`: `layout.views` of the shared preferences).
- `statelook.ts` - the colour and icon of each state with the person's own colours (`applyStates()`).
- `rowactions.ts` - the buttons of a table row: `when`, `{column}` in `args`, a form filled from the row.
- `technical.ts` - ids, ETags and hashes under "Technical details" (`splitTechnical()`,
  `showToEveryone()`); `keepConsole()` tells it what the manifest and the sign-in said.
- `testing.ts` - a made-up daemon for the tests of your own screens; it is never in the build.
- `auth.ts` - who the app is: the `X-Kdx-Token` header (sent only while a token is held), the
  HttpOnly session cookie (`core.ipc.ui_token_cookie`), or nobody. A 401 to a request that
  carried the header drops that token and retries once on the cookie. Inside an `embed` panel
  it asks the host once (protocol v1, `kernel/ui_embed.py` of the core); `serveEmbed()` is the
  host side for embed panels this app draws.
- `events.ts` - `events()` streams `/api/v1/ui/events`; `onTopics()` is what a panel's
  `refresh_on` uses (one shared stream).
- `reader.ts`, `reader.css` - the `reader` panel without a framework: rows, filter, the open item in the
  address (`#/<area>/<panel>/<item>`); the drawing is `ReaderPanel.vue` or `reader.tsx`.
- `pages.ts`, `search.ts` - what the `pages` and `search` panels add to it: the structure and its path, the
  question and its marked words.
- `markdown.js` - Markdown as DOM nodes; HTML in the text stays text, nothing is loaded from outside.
- `media.ts` - `kind = "media"` cells: the path itself with the cookie, a blob with a header.
- `schema.ts` - written by `@SCRIPT@ ui types --out web/src/kdx/schema.ts` from the live
  daemon's `/api/v1/schema`; a removed route then fails the type check.

## Testing

Headless first. `kdx ui doctor --json` says whether this machine has a browser and a display.
`PW_CHANNEL=chrome` (or `msedge`) uses an installed browser instead of a Playwright download
(`npx playwright install chromium`); `PW_HEADED=1` opens the window when there is a display.

## Known limits (also in `kdx ui guide`)

- A form offers the choices the command declares; `choices_from` (choices read from a route) is drawn
  only by the built-in shell, the app shows a text field. A click on a row opens no inspector here:
  declare `detail` on the table and the row gets a "Details" button.
- The app and the built-in shell share one set of preferences: Settings here changes the theme,
  accent colour, density, text size, language, status colours and bubbles, names beside the icons, the areas' names, order
  and visibility and where the app opens (the same as `kdx ui look`, `kdx ui menu`,
  `kdx ui theme set`). Hiding single screens, favourites and own buttons are edited in `kdx ui`
  or with `kdx ui menu`; the app shows the favourites on Home.
- `vite.config.ts` proxies `/api` to the daemon (`vite.daemon.ts`, `KDX_DAEMON`); a request from
  this dev or preview server is passed on with the daemon's origin, one from any other page is
  still refused by the daemon.
- npm, pnpm 12 and bun 1.4 were verified on Linux (install, typecheck, component tests); the
  core's own tests run none of them, so run `@RUN@ typecheck && @RUN@ test` first. With pnpm,
  `pnpm-workspace.yaml` allows esbuild's build script, which newer pnpm refuses otherwise.
- A newer npm may block the esbuild install script. If vite fails with an esbuild error, run
  `npm install-scripts approve esbuild` and install again.
- `@RUN@ e2e` starts the daemon with `uv run @SCRIPT@ run`: run `uv sync --extra dev` in the
  project root first.

## Extending

- A new module needs no code here: declare `[ui]` panels and they appear.
- To draw one panel yourself, call `overridePanel("<module>.<panel>", Component)` from
  `@OVERRIDES@`.
- The person's saved choices (names, hidden areas and panels, order, look, start area,
  favourites, remembered form values) come from `/api/v1/ui/prefs` (`kdx ui prefs`); keep
  per-person state there, not in code.
- The look lives in `src/styles.css`: it uses only the daemon's `--kdx-*` tokens, so a theme in
  `<project>/themes/` changes the app and the built-in shell alike.
