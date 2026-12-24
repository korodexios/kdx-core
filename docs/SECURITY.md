# Security

One setting decides how much the core protects on its own; nobody has to pick a cipher, a
key file or a timeout. This page says what each level does, where keys live, how people and
machines sign in, and what to do when a machine moves, a key is lost or a backup must come
back. `kdx doctor` checks all of it and names the one command that fixes each finding.

## The level

```bash
kdx config set core.security.level strict      # basic | standard (default) | strict
```

| | `basic` | `standard` | `strict` |
| --- | --- | --- | --- |
| console session ends after this long idle | 30 days | 30 days | 7 days |
| console session key replaced every | 90 days | 30 days | 7 days |
| a user token unused this long is switched off | never | 90 days | 30 days |
| old token keeps working after `kdx users rotate` | 7 days | 7 days | 1 day |
| config secrets sealed in `kdx.local.vault` | no | yes | yes |
| secrets in queued task payloads sealed | no | no | yes |
| backups encrypted (age) | no | no | yes |

Changing the level takes effect at once and can be undone: going to `basic` moves the sealed
secrets back into `kdx.local.yml`, going to `standard` or `strict` seals them again. The
level read from the configuration is shown by `kdx status` (`security` line); a value that
is not a level runs as `standard` and `kdx doctor` warns.

## Keys and where they live

**The master key** encrypts the secret vault. It is made the first time a secret is sealed
and kept by the best store the machine has, in this order:

| Store | Where | Note |
| --- | --- | --- |
| `systemd-creds` (Linux) | `~/.config/kdx/<name>.cred` | sealed to this machine and user; cannot be copied elsewhere |
| DPAPI (Windows) | `%APPDATA%\kdx\<name>.dpapi` | sealed to the Windows user; tested in CI on Windows |
| Keychain (macOS) | login Keychain, marker `~/.config/kdx/<name>.keychain` | tested in CI on macOS |
| file | `~/.config/kdx/<name>.key` | owner-only (0600) in an owner-only folder |

`<name>` is the project folder's name. The file that exists says which store holds the key;
nothing is configured. `kdx status` shows the store and path.

**The backup key pair** (strict only) is made by the first backup: the public recipient
`~/.config/kdx/<name>.backup.pub` and the identity `~/.config/kdx/<name>.backup.key`. A
backup run needs only the public one. The identity's 32 bytes are also the **recovery
phrase** that `kdx backup key` shows - write it down away from the machine; `kdx doctor`
asks for it until it was shown once.

**The session key ring** (`data/session.key`, owner-only) signs console sessions. It is
replaced on the level's schedule; the previous key keeps checking older sessions for one idle
period, so nobody is signed out by a rotation. It is never copied into a backup.

**The owner key** (`data/owner.key`, owner-only) signs the sessions of the built-in `owner`
(the shared token), so a restart with a new token does not sign the owner out. It is never
copied into a backup either; deleting it (then restarting) signs the owner out.

Both key files are plain owner-only (0600) files, not encrypted: unlike the config secrets
they are not sealed in the vault at any level. What protects them is the file permissions (and
the owner-only `data/` folder): anyone who can read files as the daemon's user can mint
console sessions with them - and could read the token and the vault key as well.

## What is encrypted, what is not

- **Config secrets** - any key `is_secret_key` names (`token`, `password`, `api_key`, a key a
  module declares `secret=True`) - at `standard` and `strict`: `kdx config set` and the web
  console's settings form write them sealed (AES-256-GCM, the key name bound as associated
  data) into `kdx.local.vault` beside `kdx.local.yml`. `kdx config set KEY --stdin` reads the value
  from a pipe (or asks without echo), so it is in no process list and no shell history. Modules
  read them as before. Secrets
  typed into `kdx.local.yml` by hand are reported by `kdx doctor`; `kdx secrets seal` moves
  them. `kdx secrets list` shows which keys are sealed (never the values).
- **Backups** at `strict`: every file of a copy is an age v1 file (`<name>.age`, X25519,
  ChaCha20-Poly1305). The stock tool opens them: `age -d -i <name>.backup.key FILE.age`.
- **User tokens** are stored as SHA-256 hashes only (`data/users.json`); console passwords as
  scrypt hashes with a random salt each.
- **Queued task payloads** at `strict`: a value under a secret key is stored sealed in the
  queue file and opened only when a worker claims the task.
