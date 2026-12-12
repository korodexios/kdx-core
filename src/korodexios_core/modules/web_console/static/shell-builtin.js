// Built-in areas of the shell: Home, Commands, Activity (logs, events, jobs, audit) and System
// (daemon, diagnostics, scheduled tasks, config). They are drawn with the same frame and helpers as
// a module's panels: this file registers itself in window.kdxShellParts and shell.js hands it the
// helpers (K) at start. Every value from the daemon is written as text, never as HTML.
"use strict";

(window.kdxShellParts = window.kdxShellParts || []).push((K) => {
  const { el, t, tf, api, call, toast, fmt, state } = K;
  const ROUTINE = /^(core\.tick|core\.heartbeat|core\.task\.)/;
  const MAX_EVENTS = 300;
  const FOLLOW_MS = 2000;
  const LOG_CHOICES = ["100", "200", "500", "1000"];

  // ---- the areas --------------------------------------------------------------------

  const panelId = (path) => path.split(" ").join(".");

  function commandPanels() {
    return state.catalog.map((command) => ({
      id: panelId(command.path), type: "command", title: command.path, heading: command.module,
      command: command.path, help: command.help, plainTitle: true,
    }));
  }

  K.builtinAreas = () => [
    { id: "home", title: t("Home"), icon: "home", position: "top", builtin: true, order: -1,
      panels: [{ id: "overview", type: "home", title: t("Overview") }] },
    { id: "commands", title: t("Commands"), icon: "play", position: "bottom", builtin: true, panels: commandPanels },
    { id: "activity", title: t("Activity"), icon: "pulse", position: "bottom", builtin: true,
      panels: () => [
        { id: "logs", type: "logs", title: t("Logs") },
        { id: "events", type: "events", title: t("Events") },
        { id: "jobs", type: "jobs", title: t("Jobs") },
        ...(K.can("admin") ? [{ id: "audit", type: "audit", title: t("Audit") }] : []),
      ] },
    { id: "system", title: t("System"), icon: "system", position: "bottom", builtin: true,
      panels: () => [
        { id: "daemon", type: "daemon", title: t("Daemon") },
        { id: "modules", type: "modules", title: t("Modules") },
        { id: "diagnostics", type: "diagnostics", title: t("Diagnostics") },
        { id: "tasks", type: "tasks", title: t("Scheduled tasks") },
        { id: "config", type: "config", title: t("Config") },
      ] },
  ];

  // ---- small pieces -----------------------------------------------------------------------

  // run fn every ms while node is on the page; the timer ends itself once the node has gone
  function every(node, ms, fn) {
    const id = setInterval(() => { if (!node.isConnected) { clearInterval(id); return; } fn(); }, ms);
  }

  function tile(label, value, state, go) {
    const node = el(go ? "button" : "div", { type: go ? "button" : null, class: `tile${state ? ` state-${state}` : ""}`, onclick: go || null }, [
      el("strong", { plain: String(value) }), el("span", { text: label }),
    ]);
    return node;
  }

  function searchBox(label, onInput) {
    const input = el("input", { type: "search", placeholder: label, "aria-label": label });
    input.addEventListener("input", onInput);
    return input;
  }

  const contains = (needle, ...parts) => !needle || parts.some((part) => fmt(part).toLowerCase().includes(needle));

  function tableOf(columns, rows, emptyText, rowClass) {
    if (!rows.length) return el("p", { class: "muted", text: emptyText });
    const head = el("tr", {}, columns.map((column) => el("th", { text: column.label })));
    const body = rows.map((row) => {
      const open = () => K.renderInspector(Object.entries(row));
      const tr = el("tr", { class: rowClass ? rowClass(row) : null, "data-row-key": K.rows.rowKey(columns, row), tabindex: "0", onclick: open,
        onkeydown: (event) => { if (event.key === "Enter" && event.target === tr) open(); } },
      columns.map((column) => { const cell = K.cellNode(column, column.value ? column.value(row) : row[column.key]); cell.setAttribute("data-label", t(column.label)); return cell; }));
      tr.setAttribute("aria-label", K.rows.cardTitle(columns, row)); // cards below 900 px: the same CSS as the manifest tables
      return tr;
    });
    return el("div", { class: "scroll-x" }, [el("table", { class: "rows" }, [el("thead", {}, [head]), el("tbody", {}, body)])]);
  }

  // the Problems tile: the counts, then up to three lines naming the worst checks
  function problemsTile(diag) {
    const node = tile("Problems", tf("Errors: {errors} · warnings: {warnings}", { errors: diag.errors || 0, warnings: diag.warnings || 0 }), diag.errors ? "error" : diag.warnings ? "warning" : "ok", () => K.go("system", "diagnostics"));
    const rank = { error: 0, warning: 1 };
    (diag.checks || []).filter((c) => c.severity in rank).sort((a, b) => rank[a.severity] - rank[b.severity]).slice(0, 3)
      .forEach((c) => node.append(el("small", { class: "tile-line", plain: `${c.module} · ${c.name}` })));
    return node;
  }

  const modulesOf = (status) => ((status.modules || {}).modules || []);

  // ---- Home ------------------------------------------------------------------------------

  async function renderHome(content) {
    const status = await api("/api/v1/status");
    const app = status.app || {};
    const modules = status.modules || {};
    const diag = status.diagnostics || {};
    const sched = status.scheduler || {};
    const ipc = status.ipc || {};
    const running = modulesOf(status).filter((m) => m.state === "running").length;
    const failed = modulesOf(status).filter((m) => m.state === "failed").length;
    const tiles = el("div", { class: "tiles" }, [
      tile("Modules running", `${running}/${modules.total || modulesOf(status).length}`, failed ? "error" : "ok", () => K.go("system", "modules")),
      problemsTile(diag),
      tile("Scheduled tasks", tf("Tasks: {count} · failed: {failures}", { count: (sched.tasks || []).length, failures: sched.failures || 0 }), sched.failures ? "warning" : "", () => K.go("system", "tasks")),
      tile("Up for", K.fmtDuration(app.uptime_seconds || 0), "", () => K.go("system", "daemon")),
      tile("Memory", (status.memory || {}).rss || "-", ""),
      tile("Requests", tf("Served: {served} · errors: {errors}", { served: ipc.requests || 0, errors: ipc.errors || 0 }), ipc.errors ? "warning" : ""),
    ]);
    const list = tableOf([
      { key: "name", label: "Module", kind: "code" },
      { key: "state", label: "State", kind: "chip" },
      { key: "description", label: "What it does", value: (m) => (m.error ? `${m.description} - ${m.error}` : m.description) },
    ], modulesOf(status), "No modules are loaded.");
    content.replaceChildren(...mine(), ...moduleCards(), tiles, el("h2", { text: "Modules" }), list);
  }

  // the cards modules declare ([[ui.cards]]): one value each, a click opens the named panel
  function moduleCards() {
    const areas = K.areas().filter((area) => area.entry && (area.entry.cards || []).length);
    if (!areas.length) return [];
    const row = el("div", { class: "tiles" });
    areas.forEach((area) => area.entry.cards.forEach((card) => {
      const node = tile(card.label, "…", "", card.opens ? () => K.go(area.id, card.opens) : null);
      node.dataset.card = `${area.id}.${card.id}`;
      node.title = area.title;
      row.append(node);
      K.api(card.source).then((answer) => {
        const value = card.path.split(".").filter(Boolean).reduce((at, key) => (at == null ? at : at[key]), answer);
        const shown = card.kind === "bytes" ? K.fmtBytes(value) : card.kind === "duration" ? K.fmtDuration(value)
          : card.kind === "time" ? K.fmtTime(value) : value == null ? "-" : K.fmt(value);
        node.querySelector("strong").textContent = shown;
        const state = K.rows.stateOf(value, card.states, card.ranges);
        if (state) { node.classList.add(`state-${state}`); node.append(K.rows.stateWord(state)); }
      }).catch((error) => { node.querySelector("strong").textContent = "-"; node.title = error.message; });
    }));
    return [el("h2", { text: "Your modules", "data-tour-clear": "" }), row];
  }

  // what this person pinned (layout.favorites) and their own buttons (prefs.buttons), first
  function mine() {
    const parts = [];
    const favourites = (K.layout().favorites || []).map((id) => {
      const [areaId, panelId] = id.split("/");
      const area = K.areas().find((item) => item.id === areaId);
      const panel = area && K.panelsOf(area).find((item) => item.id === panelId);
      return area && panel ? { area, panel } : null;
    }).filter(Boolean);
    if (favourites.length) {
      parts.push(el("h2", { text: "Favourites" }), el("div", { class: "row favourites" }, favourites.map(({ area, panel }) => {
        const button = el("button", { type: "button", class: "fav", onclick: () => K.go(area.id, panel.id) });
        button.append(K.icon(area.icon, 16), el("span", { plain: `${area.title} · ${panel.title || panel.id}` }));
        return button;
      })));
    }
    const buttons = state.prefs.buttons || [];
    if (buttons.length) {
      const runs = el("div", { class: "runs" });
      parts.push(el("h2", { text: "Your buttons" }), el("div", { class: "row" }, buttons.map((own) => {
        const node = el("button", { type: "button", class: own.danger ? "danger" : "", plain: own.label, title: `kdx ${own.command}` });
        node.addEventListener("click", () => {
          if ((own.confirm || own.danger) && !K.armed(node, t("Click again to run"))) return;
          K.runCommand(runs, own.command, own.args);
        });
        return node;
      })), runs);
    }
    if (!parts.length) parts.push(el("p", { class: "muted", text: "Tip: the star beside a screen's title pins it here, and a command form can add itself here as a button." }));
    return parts;
  }

  // ---- Commands ---------------------------------------------------------------------------

  async function renderCommand(content, panel, area) {
    if (!K.commandEntry(panel.command)) {
      content.replaceChildren(el("p", { class: "error", text: tf("unknown command: {command}", { command: panel.command }) }));
      return;
    }
    K.renderForm(content, panel, area);
  }

  // ---- System ------------------------------------------------------------------------------

  async function renderDaemon(content) {
    const status = await api("/api/v1/status");
    const app = status.app || {};
    const ipc = status.ipc || {};
    const pairs = [
      [t("Name"), (status.project && status.project.name) || app.name],
      [t("Version"), `${app.version || "?"} · core api ${app.core_api || "?"}`],
      [t("State"), app.state],
      [t("Up for"), K.fmtDuration(app.uptime_seconds || 0)],
      [t("Control plane"), `${ipc.tls ? "https" : "http"}://${ipc.bound_host || ipc.host || "?"}:${ipc.port || "?"}${ipc.lan_accessible ? " (LAN)" : ""}`],
      [t("Memory"), (status.memory || {}).rss || "-"],
      [t("Requests"), tf("Served: {served} · errors: {errors}", { served: ipc.requests || 0, errors: ipc.errors || 0 })],
    ];
    const result = el("div", { class: "runs" });
    const reload = el("button", { type: "button", text: "Reload config", onclick: async () => {
      const { ok, status: code, payload } = await call("/api/v1/reload", { method: "POST" });
      if (!ok) { toast(payload.error || `HTTP ${code}`, true); return; }
      const changed = payload.changed || [];
      toast(changed.length ? tf("Reloaded: {keys}", { keys: changed.join(", ") }) : t("Reloaded: nothing changed"));
    } });
    const stop = el("button", { type: "button", class: "danger", text: "Stop daemon", onclick: async () => {
      if (!K.armed(stop, t("Click again to stop the daemon"))) return;
      const { ok, status: code, payload } = await call("/api/v1/shutdown", { method: "POST" });
      if (!ok) { toast(payload.error || `HTTP ${code}`, true); return; }
      toast(t("The daemon is stopping"));
    } });
    if (!K.can("admin")) stop.disabled = true;
    content.replaceChildren(K.pairList(pairs), el("div", { class: "row" }, [reload, stop]),
      el("p", { class: "muted", text: "Same in a terminal: kdx status, kdx reload, kdx stop." }), result);
  }

  async function renderModules(content) {
    const status = await api("/api/v1/status");
    const canReload = Boolean(K.commandEntry("module-reload"));
    const runs = el("div", { class: "runs" });
    const columns = [
      { key: "name", label: "Module", kind: "code" },
      { key: "state", label: "State", kind: "chip" },
      { key: "version", label: "Version" },
      { key: "origin", label: "Origin" },
      { key: "commands", label: "Commands", value: (m) => (m.commands || []).join(", ") || "-" },
      { key: "description", label: "What it does", value: (m) => (m.error ? `${m.description} - ${m.error}` : m.description) },
    ];
    const table = tableOf(columns, modulesOf(status), "No modules are loaded.");
    if (canReload) {
      table.querySelectorAll("tbody tr").forEach((row, index) => {
        const module = modulesOf(status)[index];
        const button = el("button", { type: "button", class: "plain", text: "Reload", onclick: (event) => {
          event.stopPropagation();
          K.runCommand(runs, "module-reload", { name: module.name });
        } });
        row.append(el("td", { class: "row-actions" }, [button]));
      });
      const head = table.querySelector("thead tr");
      if (head) head.append(el("th"));
    }
    content.replaceChildren(table, runs);
  }

  // a check whose module has an area of its own gets a button that opens it
  function openArea(module) {
    const area = K.areas().find((item) => item.entry && item.entry.module === module);
    return area ? [el("button", { type: "button", class: "open-area", onclick: () => K.go(area.id) }, [el("span", { plain: tf("Open {area}", { area: area.title }) })])] : [];
  }

  async function renderDiagnostics(content) {
    const diag = (await api("/api/v1/status")).diagnostics || {};
    const order = { error: 0, warning: 1, info: 2 };
    const checks = (diag.checks || []).slice().sort((a, b) => (order[a.severity] ?? 3) - (order[b.severity] ?? 3));
    const showInfo = el("input", { type: "checkbox", id: "diag-info" });
    const list = el("ul", { class: "checks" });
    const draw = () => {
      const shown = checks.filter((c) => showInfo.checked || c.severity !== "info");
      list.replaceChildren(...(shown.length ? shown.map((c) => el("li", { class: `check ${c.severity}` }, [
        el("span", { class: `chip state-${c.severity === "error" ? "error" : c.severity === "warning" ? "warning" : "done"}`, plain: t(c.severity) }),
        el("strong", { plain: `${c.module} · ${c.name}` }),
        el("div", { plain: c.message }),
        ...(c.hint ? [el("div", { class: "muted", plain: c.hint })] : []),
        ...openArea(c.module),
      ])) : [el("li", { class: "muted", text: "No errors and no warnings." })]));
    };
    showInfo.addEventListener("change", draw);
    draw();
    content.replaceChildren(
      el("div", { class: "tiles" }, [
        tile("Errors", diag.errors || 0, diag.errors ? "error" : "ok"), tile("Warnings", diag.warnings || 0, diag.warnings ? "warning" : "ok"), tile("Notes", diag.info || 0, ""),
      ]),
      el("label", { class: "inline" }, [showInfo, el("span", { text: "Show notes too" })]), list,
      el("p", { class: "muted", text: "Same in a terminal: kdx doctor." }));
  }

  async function renderTasks(content) {
    const tasks = ((await api("/api/v1/status")).scheduler || {}).tasks || [];
    content.replaceChildren(tableOf([
      { key: "name", label: "Task", kind: "code" },
      { key: "module", label: "Module" },
      { key: "interval_seconds", label: "Every", kind: "duration" },
      { key: "runs", label: "Runs" },
      { key: "failures", label: "Failures" },
      { key: "last_error", label: "Last error", value: (task) => task.last_error || "-" },
    ], tasks, "Nothing is scheduled."));
  }

  async function renderConfig(content) {
    const entries = (await api("/api/v1/ui/config")).entries || [];
    const holder = el("div");
    const draw = () => {
      const needle = filter.value.trim().toLowerCase();
      holder.replaceChildren(tableOf([
        { key: "key", label: "Key", kind: "code" },
        { key: "value", label: "Value" },
        { key: "source", label: "From" },
      ], entries.filter((entry) => contains(needle, entry.key, entry.value, entry.source)), "No key matches."));
    };
    const filter = searchBox(t("Filter keys"), draw);
    draw();
    content.replaceChildren(el("div", { class: "row" }, [filter]), holder,
      el("p", { class: "muted", text: "Secrets are never shown. Change a value in a module's Settings panel, or in a terminal: kdx config set KEY VALUE." }));
  }

  // ---- Activity ---------------------------------------------------------------------------

  async function renderLogs(content) {
    const lines = el("select", { "aria-label": "Lines" }, LOG_CHOICES.map((n) => el("option", { value: n, plain: n })));
    lines.value = "200";
    const follow = el("input", { type: "checkbox", id: "logs-follow", checked: true });
    const box = el("pre", { class: "log tall" });
    const file = el("p", { class: "muted" });
    const load = async () => {
      const payload = await api(`/api/v1/ui/logs?lines=${encodeURIComponent(lines.value)}`);
      const needle = filter.value.trim().toLowerCase();
      const shown = (payload.lines || []).filter((line) => contains(needle, line));
      const atBottom = box.scrollTop + box.clientHeight >= box.scrollHeight - 8;
      box.textContent = shown.join("\n") || t("(empty)");
      if (atBottom) box.scrollTop = box.scrollHeight;
      file.textContent = payload.file || payload.note || "";
    };
    const safe = () => load().catch((error) => toast(error.message, true));
    const filter = searchBox(t("Filter lines"), safe);
    lines.addEventListener("change", safe);
    content.replaceChildren(el("div", { class: "row" }, [filter, el("label", { class: "inline" }, [el("span", { text: "Lines" }), lines]),
      el("label", { class: "inline" }, [follow, el("span", { text: "Follow" })]),
      el("button", { type: "button", class: "plain", text: "Refresh", onclick: safe })]), box, file,
    el("p", { class: "muted", text: "Same in a terminal: kdx logs -n 200 (add -f to follow)." }));
    await load();
    box.scrollTop = box.scrollHeight;
    every(content, FOLLOW_MS, () => { if (follow.checked) safe(); });
  }

  // events are collected from the start, so the Events screen also shows what came before it
  const events = [];
  K.afterBoot.push(() => K.watchEvents(document.body, (event) => {
    events.push(event);
    if (events.length > MAX_EVENTS) events.shift();
  }, true));

  async function renderEvents(content) {
    const routine = el("input", { type: "checkbox", id: "events-routine" });
    const pause = el("input", { type: "checkbox", id: "events-pause" });
    const note = el("span", { class: "muted" });
    const holder = el("div");
    const draw = () => {
      const needle = filter.value.trim().toLowerCase();
      const hidden = routine.checked ? 0 : events.filter((e) => ROUTINE.test(e.name)).length;
      note.textContent = tf("{count} received", { count: events.length }) + (hidden ? ` · ${tf("{count} routine hidden", { count: hidden })}` : "");
      const rows = events.filter((e) => routine.checked || !ROUTINE.test(e.name))
        .filter((e) => contains(needle, e.name, e.source, e.payload)).slice(-100).reverse();
      holder.replaceChildren(tableOf([
        { key: "at", label: "Time", kind: "time" },
        { key: "name", label: "Event", kind: "code" },
        { key: "source", label: "From" },
        { key: "payload", label: "Payload", value: (e) => fmt(e.payload) },
      ], rows, hidden ? "Only routine ticks so far. Run a command, or tick 'Show routine'." : "Waiting for the first event…"));
    };
    const filter = searchBox(t("Filter events"), draw);
    [routine, pause].forEach((box) => box.addEventListener("change", draw));
    content.replaceChildren(el("div", { class: "row" }, [filter,
      el("label", { class: "inline" }, [routine, el("span", { text: "Show routine" })]),
      el("label", { class: "inline" }, [pause, el("span", { text: "Pause" })]),
      el("button", { type: "button", class: "plain", text: "Clear", onclick: () => { events.length = 0; draw(); } }), note]), holder,
    el("p", { class: "muted", text: "Same in a terminal: kdx events." }));
    draw();
    K.watchEvents(content, () => { if (!pause.checked) draw(); });
  }

  async function renderJobs(content) {
    const payload = await api("/api/v1/jobs");
    const runs = el("div", { class: "runs" });
    const jobs = payload.jobs || [];
    const table = tableOf([
      { key: "id", label: "Job", kind: "code" },
      { key: "command", label: "Command", kind: "code" },
      { key: "state", label: "State", kind: "chip" },
      { key: "user", label: "By", value: (job) => job.user || "-" },
      { key: "seconds", label: "Took", kind: "duration" },
    ], jobs, "No commands ran lately. Start one in Commands; it shows up here.");
    table.querySelectorAll && table.querySelectorAll("tbody tr").forEach((row, index) => {
      const job = jobs[index];
      row.append(el("td", { class: "row-actions" }, [el("button", { type: "button", class: "plain", text: "Output", onclick: (event) => {
        event.stopPropagation();
        K.followJob(job.id, K.runCard(`kdx ${job.command}`, runs));
      } })]));
    });
    const head = table.querySelector && table.querySelector("thead tr");
    if (head) head.append(el("th"));
    content.replaceChildren(table, runs, el("p", { class: "muted", text: "Same in a terminal: kdx jobs." }));
  }

  async function renderAudit(content) {
    if (!K.can("admin")) { content.replaceChildren(el("p", { class: "muted", text: "The audit log needs the admin role." })); return; }
    const entries = ((await api("/api/v1/ui/audit?lines=500")).entries || []).slice().reverse();
    const holder = el("div");
    const denied = (row) => (/^(denied|unauth)/.test(String(row.outcome || "")) ? "denied" : null);
    const draw = () => {
      const needle = filter.value.trim().toLowerCase();
      holder.replaceChildren(tableOf([
        { key: "at", label: "Time", kind: "time" },
        { key: "user", label: "Who" },
        { key: "action", label: "Action" },
        { key: "command", label: "Command", kind: "code" },
        { key: "outcome", label: "Outcome", kind: "chip" },
        { key: "address", label: "From" },
      ], entries.filter((row) => contains(needle, JSON.stringify(row))), "No records yet.", denied));
    };
    const filter = searchBox(t("Filter records"), draw);
    draw();
    content.replaceChildren(el("div", { class: "row" }, [filter]), holder, el("p", { class: "muted", text: "Same in a terminal: kdx audit." }));
  }

  K.renderers = Object.assign(K.renderers || {}, {
    home: renderHome, command: renderCommand, daemon: renderDaemon, modules: renderModules,
    diagnostics: renderDiagnostics, tasks: renderTasks, config: renderConfig,
    logs: renderLogs, events: renderEvents, jobs: renderJobs, audit: renderAudit,
  });
});
