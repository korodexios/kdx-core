// Two screens that answer "is everything all right?" in a second: the panel type "overview" (the
// answer of kernel/ui_overview.py: a sentence, bars drawn to scale, the latest events) and Home,
// which says first what needs the person, then shows the modules' numbers, and folds the rest.
// A project may put a panel of its own first on Home (core.ui.console_home, "area/panel").
// A redraw keeps what a person opened, typed or ran: Home's skeleton is built once.
// Every value from the daemon is written as text, never as HTML.
"use strict";

(window.kdxShellParts = window.kdxShellParts || []).push((K) => {
  const { el, t, tf, api, fmt, state } = K;
  const HOME_EVERY = 30; // seconds
  const CARD_WAIT_MS = 5000; // one slow route must not hold back the sentence
  const URGENT = ["error", "waiting", "warning"];

  const amount = (value, kind) => (kind === "bytes" ? K.fmtBytes(value) : kind === "duration" ? K.fmtDuration(value) : fmt(value));

  function sentence(text, word) {
    return el("p", { class: `big-sentence state-${word}`, role: "status" }, [K.icon(word === "ok" || word === "done" ? `row-${word}` : `state-${word}`, 22), el("span", { plain: text })]);
  }

  // ---- the panel type "overview" ---------------------------------------------------------

  function barNode(bar, longest) {
    const total = Number(bar.total) || 0;
    const parts = (bar.parts || []).filter((part) => Number(part.value) > 0);
    const used = parts.reduce((sum, part) => sum + Number(part.value), 0);
    const track = el("div", { class: "ov-track", "aria-hidden": "true" });
    track.style.width = `${longest ? Math.max(2, (total / longest) * 100) : 100}%`;
    parts.forEach((part) => {
      const piece = el("i", { class: part.state ? `state-${part.state}` : "", title: `${part.label}: ${amount(part.value, bar.kind)}` });
      piece.style.width = `${(Number(part.value) / Math.max(total, used, 1e-9)) * 100}%`;
      track.append(piece);
    });
    const words = parts.map((part) => el("li", {}, [el("span", { plain: part.label }), el("b", { plain: amount(part.value, bar.kind) }), part.state ? K.rows.stateWord(part.state) : null].filter(Boolean)));
    return el("section", { class: "ov-bar" }, [
      el("h2", {}, [el("span", { plain: bar.label }), el("small", { class: "muted", plain: used === total ? amount(total, bar.kind) : tf("{used} of {total}", { used: amount(used, bar.kind), total: amount(total, bar.kind) }) })]),
      track, words.length ? el("ul", { class: "ov-parts" }, words) : null, bar.note ? el("p", { class: "muted", plain: bar.note }) : null,
    ].filter(Boolean));
  }

  function eventNode(item) {
    return el("li", {}, [el("time", { class: "muted", plain: item.at ? K.fmtTime(item.at) : "" }), el("span", { plain: item.text }), item.state ? K.rows.stateWord(item.state) : null].filter(Boolean));
  }

  async function renderOverview(content, panel) {
    const data = K.dig(await api(panel.source), panel.path) || {};
    const bars = data.bars || [];
    const longest = {}; // one scale for each kind: a card of 24 GB is twice as long as one of 12
    bars.forEach((bar) => { longest[bar.kind] = Math.max(longest[bar.kind] || 0, Number(bar.total) || 0); });
    content.replaceChildren(el("div", { class: "overview" }, [
      sentence(data.sentence || "-", data.state || "ok"),
      ...bars.map((bar) => barNode(bar, longest[bar.kind])),
      ...((data.events || []).length ? [el("h2", { text: "Latest" }), el("ul", { class: "ov-events" }, data.events.map(eventNode))] : []),
      data.at ? el("p", { class: "muted", plain: tf("As of {time}", { time: K.fmtTime(data.at) }) }) : null,
    ].filter(Boolean)));
  }

  // ---- Home --------------------------------------------------------------------------------

  function tile(label, value, word, go) {
    return el(go ? "button" : "div", { type: go ? "button" : null, class: `tile${word ? ` state-${word}` : ""}`, onclick: go || null }, [
      el("strong", { plain: String(value) }), el("span", { text: label }),
    ]);
  }

  const modulesOf = (status) => ((status.modules || {}).modules || []);

  // the Problems tile: the counts, then up to three lines naming the worst checks
  function problemsTile(diag) {
    const node = tile("Problems", tf("Errors: {errors} · warnings: {warnings}", { errors: diag.errors || 0, warnings: diag.warnings || 0 }), diag.errors ? "error" : diag.warnings ? "warning" : "ok", () => K.go("system", "diagnostics"));
    const rank = { error: 0, warning: 1 };
    (diag.checks || []).filter((c) => c.severity in rank).sort((a, b) => rank[a.severity] - rank[b.severity]).slice(0, 3)
      .forEach((c) => node.append(el("small", { class: "tile-line", plain: `${c.module} · ${c.name}` })));
    return node;
  }

  function programTiles(status) {
    const { modules = {}, diagnostics = {}, scheduler = {}, ipc = {}, app = {} } = status;
    const all = modulesOf(status);
    const failed = all.some((m) => m.state === "failed");
    return [
      tile("Modules running", `${all.filter((m) => m.state === "running").length}/${modules.total || all.length}`, failed ? "error" : "ok", () => K.go("system", "modules")),
      problemsTile(diagnostics),
      tile("Scheduled tasks", tf("Tasks: {count} · failed: {failures}", { count: (scheduler.tasks || []).length, failures: scheduler.failures || 0 }), scheduler.failures ? "warning" : "", () => K.go("system", "tasks")),
      tile("Up for", K.fmtDuration(app.uptime_seconds || 0), "", () => K.go("system", "daemon")),
      tile("Memory", (status.memory || {}).rss || "-", ""),
      tile("Requests", tf("Served: {served} · errors: {errors}", { served: ipc.requests || 0, errors: ipc.errors || 0 }), ipc.errors ? "warning" : ""),
    ];
  }

  // the cards modules declare ([[ui.cards]]), each with its value; a route that fails says so in its title
  function readCards() {
    const cards = K.areas().filter((area) => area.entry).flatMap((area) => (area.entry.cards || []).map((card) => ({ area, card })));
    const late = (ms) => new Promise((_, reject) => setTimeout(() => reject(new Error(t("No answer yet"))), ms));
    return Promise.all(cards.map(async ({ area, card }) => {
      try {
        const value = K.dig(await Promise.race([api(card.source), late(CARD_WAIT_MS)]), card.path);
        const shown = card.kind === "time" ? K.fmtTime(value) : value == null ? "-" : amount(value, card.kind);
        return { area, card, shown, zero: value === 0 || value == null || value === "", word: K.rows.stateOf(value, card.states, card.ranges) };
      } catch (error) {
        return { area, card, shown: "-", problem: error.message, zero: false, word: "", unread: error.status !== 403 }; // 403: not for this role
      }
    }));
  }

  function cardTile({ area, card, shown, word, problem }) {
    const node = tile(card.label, shown, word, card.opens ? () => K.go(area.id, card.opens) : null);
    node.dataset.card = `${area.id}.${card.id}`;
    node.title = problem || area.title;
    if (word) node.append(K.rows.stateWord(word));
    return node;
  }

  // what waits for a person, worst first: failed modules, failed checks and tasks, cards, bubbles.
  // The doctor's warnings are advice that may stay for good: they are in the fold, not here.
  function needs(status, cards) {
    const found = [];
    modulesOf(status).filter((m) => m.state === "failed").forEach((m) => found.push({ word: "error", text: `${m.name}: ${m.error || t("failed")}`, go: () => K.go("system", "modules") }));
    ((status.diagnostics || {}).checks || []).filter((c) => c.severity === "error").forEach((c) => found.push({ word: "error", text: `${c.module} · ${c.name}`, go: () => K.go("system", "diagnostics") }));
    const failures = (status.scheduler || {}).failures || 0;
    if (failures) found.push({ word: "warning", text: tf("Scheduled tasks that failed: {n}", { n: failures }), go: () => K.go("system", "tasks") });
    const flagged = cards.filter((item) => URGENT.includes(item.word));
    flagged.forEach(({ area, card, shown, word }) => found.push({ word, text: `${area.title} · ${card.label}: ${shown}`, go: () => K.go(area.id, card.opens || "") }));
    cards.filter((item) => item.unread).forEach(({ area, card }) => found.push({ word: "warning", text: `${area.title} · ${card.label}: ${t("could not be read")}`, go: () => K.go(area.id, card.opens || "") }));
    K.areas().filter((area) => area.entry && !flagged.some((item) => item.area.id === area.id)).forEach((area) => {
      const counts = K.status.areaCounts(area);
      const word = URGENT.find((name) => counts[name] > 0);
      if (word) found.push({ word, text: K.status.describe(area.title, counts), go: () => K.go(area.id, "") });
    });
    return found.sort((a, b) => URGENT.indexOf(a.word) - URGENT.indexOf(b.word));
  }

  function drawNow(box, status, cards) {
    const list = needs(status, cards);
    box.replaceChildren(sentence(list.length ? tf("Needs you: {n}", { n: list.length }) : t("Nothing needs you"), list.length ? list[0].word : "ok"),
      ...(list.length ? [el("ul", { class: "needs" }, list.map((item) => el("li", {}, [
        el("button", { type: "button", class: `need state-${item.word}`, onclick: item.go }, [K.rows.stateWord(item.word), el("span", { plain: item.text })])])))] : []));
  }

  function drawCards(box, quiet, cards) {
    const full = cards.filter((item) => !item.zero || URGENT.includes(item.word));
    const empty = cards.filter((item) => !full.includes(item));
    box.replaceChildren(...(full.length ? [el("h2", { text: "Your modules", "data-tour-clear": "" }), el("div", { class: "tiles" }, full.map(cardTile))] : []));
    quiet.hidden = !empty.length;
    quiet.querySelector("summary").textContent = tf("Empty: {n}", { n: empty.length });
    quiet.querySelector(".tiles").replaceChildren(...empty.map(cardTile));
  }

  // what this person pinned (layout.favorites) and their own buttons (prefs.buttons)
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

  function skeleton(content) {
    const fold = (name, words) => el("details", { class: "fold", "data-fold": name }, [el("summary", { plain: words }), el("div", { class: "tiles" })]);
    const parts = { now: el("div", { "data-home": "now" }), cards: el("div"), quiet: fold("quiet", ""), program: fold("program", t("This program")) };
    parts.quiet.hidden = true;
    content.replaceChildren(parts.now, parts.cards, parts.quiet, el("div", {}, mine()), parts.program);
    content.homeParts = parts;
    return parts;
  }

  async function renderHome(content) {
    const [status, cards] = await Promise.all([api("/api/v1/status"), readCards()]);
    const parts = content.homeParts && content.homeParts.now.isConnected ? content.homeParts : skeleton(content);
    drawNow(parts.now, status, cards);
    drawCards(parts.cards, parts.quiet, cards);
    parts.program.querySelector(".tiles").replaceChildren(...programTiles(status));
  }

  // Home's screens: the project's own one first when it named one, then the overview
  K.homePanels = () => {
    const [areaId, panelId] = String((state.manifest || {}).console_home || "").split("/");
    const entry = ((state.manifest || {}).modules || []).find((item) => item.module === areaId);
    const own = entry && (entry.panels || []).find((panel) => panel.id === panelId);
    const overview = { id: own && own.id === "overview" ? "summary" : "overview", type: "home", title: own && own.title === t("Overview") ? t("Summary") : t("Overview"), refresh: HOME_EVERY };
    return own ? [{ ...own, from: areaId }, overview] : [overview];
  };

  K.renderers = Object.assign(K.renderers || {}, { home: renderHome, overview: renderOverview });
});