- Not encrypted: the rest of the queue, the audit log, logs and the rest of `data/`. They are owner-only
  (folders `var/` and `data/` 0700; the queue database with its `-wal`/`-shm` files 0600) and
  hold no secret by design. Values under secret keys are masked in events, and in queue views for
  roles below operator; an operator, who runs the tasks, reads payloads as they were sent.

## People: signing in to the console

`kdx ui` opens the console with a **one-time code** in the address (`#login=...`, 60 seconds,
single use); the page trades it for an HttpOnly, SameSite cookie and the address is clean.
No token is ever put in a URL. For another person or another device:

```bash
kdx ui link --user jana                 # prints a link with a fresh one-time code
kdx ui link --host 192.168.1.20          # a link that works from another machine on the LAN
kdx ui pair --user jana                 # the same link as a QR code: the phone's camera opens it
```

The QR code holds the same one-time link, so the same rules end it; anyone who can photograph the
screen within that minute could use it. It is shown in a terminal only.

The session **slides**: each day of use extends it, it ends after the level's idle time, and
it never outlives `core.ipc.ui_token_ttl` when that cap is set. A one-time code stands on the
credentials it was made with: rotating the token, a new password or removing the user spends it. A session dies with its token
(rotate or remove the user, a new password) and cannot be extended or forged by editing the cookie.

### Name and password

People can also sign in on the console's sign-in page with a name and a password. Without
"Remember me" the cookie lasts until the browser closes; with it, the cookie follows the
session rules above. Which ways the page offers is `core.ui.sign_in` (default
`["password", "link", "token"]`); a token in a header always works for machines.

```bash
kdx users add jana --role operator --password   # asks for Jana's password twice
kdx users passwd jana                            # a new password; Jana's other sessions end
```

- **Passwords are stored as scrypt hashes** (a random salt each, in `data/users.json`), never
  in clear text, and never written to a log, an event, the audit log or an error message. A
  password needs at least 8 characters.
- **A damaged `data/users.json` is never written over.** While a record cannot be read, every
  change is refused and first-account setup stays closed (a lost admin record must not look
  like no admin at all). `kdx users repair` shows what it keeps and what it cannot read, asks
  (or takes `--yes`), keeps the original as `users.json.bad-<UTC time>` (owner-only) and writes
  the readable records back; it warns when no admin is left. A file with no readable record is
  never written, not even with `--yes`.
- **A wrong name and a wrong password answer the same way** and take the same time, so the
  page does not tell who has an account.
- **Guessing slows down, per name and per address.** Five wrong tries cost nothing; after that
  each wrong try makes the name (and the address) wait 30 seconds, then 60, 120 ... at most
  15 minutes. An hour without a wrong try starts the count again from zero. The limit per name
  has a side effect: anyone who knows a user's name can make that user wait to sign in, for at
  most 15 minutes after the last wrong try. The person can still use a sign-in link
  (`kdx ui link --user jana`) or a token meanwhile. At most 4096 names and addresses are
  remembered; a waiting one is never forgotten to make room (a flood of new names cannot buy a
  blocked name new tries), and one whose quiet hour has passed is forgotten. Every wrong try is
  in the audit log; the refused ones (`429`) are too (`too many wrong tries`): per route the
  first at once, then one summary a minute that counts every refusal by user and address (the
  last one is written when the daemon stops), so a flood cannot flood the log or hide in it.
- **Only JSON.** The sign-in, first-account and password-change routes
  (`/api/v1/ui/password-login`, `/api/v1/ui/setup`, `/api/v1/ui/password`) accept only a body
  sent as `Content-Type: application/json` and answer `415` to anything else, so a plain HTML
  form on another site cannot post to them.
- **A new password ends the other sessions** of that person, their open WebSockets and event feeds
  too; the browser that changed it stays signed in.
- **Signing out loads the page anew**, so the next person at that screen sees nothing of the last
  one. An open page whose session ended elsewhere asks to sign in within seconds.

### The first account, made in the browser

While no admin exists, the sign-in page offers to create the first one: a name and a password
typed twice. On the daemon's own machine nothing else is needed. From any other device the
page also asks for a **6-digit setup code** that the daemon prints when it starts:

```bash
kdx ui setup-code        # prints the code again (on the daemon's machine, with the owner token)
```

- The code lives only in the daemon's memory and stops working as soon as the first admin
  exists. A wrong code counts as a wrong try (see above).
- Under systemd the start-up line with the code goes to the journal (`journalctl`). Anyone who
  can read that journal before the first admin is made could make the admin themselves; once
  the admin exists, the code in the journal is useless.
