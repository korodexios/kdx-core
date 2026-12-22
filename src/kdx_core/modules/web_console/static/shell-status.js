// Bubbles: small coloured counters beside a menu item that say what waits for a person there.
// An area (ribbon) and a panel (side list) declare `counts = "/api/v1/..."`; the route answers
// {"<state>": <number>, ...}. Up to three bubbles per item, most severe first; "ok" and "done"
// never get one, so nothing shows when all is done. A bubble is never colour alone: it carries
// an icon and a title, and the item itself gets an aria-label that says the same in words.
// A person may choose the colour of each state, which states get a bubble, and a number or a dot
// (settings.states, kdx ui look); the text on a bubble is dark or light, whichever reads better.
// A route that fails (or does not answer within 10 s) shows nothing and is asked less and less
// often until it answers again.
// Everything is written with textContent, never as HTML.
"use strict";

(window.kdxShellParts = window.kdxShellParts || []).push((K) => {
  const { el, t, tf, api, icon, state, AuthError } = K;

  const SHOWN = ["error", "waiting", "warning", "running"]; // severity order; ok and done get no bubble
  const MAX_BUBBLES = 3;
  const CAP = 99;
  const MAX_SKIP = 20; // a failing route is asked at most every 20th round
  const ASK_TIMEOUT_MS = 10000; // a hung request ends as a failure, so the busy round never blocks the next
  // the title of a bubble: the number last, so every language builds it right whatever the plural
  const WORDS = { error: "Errors: {n}", waiting: "Waiting for you: {n}", warning: "Warnings: {n}", running: "Running: {n}" };
  const GLYPHS = {
    error: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z|M12 8v5M12 16.5h.01",
    waiting: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z|M12 7v5l3 2",
    warning: "M12 4l9 16H3z|M12 10v4M12 17h.01",
    running: "M8 5l11 7-11 7z",
  };
  Object.assign(K.ICONS, Object.fromEntries(SHOWN.map((name) => [`state-${name}`, GLYPHS[name]])));

  const ALL = ["error", "waiting", "warning", "running", "ok", "done"];
  const INK = ["#17161c", "#ffffff"]; // the two text colours a bubble can take
  const choice = () => ((state.prefs && state.prefs.settings) || {}).states || {};
  const bubbleStates = () => choice().bubbles || SHOWN;
  const answers = new Map(); // route -> { counts, fails, skip }
  let round = 0; // grows when the answers are forgotten, so a late answer of the old person is dropped
  let busy = false;

  // sign-out or a refused token: nothing of the last person stays
  function forget() { answers.clear(); round += 1; }

  // a count is a finite positive number or a plain digit string; anything else is no count
  function countOf(value) {
    const n = typeof value === "number" ? value : (typeof value === "string" && /^\d{1,15}$/.test(value) ? Number(value) : NaN);
    return Number.isFinite(n) && n >= 1 ? Math.floor(n) : 0;
  }

  function clean(payload) {
    const counts = {};
    SHOWN.forEach((name) => {
      const n = countOf(payload && typeof payload === "object" ? payload[name] : 0);
      if (n > 0) counts[name] = n;
    });
    return counts;
  }

  function routesOf() {
    const routes = new Set();
    K.areas().forEach((area) => {
      const entry = area.entry || {};
      if (entry.counts) routes.add(entry.counts);
      (entry.panels || []).forEach((panel) => { if (panel.counts) routes.add(panel.counts); });
    });
    return [...routes];
  }

  async function ask(route) {
    const known = answers.get(route) || { counts: {}, fails: 0, skip: 0 };
    answers.set(route, known);
    if (known.skip > 0) { known.skip -= 1; return false; }
    const before = JSON.stringify(known.counts);
    const mine = round;
    try {
      const counts = clean(await api(route, { signal: AbortSignal.timeout(ASK_TIMEOUT_MS) }));
      if (mine !== round) return false;
      known.counts = counts;
      known.fails = 0;
    } catch (error) {
      if (error instanceof AuthError) throw error;
      if (mine !== round) return false;
      known.counts = {};
      known.fails += 1;
      known.skip = Math.min(2 ** known.fails, MAX_SKIP) - 1;
    }
    return before !== JSON.stringify(known.counts);
  }

  // asks every declared route once; true when something on screen would change
  async function refresh() {
    if (busy) return false; // a round is still in flight: this tick skips
    busy = true;
    try {
      const changed = await Promise.all(routesOf().map(ask));
      return changed.some(Boolean);
    } finally {
      busy = false;
    }
  }

  const countsOf = (route) => (route && answers.has(route) ? answers.get(route).counts : {});

  // an area counts what it declares itself, else what its panels add up to
  function areaCounts(area) {
    const entry = area.entry || {};
    if (entry.counts) return countsOf(entry.counts);
    const total = {};
    (entry.panels || []).forEach((panel) => {
      Object.entries(countsOf(panel.counts)).forEach(([name, n]) => { total[name] = (total[name] || 0) + n; });
    });
    return total;
  }

  const panelCounts = (panel) => countsOf(panel.counts);
  const shownStates = (counts) => SHOWN.filter((name) => counts[name] > 0 && bubbleStates().includes(name));

  // the colour a state has right now as #rrggbb, whoever set it (the core, the theme or the person)
  function colourOf(name) {
    const probe = el("span", { "aria-hidden": "true" });
    probe.style.cssText = `display:none;background-color:var(--state-${name})`;
    document.body.append(probe);
    const rgb = /rgba?\((\d+),\s*(\d+),\s*(\d+)/.exec(getComputedStyle(probe).backgroundColor);
    probe.remove();
    return rgb ? `#${rgb.slice(1, 4).map((n) => Number(n).toString(16).padStart(2, "0")).join("")}` : "";
  }

  // the person's colours over the core's, and the text colour of each bubble: of the two inks the one
  // that contrasts more with the bubble (called again whenever the theme or the choice changes)
  let ignoredNow = []; // states whose saved colour is too faint on this theme: the core's colour shows
  const ignored = () => ignoredNow;

  // the themes the person sees, as the daemon reads them: the chosen theme (its own panel), else the dark and
  // the light one (the system, or a name that is not installed)
  function themesInUse() {
    const all = ((state.themes && state.themes.themes) || []).filter((theme) => theme.panel);
    const chosen = ((state.prefs && state.prefs.settings) || {}).theme;
    const mine = all.filter((theme) => theme.name === chosen);
    return mine.length ? mine : all.filter((theme) => ["graphite", "light"].includes(theme.name));
  }

  function applyStates() {
    const root = document.documentElement;
    const colours = choice().colors || {};
    const panel = getComputedStyle(root).getPropertyValue("--kdx-panel").trim(); // the theme on screen now
    ignoredNow = ALL.filter((name) => colours[name] && /^#[0-9a-f]{6}$/i.test(panel) && K.contrast(colours[name], panel) < 3);
    ALL.forEach((name) => (colours[name] && !ignoredNow.includes(name) ? root.style.setProperty(`--state-${name}`, colours[name]) : root.style.removeProperty(`--state-${name}`)));
    SHOWN.forEach((name) => {
      const colour = colourOf(name);
      if (colour) root.style.setProperty(`--bubble-ink-${name}`, INK.reduce((best, ink) => (K.contrast(colour, ink) > K.contrast(colour, best) ? ink : best)));
    });
  }
  const wordsFor = (name, n) => tf(WORDS[name], { n });

  // the sentence a screen reader gets: "Open tickets: Waiting for you: 3, Errors: 1"
  function describe(title, counts) {
    const states = shownStates(counts);
    if (!states.length) return title;
    return tf("{title}: {list}", { title, list: states.map((name) => wordsFor(name, counts[name])).join(", ") });
  }

  function bubble(name, number, title) {
    const dot = choice().bubble_style === "dot"; // the icon stays; the number is in the title
    const node = el("span", { class: `bubble state-${name}${dot ? " dot" : ""}` }, [icon(`state-${name}`, 12), ...(dot ? [] : [el("span", { class: "n", plain: number > CAP ? `${CAP}+` : String(number) })])]);
    node.setAttribute("title", title);
    return node;
  }

  // up to three bubbles, one per state, most severe first (side list); null when nothing waits
  function sideBubbles(counts) {
    const states = shownStates(counts).slice(0, MAX_BUBBLES);
    if (!states.length) return null;
    return el("span", { class: "bubbles", "aria-hidden": "true" }, states.map((name) => bubble(name, counts[name], wordsFor(name, counts[name]))));
  }

  // one bubble on the ribbon icon: the sum of what is shown, in the colour of the most severe
  function ribbonBubble(counts) {
    const states = shownStates(counts);
    if (!states.length) return null;
    const sum = states.reduce((total, name) => total + counts[name], 0);
    const node = bubble(states[0], sum, states.map((name) => wordsFor(name, counts[name])).join(", "));
    node.classList.add("on-ribbon");
    node.setAttribute("aria-hidden", "true");
    return node;
  }

  K.status = { refresh, forget, areaCounts, panelCounts, sideBubbles, ribbonBubble, describe, applyStates, colourOf, ignored, themesInUse };
});