- `core.ui.setup_code: false` drops the code: then whoever opens the page first becomes admin.
  Use it only on a network where you trust every device.
- `kdx init --ipc-host 0.0.0.0` (or answering "devices on my network" in `kdx init`) warns
  that everyone on the network can open the console and offers to make the first account in
  the terminal instead; `kdx init NAME --ipc-host 0.0.0.0 --admin NAME --password-stdin` does
  it without questions.

### Plain http, https and a reverse proxy

- A password typed over **plain http** from another device crosses the network readable. The
  sign-in page then shows a warning. At `core.security.level: strict` the daemon refuses a
  password sign-in, a first account, a password change or a password set on the Users screen
  over plain http from another device (the daemon's own machine is still allowed). Use `kdx tls init` (below) or a proxy with https.
- **A reverse proxy** (nginx, Caddy, Traefik) in front of the daemon must be declared. Set
  `core.ui.public_url` to the address people type (`https://console.example.com`) and list the
  proxy's address in `core.ipc.trusted_proxies` (`["127.0.0.1"]` for a proxy on the same
  machine). `core.ui.public_url` is the address alone: one with a query (`?`) or a fragment
  (`#`) is refused. Only then are `X-Forwarded-*` headers believed. **A proxy on the same machine that
  is not declared looks like the daemon's own machine**: a visitor from the internet could
  make the first account without the setup code. Once either key is set, no request counts as
  local, so the owner on that machine needs the code too (`kdx ui setup-code`).
- **`core.ui.public_url` without `core.ipc.trusted_proxies`** makes every visitor arrive from
  the proxy's address: they all share one sign-in throttle, so a few wrong passwords from
  anyone make everyone wait. A daemon bound to loopback says so when it starts, and
  `kdx config set` and `kdx doctor` warn about it. Fix:
  `kdx config set core.ipc.trusted_proxies 127.0.0.1` (the proxy's own address when it runs
  on another machine).
- Add the name people type to `core.ipc.allowed_hosts` too, or the daemon refuses the request
  (the DNS rebinding check).

`kdx ui domain NAME --proxy ADDRESS` sets all three and keeps what is listed; the running daemon
applies them at once. A browser that opens a name the daemon does not know gets a page with that
command. The page names no listed name, no path and no machine, and nothing on it acts.

## Who sees the console

The console (`/ui/`) is for the people who run a project, its own page (`/app/`) for the people
who use it. Out of the box every signed-in person reads both. To give a project to other people:

```bash
kdx config set core.ui.console_role admin   # only admins read the console
kdx config set core.ui.home /app/           # / leads to the application
```

- Below the role the **server** refuses (`403`) the status, the job list, the metrics, the logs,
  the configuration, the manifest and every route of a chassis module; their commands over rpc,
  the WebSocket and MCP; and the event feeds carry only what the project's own modules publish.
  A person still reads their own job, their preferences and the theme, and signs in and out.
- A feed that is already open follows a change of role, of the token and of `console_role`.
- A `console_role` that is no role lets only admins in, and `kdx doctor` says so.
- With a `console_role` above `viewer`, `core.ipc.auth: false` and `modules.metrics.auth: false`
  no longer open the status and the metrics to nobody-in-particular: a scraper gets a token
  (`kdx users add prometheus --role viewer --only /metrics`, then
  `kdx users grant prometheus metrics`).
- One thing alone, for a program or an agent that only watches: `kdx users grant NAME logs` (or
  `status`, `metrics`, `config`) lets NAME read it below the console's role, over HTTP and as the MCP
  tool. It never raises the role, a limit of paths (`--only`) still holds, secrets stay masked, and
  the application's own port shows none of it. `kdx users revoke NAME logs` takes it back at once.
- A route or a static mount of the project is the project's own: `console_role` hides it only when
  the module declares it `console=True`. A module named `ui` keeps its events in the console: the
  name is the chassis'. A frontend of yours under another prefix than `/ui` that people sign in on
  must not be `console=True`.
- An eighth of the 64 open feeds is kept for admins, so other people's cannot lock them out.

### Without the console

`core.ui.console: false` takes the page `/ui/` away (`404`). It is a choice of appearance, not a lock:
the routes the console reads are the same ones `kdx status`, `kdx stop` and `kdx reload` use, so they keep
answering to the roles above. To keep people from them set `core.ui.console_role`.

### A port of its own

`core.ui.port: 18200` (and `core.ui.host`, default `core.ipc.host`) serves the console there. The
main port then answers `404` to all of the above, for every role and token, so a firewall can let
the console through to one machine alone. It takes a restart. Both ports check the role: a browser
does not tell the ports of one host apart when it sends a cookie. A console port that is taken
stops the control plane; the console never moves to the main port by itself.

## Machines: tokens for n8n, scripts and agents

```bash
kdx users add n8n --role operator       # one named token per tool, least role
kdx users list                          # role, created, last used, from which address, state
kdx users rotate n8n                    # new token; the old one keeps working for the grace
kdx users rotate n8n --grace 2h         # a shorter grace
kdx users rotate n8n --now              # the old token stops at once (it leaked)
kdx users enable n8n                    # wake a token switched off for being unused
kdx users add scanner --role contributor --only /api/v1/inbox   # a token for one module
```

- **A token for one module**: `--only PATH` (repeatable) opens that path and what is below it, on
  either port, under the token's role. Everything else answers `403`, whatever the role: status,
  rpc, events, WebSocket, MCP (unless its path is listed; a listed MCP path runs the commands its
  role may, so give such a token the least role). Whatever paths it lists, a limited
  token manages no people, changes no settings and makes no sign-in link for anyone else. `/health` stays open. Such a user has
  no password and does not count as the last admin.

- **Last use** (time and address) is kept in memory and written to `data/users.seen.json`
  at most once a minute; a crash can lose up to that minute.
- **Sleeping tokens**: a token unused for the level's days is refused; `kdx doctor` warns 14
  days ahead and names the token; `kdx users enable NAME` wakes it. A person whose token sleeps
  gets no session from the sign-in page either: after the right password it answers `403` with
  the reason and `kdx users enable NAME` (a wrong password still gets the plain `401`).
- **Rotation grace**: after `kdx users rotate` both tokens work until the grace ends, so n8n
  and scripts can be switched without an outage. A console session, a WebSocket or a feed that is
  open at the moment of the rotation ends and may be opened again with either token; what the old
  one opens during the grace ends with it. A grace is at most 365 days; `kdx users list` and `kdx doctor` show the
  pending old token and when it was last used.
- **The shared `core.ipc.token`** is one admin password for everyone that never expires and
  that the audit log cannot tell apart. `kdx doctor` warns about it; give each person and
  tool a named user and remove it.
- **Guessing**: 20 wrong tokens from one address within a minute earn `429` for the rest of
  that minute, for every request from that address (a right guess does not stand out). Behind a
  proxy of `core.ipc.trusted_proxies` the visitor's own address counts, not the proxy's.

## Browser rules (sent with every answer)

| Header | In plain words |
| --- | --- |
| `Content-Security-Policy` | run scripts only from the daemon's own files (no inline script, no eval), no plugins, no foreign `<base>` or form target; frames only from itself; nobody else may frame it |
| `Cross-Origin-Opener-Policy: same-origin` | a foreign window cannot reach into a console window |
| `Cross-Origin-Resource-Policy: same-site` | a foreign site cannot embed the daemon's files and images |
| `Permissions-Policy` | no camera, microphone, location, screen capture, payment, USB, serial, Bluetooth, HID - unless a module asks (below) |
| `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy` | no type guessing, no framing, no address leaks |

Checked in headless Chromium: the console and the static app load with no violation, and an
injected inline script is blocked. A page a project adds must load its scripts from files.

### When a module needs the microphone or the camera

A module asks in its `kdx_module.toml`:

```toml
[ui]
permissions = ["microphone"]   # camera, microphone, geolocation, display-capture, midi ...
```

Then the daemon's own pages may use that device; other sites and uploaded files still may
not. The browser asks you once, and while the device is in use a red dot with its name sits
in the top right corner of the console; click it to stop. `kdx status` shows the line
`browser  microphone on for <module>`. A device no module asked for stays blocked even if a
page tries.

## Moving to another machine

1. Before you leave the old machine, if `kdx status` shows the master key in
   `systemd-creds`, DPAPI or the Keychain (those cannot be copied): run `kdx secrets unseal`
   (the secrets go into `kdx.local.yml` in clear text for the move).
2. Copy the project folder. With a `file` master key, also copy `~/.config/kdx/<name>.key`
   (owner-only) - or unseal as in step 1.
3. On the new machine: `kdx secrets seal` (a new master key is made in the best store there),
   then `kdx doctor`.
4. Encrypted backups: copy `~/.config/kdx/<name>.backup.key` and `.backup.pub` too, or keep
   using the recovery phrase for restores.

## After a rename

A sealed secret opens only under the name of its setting, and the vault only with the master key
named after the project folder. Neither has to be typed in again:

- a setting or a module got a new name: `kdx secrets move modules.old.api_key modules.new.api_key`;
- the project folder got a new name: `kdx secrets rekey`. The vault went on opening with the old
  key, but anything new (queued secrets at `strict`, the backup key) is named after the new folder.
  The old key file stays, because older copies of the vault need it.

## A lost master key

`kdx doctor` reports `secret-vault: kdx.local.vault does not open` and the program keeps
running without those secrets. The daemon's log names it too, and says which entries do not open.
While the key is missing and the vault holds secrets, no new one is sealed: `kdx config set`
refuses, so putting the key back brings everything back. At `strict` a queued task with a sealed field fails its attempt and is tried
again; a new task with a secret is refused until those have failed for good or are cancelled. If you have the key file, put it back into `~/.config/kdx/`.
Otherwise start over: `kdx secrets reset --confirm` deletes the vault; set each secret again
with `kdx config set KEY VALUE` (they were never readable without the key).

## Restoring a backup

```bash
kdx backup restore var/lib/backups/2026-12-08T10-00-00 /tmp/restored            # this machine
kdx backup restore COPY TARGET --key /safe/place/proj.backup.key            # a key file
kdx backup restore COPY TARGET --phrase -                                   # from paper: asks
```

The target must be new or empty. A copy that did not finish (`.kdx-incomplete`) is refused;
restore an older one: retention never removes the newest complete copy. A SQLite database is copied
as one consistent moment, also while the daemon writes to it. `.kdx-encrypted` marks a copy whose
files the backup encrypted; the project's own `*.age` files come back as they were. Symlinks in a copy are skipped. A typo in the phrase is caught by its
checksum group.

## What `kdx doctor` checks

| Check | Means | Fix |
| --- | --- | --- |
| `security-level` | the level is not `basic`, `standard` or `strict` | `kdx config set core.security.level standard` |
| `shared-token` | `core.ipc.token` is set | named users, then remove it |
| `console-open` | accounts below admin exist, the network reaches the console and `core.ui.console_role` is `viewer` | `kdx config set core.ui.console_role admin` |
| `console-role`, `console-home` | the value is no role, or no path of this daemon | the command it prints |
| `token-asleep` | a token is switched off, or will be within 14 days | `kdx users enable NAME` |
| `token-rotation` | an old token still works until its grace ends | switch clients, or `kdx users rotate NAME --now` |
| `secret-vault` | secrets in clear text, or a vault that does not open | `kdx secrets seal`; see "A lost master key" |
| `secrets-in-git` | git would publish, or already tracks, `data/session.key`, `data/owner.key` or `data/users.json` | the `.gitignore` lines it prints; if they were ever committed, delete the `.key` files, restart and rotate the tokens |
| `backup-key` | backups are encrypted and the phrase was never shown | `kdx backup key` |

## How it was tested

- `tests/test_attacks.py` starts a real `kdx run` on 127.0.0.1 and attacks it over the
  wire: DNS rebinding, foreign Origin with the cookie, CORS, CSRF without a token, role
  climbing, token guessing, session tampering and forgery, sessions after rotation, the
  session key in backups, WebSocket cross-origin and subprotocol tokens, MCP role ceilings,
  inbound webhooks and signature replay, static path traversal and symlinks, garbage and
  oversized requests, unknown methods, slowloris and the connection cap.
- `tests/test_attack_signin.py` does the same for password sign-in and the first account:
  guessing and the waits, the same answer for a known and an unknown name, the setup code
  from another address and through an undeclared same-host proxy, a post from another site or
  as a plain form, sessions after a password change, and no password in logs, events,
  `users.json` or a backup.
- Scanners run against a test daemon: schemathesis (OpenAPI fuzzing, 737 requests, no server
  error), nuclei (info findings only), OWASP ZAP baseline and API scan (no failure; warnings:
  timestamps in answers by design, and `Cross-Origin-Resource-Policy`, since added).

## Limits

- A level change encrypts backups from the next run on; copies already made stay as they are.
- DPAPI (Windows) and the Keychain (macOS) are implemented but verified only on Linux: check
  in CI on Windows and macOS. Folder permissions on Windows rely on the user profile's ACLs.
