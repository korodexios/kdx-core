// kdx-core shell: one window (ribbon, side list, tabs, bottom panel, inspector) drawn from
// the control plane. It reads /api/v1/ui/manifest (areas, sections, panels), /api/v1/ui/theme
// and /api/v1/ui/prefs (layout); everything it can do, `kdx ui layout|theme|prefs` can do too.
// Every value from the daemon is written with textContent, never as HTML.
"use strict";

(function () {
  const TOKEN_HEADER = "X-Kdx-Token";
  const SAVE_DELAY_MS = 400;
  const COUNTS_MS = 15000;
  const STEP = 12;
  const PANES = ["ribbon", "side", "bottom", "inspector"];
  const LIMITS = { side: [120, 600, 280], bottom: [60, 800, 150], inspector: [160, 700, 280] };
  const VARS = { side: "--side-w", bottom: "--bottom-h", inspector: "--inspector-w" };
  const SVG_NS = "http://www.w3.org/2000/svg";
  const ICONS = {
    // A general vocabulary a module names in its [ui] `icon`; an unknown name draws `module`.
    home: "M4 11l8-7 8 7|M6 10v10h12V10",
    list: "M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01",
    more: "M5 12h.01M12 12h.01M19 12h.01",
    document: "M6 3h9l4 4v14H6z|M14 3v5h5M9 13h7M9 17h5",
    folder: "M3 6h6l2 2h10v11H3z",
    search: "M17 11a6 6 0 1 1-12 0 6 6 0 0 1 12 0z|M20 20l-4-4",
    task: "M5 4h14v12H9l-4 4z|M9 9l2 2 4-4",
    shield: "M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6z",
    chip: "M7 5h10a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z|M9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3",
    pulse: "M3 12h4l3-7 4 14 3-7h4",
    chart: "M4 20V10M10 20V4M16 20v-8M22 20H2",
    database: "M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3z|M4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6",
    bell: "M6 16v-5a6 6 0 0 1 12 0v5l2 2H4z|M10 20a2 2 0 0 0 4 0",
    user: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8z|M4 21a8 8 0 0 1 16 0",
    play: "M7 4l13 8-13 8z",
    system: "M12 3l8 4.5v9L12 21l-8-4.5v-9z|M14.5 12a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0z",
    settings: "M4 7h10M18 7h2M4 17h2M10 17h10|M18 7a2 2 0 1 1-4 0 2 2 0 0 1 4 0z|M10 17a2 2 0 1 1-4 0 2 2 0 0 1 4 0z",
    module: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z",
    logo: "M12 3l8 4.5v9L12 21l-8-4.5v-9z|M12 12l8-4.5M12 12v9M12 12L4 7.5",
    "pane-ribbon": "M4 5h16v14H4z|M8 5v14",
    "pane-side": "M4 5h16v14H4z|M10 5v14M4 10h6M4 14h6",
    "pane-bottom": "M4 5h16v14H4z|M4 14h16",
    "pane-inspector": "M4 5h16v14H4z|M14 5v14",
    "pane-split": "M4 5h16v14H4z|M12 5v14M4 12h8",
    focus: "M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5",
    chevron: "M9 6l6 6-6 6",
    collapse: "M7 9l5-5 5 5M7 15l5 5 5-5",
    ribbon: "M9 6l6 6-6 6",
    external: "M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5",
    star: "M12 3l2.8 5.7 6.2.9-4.5 4.4 1.1 6.2L12 17.3 6.4 20.2l1.1-6.2L3 9.6l6.2-.9z",
    help: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z|M9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6V14|M12 17h.01",
  };

  const state = {
    inspected: null, // { area, module, panelId, key } of the table row shown in the inspector
    token: "", manifest: null, prefs: null, themes: null, status: null,
    catalog: [], me: null,
    area: "", tabs: [], active: "", activeB: "", focus: "a", selected: null,
    trees: {}, open: new Set(), timers: [], timersB: [], dockTimers: [],
    live: new Set(), streaming: false, media: new Map(), sideFilter: {}, lastTab: {},
  };
  const K = {}; // what the parts (shell-builtin.js) may use; filled in below
  const $ = (id) => document.getElementById(id);

  // ---- language ----------------------------------------------------------------
  // The shell's own texts live in the daemon's catalogues (domain kdx-web), the same
  // ones the classic console uses. Static elements keep their English in data-en so a switch
  // always translates from the source; text from the daemon (labels, rows) is never looked up.

  const TRANSLATED_ATTRS = ["title", "aria-label", "placeholder"];
  const LANGUAGE_NAMES = { en: "English", sk: "Slovenčina", cs: "Čeština", de: "Deutsch", es: "Español", fr: "Français", pl: "Polski" };
  const KEEP_AS_IS = new Set(["state-pill", "toast", "app-name", "crumb-area", "crumb-item", "status-state", "status-uptime", "status-version", "status-save", "status-user"]);
  const i18n = { locale: "en", messages: {}, locales: ["en"] };

  function t(text) {
    const key = String(text);
    return Object.prototype.hasOwnProperty.call(i18n.messages, key) ? i18n.messages[key] : key;
  }

  // a module's own words first (its manifest entry carries them in the page language), then the console's
  function tm(entry, text) {
    const words = (entry && entry.messages) || {};
    const key = String(text);
    return Object.prototype.hasOwnProperty.call(words, key) ? words[key] : t(key);
  }

  // words the device dot (device-indicator.js) shows, translated like every console string
  const DEVICE_WORDS = { microphone: () => t("microphone"), camera: () => t("camera"),
    screen: () => t("screen"), location: () => t("location"), "in use": () => t("in use"),
    "Click to stop": () => t("Click to stop") };
  window.t = (text) => (DEVICE_WORDS[text] ? DEVICE_WORDS[text]() : text);


  // a sentence with values in it: the sentence is translated, the values are filled in after
  function tf(text, fields) {
    return t(text).replace(/\{(\w+)\}/g, (match, name) => (name in fields ? String(fields[name]) : match));
  }

  const squash = (text) => text.replace(/\s+/g, " ").trim();

  function markStatic() {
    document.querySelectorAll("body *").forEach((node) => {
      if (KEEP_AS_IS.has(node.id) || ["SCRIPT", "STYLE", "OPTION", "CODE", "PRE"].includes(node.tagName)) return;
      if (node.children.length === 0 && node.childNodes.length === 1 && node.firstChild.nodeType === 3) {
        const text = squash(node.textContent);
        if (text) node.dataset.en = text;
      }
      TRANSLATED_ATTRS.forEach((attr) => { if (node.hasAttribute(attr)) node.setAttribute(`data-en-${attr}`, node.getAttribute(attr)); });
    });
  }

  function applyStatic() {
    document.documentElement.lang = i18n.locale;
    document.querySelectorAll("[data-en]").forEach((node) => { node.textContent = t(node.dataset.en); });
    TRANSLATED_ATTRS.forEach((attr) => {
      document.querySelectorAll(`[data-en-${attr}]`).forEach((node) => node.setAttribute(attr, t(node.getAttribute(`data-en-${attr}`))));
    });
  }

  async function loadI18n(requested) {
    const query = requested ? `?locale=${encodeURIComponent(requested)}` : "";
    const payload = await api(`/api/v1/ui/i18n${query}`);
    i18n.locale = payload.locale || "en";
    i18n.messages = payload.messages || {};
    i18n.locales = payload.locales || ["en"];
    applyStatic();
  }

  // the languages the daemon has catalogues for, as [code, name]; a change reloads the page
  const languages = () => i18n.locales.map((code) => [code, LANGUAGE_NAMES[code] || code]);
  function setLocale(code) {
    api("/api/v1/ui/prefs", { method: "PATCH", body: { settings: { locale: code } } }).then(() => location.reload()).catch((e) => toast(e.message, true));
  }

  // ---- helpers ---------------------------------------------------------------

  function el(tag, props, children) {
    const node = document.createElement(tag);
    Object.entries(props || {}).forEach(([key, value]) => {
      if (value === undefined || value === null || value === false) return;
      if (key === "text") node.textContent = t(value);
      else if (key === "plain") node.textContent = String(value);
      else if (TRANSLATED_ATTRS.includes(key)) node.setAttribute(key, t(value));
      else if (key === "class") node.className = value;
      else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else node.setAttribute(key, value === true ? "" : value);
    });
    (children || []).forEach((child) => node.append(child));
    return node;
  }

  function icon(name, size) {
    const svg = document.createElementNS(SVG_NS, "svg");
    const px = String(size || 20);
    [["width", px], ["height", px], ["viewBox", "0 0 24 24"], ["fill", "none"], ["stroke", "currentColor"],
      ["stroke-width", "1.5"], ["stroke-linecap", "round"], ["stroke-linejoin", "round"], ["aria-hidden", "true"]]
      .forEach(([key, value]) => svg.setAttribute(key, value));
    (ICONS[name] || ICONS.module).split("|").forEach((d) => {
      const path = document.createElementNS(SVG_NS, "path");
      path.setAttribute("d", d);
      svg.append(path);
    });
    return svg;
  }

  function toast(message, isError) {
    const box = $("toast");
    box.textContent = message;
    box.className = isError ? "toast error" : "toast";
    box.hidden = false;
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => { box.hidden = true; }, 4000);
  }

  // a token is never read from the address: 'kdx ui' signs in with a one-time code instead
  function readToken() {
    return KdxToken.read();
  }

  // the gate offers only the durations the server's policy allows (token-store.js)
  function fillKeep() {
    const select = $("token-keep");
    const options = KdxToken.options();
    select.replaceChildren(...options.map((item) => el("option", { value: item.id, text: t(item.label) })));
    select.value = KdxToken.defaultChoice();
    select.closest("label").hidden = options.length < 2;
  }

  class AuthError extends Error {}

  async function api(path, options) {
    const { ok, status, payload } = await call(path, options);
    if (!ok) throw Object.assign(new Error(payload.error || `HTTP ${status}`), { status });
    return payload;
  }

  // the token header only while a token is held; an empty header is never sent
  function authHeaders() { return state.token ? { [TOKEN_HEADER]: state.token } : {}; }

  // like api(), but a refusal (HTTP 4xx) is returned, not thrown: a command's own error is output
  async function call(path, options) {
    const opts = options || {};
    const send = () => {
      // module routes answer in the page language; before it is known the browser's own header stands
      const headers = Object.assign(Object.keys(i18n.messages).length ? { "Accept-Language": i18n.locale } : {}, authHeaders());
      let body;
      if (opts.body !== undefined) {
        headers["Content-Type"] = "application/json";
        body = JSON.stringify(opts.body);
      }
      return fetch(path, { method: opts.method || "GET", headers, body, cache: "no-store", signal: opts.signal });
    };
    const carried = Boolean(state.token);
    let response = await send();
    // a stale kept token must not hide a valid session cookie: forget it and ask once more
    if (response.status === 401 && carried && KdxToken.policy.cookie) {
      KdxToken.drop();
      state.token = "";
      response = await send();
    }
    let payload = {};
    try { payload = await response.json(); } catch (e) { payload = {}; }
    if (response.status === 401) throw new AuthError(payload.error || "token rejected");
    return { ok: response.ok, status: response.status, payload };
  }

  function dig(value, path) {
    if (!path) return value;
    return String(path).split(".").reduce((node, key) => (node === null || node === undefined ? undefined : node[key]), value);
  }

  function fmt(value) {
    if (value === null || value === undefined) return "-";
    return typeof value === "object" ? JSON.stringify(value) : String(value);
  }

  // {node} in a panel source or argument is the id of the tree node chosen in the side list
  // (empty until one is); in a URL it is encoded so no id can add a parameter or a path step
  const nodeId = () => (state.selected && state.selected.node ? String(state.selected.node.id) : "");
  const withNode = (text, urlSafe = true) => String(text).replace(/\{node\}/g, () => (urlSafe ? encodeURIComponent(nodeId()) : nodeId()));
  const usesNode = (panel) => [panel.source, panel.detail && panel.detail.source].some((s) => typeof s === "string" && s.includes("{node}"))
    || Object.values(panel.args || {}).some((v) => typeof v === "string" && v.includes("{node}"))
    || (panel.buttons || []).some((b) => Object.values(b.args || {}).some((v) => typeof v === "string" && v.includes("{node}")));
  const nodeArgs = (args) => {
    const out = {};
    Object.entries(args || {}).forEach(([name, value]) => { out[name] = typeof value === "string" ? withNode(value, false) : value; });
    return out;
  };

  // one long text is a wrapped block, a list or object folds away, a short value stays a line
  const LONG_TEXT = 200;
  function valueNode(value, kind) {
    if (value !== null && typeof value === "object") {
      const size = Array.isArray(value) ? value.length : Object.keys(value).length;
      const label = Array.isArray(value) ? tf("{count} items", { count: size }) : tf("{count} keys", { count: size });
      return el("details", { class: "fold" }, [el("summary", { plain: label }), el("pre", { class: "block", plain: JSON.stringify(value, null, 2) })]);
    }
    const drawn = K.kindNode(value, kind); // time, bytes, duration, prose: as the table draws them (shell-detail.js)
    if (drawn) return drawn;
    const text = fmt(value);
    const long = typeof value === "string" && (text.length > LONG_TEXT || text.includes("\n"));
    if (kind === "text" || (long && kind !== "line")) return el("pre", { class: "block", plain: text });
    return document.createTextNode(text);
  }

  // with a context ({area, panel, technical, show}) hashes, ids and the like fold under "Technical details" (shell-detail.js)
  function pairList(pairs, kinds, ctx) {
    const own = kinds || (ctx && ctx.kinds) || {}; // a detail names its kinds; a table row's come from its columns
    const make = (items) => {
      const list = el("dl", { class: "kv" });
      items.forEach(([key, value]) => list.append(el("dt", { plain: K.labelOf(ctx, key) }), el("dd", {}, [valueNode(value, own[key])])));
      return list;
    };
    return ctx && K.technical ? K.technical.view(pairs, own, ctx, make) : make(pairs);
  }

  const clamp = (value, low, high) => Math.max(low, Math.min(high, value));
  const narrow = () => window.matchMedia("(max-width: 699px)").matches;
  const drawer = () => window.matchMedia("(max-width: 899px)").matches; // the side list lies over the page

  // ---- layout (sizes, hidden panes, ribbon mode) kept on the daemon ----------------

  function layout() { return (state.prefs && state.prefs.layout) || {}; }
  function hidden() { return layout().hidden || []; }
  // the bottom panel and the inspector show only when they hold something, unless the person
  // turned them on (layout.shown): then they stay, and an empty one says how to fill it
  const AUTO = { bottom: "no-dock", inspector: "no-inspect" };
  function paneVisible(pane) {
    if (pane === "side") return K.menus.shape() !== ""; // the list, or the chips in its place
    if (hidden().includes(pane)) return false;
    return !AUTO[pane] || (layout().shown || []).includes(pane) || !$("app").classList.contains(AUTO[pane]);
  }
  function sizeOf(key) { return (layout().sizes || {})[key] || LIMITS[key][2]; }

  // Favourites and the docked panels are lists that two open windows both change: the change goes on
  // top of what is stored at the moment of saving, so the other window's pin is not lost.
  let listChanges = [];
  function changeList(key, id, on) {
    const edit = (list) => { const rest = (list || []).filter((item) => item !== id); return on ? [...rest, id] : rest; };
    listChanges.push([key, edit]);
    saveLayout({ [key]: edit(layout()[key]) });
  }

  async function onTopOfStored(body) {
    const changes = listChanges; listChanges = [];
    if (!changes.length) return body;
    const stored = (await api("/api/v1/ui/prefs")).layout || {};
    changes.forEach(([key, edit]) => { stored[key] = edit(stored[key]); body[key] = state.prefs.layout[key] = stored[key]; });
    return body;
  }

  let pending = null;
  function saveLayout(change) {
    const merged = Object.assign({}, state.prefs.layout || {});
    Object.entries(change).forEach(([key, value]) => {
      if (key === "sizes") {
        const sizes = Object.assign({}, merged.sizes || {});
        Object.entries(value).forEach(([pane, px]) => { if (px === null) delete sizes[pane]; else sizes[pane] = px; });
        merged.sizes = sizes;
      } else if (key === "views") {
        const views = Object.assign({}, merged.views || {}); // per panel, like sizes per pane
        Object.entries(value).forEach(([panel, view]) => { if (view === null) delete views[panel]; else views[panel] = view; });
        merged.views = views;
      } else merged[key] = value;
    });
    state.prefs.layout = merged;
    pending = pending || {};
    Object.entries(change).forEach(([key, value]) => {
      pending[key] = key === "sizes" || key === "views" ? Object.assign({}, pending[key] || {}, value) : value;
    });
    clearTimeout(saveLayout.timer);
    saved("saving");
    saveLayout.timer = setTimeout(async () => {
      const body = pending; pending = null;
      try { await api("/api/v1/ui/prefs", { method: "PATCH", body: { layout: await onTopOfStored(body) } }); saved("saved"); }
      catch (error) { saved("failed"); toast(tf("layout not saved: {reason}", { reason: error.message }), true); }
    }, SAVE_DELAY_MS);
  }

  // what the status bar says about the last change: Saving..., Saved, Not saved
  function saved(phase) {
    const words = { saving: "Saving...", saved: "Saved", failed: "Not saved" };
    $("status-save").textContent = t(words[phase]);
    $("status-save").className = phase === "failed" ? "save-failed" : "";
  }

  function applyLayout() {
    const root = document.documentElement;
    Object.keys(LIMITS).forEach((key) => root.style.setProperty(VARS[key], `${sizeOf(key)}px`));
    const off = hidden();
    $("ribbon").hidden = off.includes("ribbon");
    K.menus.apply();
    $("bottom").hidden = $("split-bottom").hidden = off.includes("bottom");
    $("inspector").hidden = $("split-inspector").hidden = off.includes("inspector");
    Object.keys(AUTO).forEach((pane) => $("app").classList.toggle(`keep-${pane}`, (layout().shown || []).includes(pane)));
    $("ribbon").classList.toggle("labels", layout().ribbon !== "icons"); // labels unless chosen off
    const mode = splitMode();
    $("surfaces").className = `surfaces ${mode === "off" ? "" : mode}`;
    $("surface-b").hidden = mode === "off";
    K.onLayout.forEach((hook) => hook());
  }

  function setHidden(list) {
    saveLayout({ hidden: PANES.filter((pane) => list.includes(pane)) });
    applyLayout();
  }

  function togglePane(pane) {
    if (pane === "side" && drawer() && !$("side").hidden) { $("app").classList.toggle("hide-side"); return; }
    if (pane === "side") { K.menus.toggle(); return; }
    if (pane === "inspector" && window.matchMedia("(max-width: 1099px)").matches) { $("app").classList.toggle("show-inspector"); return; }
    if (pane === "split") {
      const order = ["off", "vertical", "horizontal"];
      setSplit(order[(order.indexOf(layout().split || "off") + 1) % order.length]);
      return;
    }
    const off = new Set(hidden());
    if (pane === "focus") { setHidden(PANES.every((p) => off.has(p)) ? [] : PANES); return; }
    if (AUTO[pane]) {
      // what the box shows is what is on screen: a visible pane hides, a missing one stays shown
      const on = !paneVisible(pane);
      const shown = (layout().shown || []).filter((item) => item !== pane);
      if (on) off.delete(pane); else off.add(pane);
      saveLayout({ shown: on ? [...shown, pane] : shown });
      setHidden([...off]);
      return;
    }
    if (off.has(pane)) off.delete(pane); else off.add(pane);
    setHidden([...off]);
  }

  // ---- splitters: pointer, touch and arrow keys ---------------------------------

  function setSize(key, px, persist) {
    const [low, high] = LIMITS[key];
    const value = clamp(Math.round(px), low, high);
    document.documentElement.style.setProperty(VARS[key], `${value}px`);
    if (persist) saveLayout({ sizes: { [key]: value } });
    return value;
  }

  function splitter(button, key, axis, sign) {
    button.addEventListener("pointerdown", (event) => {
      event.preventDefault();
      button.setPointerCapture(event.pointerId);
      button.classList.add("dragging");
      const start = axis === "x" ? event.clientX : event.clientY;
      const base = sizeOf(key);
      let last = base;
      const move = (ev) => { last = setSize(key, base + sign * ((axis === "x" ? ev.clientX : ev.clientY) - start), false); };
      const stop = () => {
        button.classList.remove("dragging");
        button.removeEventListener("pointermove", move);
        button.removeEventListener("pointerup", stop);
        button.removeEventListener("pointercancel", stop);
        saveLayout({ sizes: { [key]: last } });
      };
      button.addEventListener("pointermove", move);
      button.addEventListener("pointerup", stop);
      button.addEventListener("pointercancel", stop);
    });
    button.addEventListener("keydown", (event) => {
      const grow = axis === "x" ? (sign > 0 ? "ArrowRight" : "ArrowLeft") : "ArrowUp";
      const shrink = axis === "x" ? (sign > 0 ? "ArrowLeft" : "ArrowRight") : "ArrowDown";
      if (event.key !== grow && event.key !== shrink) return;
      event.preventDefault();
      setSize(key, sizeOf(key) + (event.key === grow ? STEP : -STEP), true);
    });
    button.addEventListener("dblclick", () => {
      setSize(key, LIMITS[key][2], false);
      saveLayout({ sizes: { [key]: null } });
    });
  }

  // ---- theme ------------------------------------------------------------------

  function applyTokens(tokens) {
    const root = document.documentElement;
    Object.entries(tokens || {}).forEach(([name, value]) => root.style.setProperty(`--kdx-${name}`, value));
    // the browser's own parts (scroll bars, date pickers) follow the theme, not the system
    const page = (tokens || {}).bg || "";
    if (/^#[0-9a-f]{6}$/i.test(page)) root.style.colorScheme = contrast(page, "#000000") < 4.6 ? "dark" : "light";
  }

  async function loadTheme() {
    let payload = await api("/api/v1/ui/theme");
    state.themes = payload;
    if (payload.system) {
      const dark = window.matchMedia("(prefers-color-scheme: dark)").matches;
      payload = await api(`/api/v1/ui/theme?name=${encodeURIComponent(dark ? payload.system.dark : payload.system.light)}`);
    }
    applyTokens(payload.tokens);
    applyLook();
    (payload.problems || []).forEach((problem) => toast(problem, true));
  }

  // the person's look over the theme: accent colour, density and text size (kdx ui look)
  function onColour(hex) {
    const [r, g, b] = [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16) / 255)
      .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.18 ? "#17161c" : "#ffffff";
  }

  // WCAG contrast ratio of two #rrggbb colours (1 to 21), the same sum as kdx ui theme check
  function contrast(first, second) {
    const lum = (hex) => [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16) / 255)
      .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)).reduce((sum, c, i) => sum + [0.2126, 0.7152, 0.0722][i] * c, 0);
    const [high, low] = [lum(first), lum(second)].sort((a, b) => b - a);
    return (high + 0.05) / (low + 0.05);
  }

  function applyLook() {
    const look = (state.prefs && state.prefs.settings) || {};
    const root = document.documentElement;
    if (/^#[0-9a-f]{6}$/i.test(look.accent || "")) {
      root.style.setProperty("--kdx-accent", look.accent);
      root.style.setProperty("--kdx-on-accent", onColour(look.accent));
    }
    if (K.status) K.status.applyStates();
    root.classList.toggle("density-compact", look.density === "compact");
    ["small", "large"].forEach((size) => root.classList.toggle(`font-${size}`, look.font_size === size));
  }

  async function chooseTheme(name) {
    await api("/api/v1/ui/prefs", { method: "PATCH", body: { settings: { theme: name } } });
    state.prefs.settings = Object.assign({}, state.prefs.settings, { theme: name });
    await loadTheme();
  }

  // ---- areas and the ribbon -------------------------------------------------------

  // a person's own names, order and hidden entries (prefs nav / panels) over the declared list;
  // Settings and Help never hide, so nobody can lock themself out of undoing it
  function overlay(list, section, keyOf) {
    const own = (state.prefs && state.prefs[section]) || {};
    return list.map((item, index) => ({ item, index, own: own[keyOf(item)] || {} }))
      .filter(({ item, own: mine }) => !mine.hidden || item.id === "settings" || item.id === "help")
      .sort((a, b) => (a.own.order ?? 1000 + a.index) - (b.own.order ?? 1000 + b.index))
      .map(({ item, own: mine }) => (mine.label ? Object.assign({}, item, { title: mine.label, plainTitle: true }) : item));
  }

  function areas() {
    const all = declaredAreas();
    return [...overlay(all.filter((area) => area.position === "top"), "nav", (area) => area.id),
      ...overlay(all.filter((area) => area.position !== "top"), "nav", (area) => area.id)];
  }

  // Home first, then the modules' areas, then the built-in tools (shell-builtin.js) and Settings
  function declaredAreas() {
    const builtin = K.builtinAreas ? K.builtinAreas() : [];
    const taken = new Set([...builtin.map((area) => area.id), "settings"]);
    const fromModules = (state.manifest.modules || []).filter((entry) => !taken.has(entry.module)).map((entry) => ({
      id: entry.module, title: entry.title || entry.module, icon: entry.icon, position: entry.position || "top", entry,
    }));
    return [...builtin.filter((area) => area.position === "top"), ...fromModules, ...builtin.filter((area) => area.position !== "top" && !area.last),
      { id: "settings", title: t("Settings"), icon: "settings", position: "bottom", builtin: true, panels: settingsPanels },
      ...builtin.filter((area) => area.last)];
  }

  function currentArea() { return areas().find((area) => area.id === state.area) || areas()[0]; }

  function renderRibbon() {
    const nav = $("ribbon");
    const make = (area) => {
      const button = el("button", {
        type: "button", class: "ribbon-item", title: area.title, "aria-label": area.title, "data-area": area.id,
        "aria-current": String(area.id === state.area), onclick: () => selectArea(area.id),
      });
      button.append(icon(area.icon), el("span", { class: "label", text: area.title }));
      const counts = K.status.areaCounts(area);
      const bubble = K.status.ribbonBubble(counts);
      if (bubble) {
        button.append(bubble);
        button.setAttribute("aria-label", K.status.describe(area.title, counts));
        button.title = K.status.describe(area.title, counts);
      }
      return button;
    };
    const all = areas();
    const expand = el("button", {
      type: "button", class: "ribbon-item expand", title: "Expand or shrink the ribbon", "aria-label": "Expand or shrink the ribbon",
      onclick: () => { saveLayout({ ribbon: layout().ribbon === "icons" ? "labels" : "icons" }); applyLayout(); },
    });
    expand.append(icon("ribbon"));
    nav.onkeydown = ribbonKeys;
    keepFocus(nav, () => nav.replaceChildren(...all.filter((a) => a.position === "top").map(make), el("span", { class: "spacer" }),
      ...all.filter((a) => a.position === "bottom").map(make), expand));
  }

  // up and down (left and right too) walk the areas strip; Enter or Space opens the area
  function ribbonKeys(event) {
    const items = [...$("ribbon").querySelectorAll(".ribbon-item")];
    const index = items.indexOf(document.activeElement);
    const step = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[event.key];
    if (index < 0 || !step) return;
    event.preventDefault();
    items[(index + step + items.length) % items.length].focus();
  }

  // the bubbles beside the menu items (shell-status.js): drawn again only when a count changed
  // asleep while the sign-in page shows or the tab is hidden; once more when the tab comes back
  async function refreshCounts() {
    if (!$("token-gate").hidden || document.hidden) return;
    try {
      if (await K.status.refresh()) { renderRibbon(); renderSide(); }
    } catch (error) {
      if (error instanceof AuthError) K.status.forget();
      throw error;
    }
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refreshCounts().catch(ended); });

  // a live event of a panel in an area that has counts asks them again, once for a burst of events
  const hasCounts = (area) => Boolean(area && area.entry && (area.entry.counts || (area.entry.panels || []).some((panel) => panel.counts)));
  let countsTimer = 0;
  function countsSoon() {
    clearTimeout(countsTimer);
    countsTimer = setTimeout(() => { refreshCounts().catch(() => {}); }, LIVE_DEBOUNCE_MS);
  }

  function selectArea(id) {
    state.area = id;
    state.selected = null;
    saveLayout({ area: id });
    $("crumb-area").textContent = currentArea().title;
    $("crumb-item").textContent = "";
    renderRibbon();
    renderSide();
    renderDock();
    renderInspector([]);
    const area = currentArea();
    // back to the screen this area showed last; else its first screen
    const last = state.tabs.find((tab) => tab.key === state.lastTab[area.id]);
    const first = panelsOf(area)[0];
    if (last) activate(last.key); else if (first) openPanel(area, first); else renderEmpty();
    // on a phone the list opens only when there is something to choose; one screen just shows
    const choices = panelsOf(area).length + ((area.entry && area.entry.sections) || []).length;
    if (drawer()) $("app").classList.toggle("hide-side", choices < 2);
  }

  // ---- panels of an area (module panels, System, Settings) ----------------------------

  function settingsPanels() {
    return [{ id: "appearance", type: "appearance", title: t("Appearance") }, { id: "menu", type: "menu", title: t("Menu") },
      { id: "home", type: "home-items", title: t("Home: favourites and buttons") }, { id: "layout", type: "layout", title: t("Layout") },
      // a stored user has a password to change; the shared owner token has none
      ...(state.me && state.me.name !== "owner" ? [{ id: "account", type: "account", title: t("Account") }] : [])];
  }

  function panelsOf(area) {
    return overlay(declaredPanels(area), "panels", (panel) => `${area.id}.${panel.id}`);
  }

  function declaredPanels(area) {
    if (area.builtin) return typeof area.panels === "function" ? area.panels() : (area.panels || []);
    return ((area.entry && area.entry.panels) || []).filter((panel) => panel.dock !== "bottom");
  }

  // ---- side list ---------------------------------------------------------------------

  function chevron(open, none) { const c = icon("chevron", 14); c.setAttribute("class", `chev${open ? " open" : ""}${none ? " none" : ""}`); return c; }

  function renderSide() {
    const area = currentArea();
    $("side-title").textContent = area.title;
    const body = $("side-body");
    const sections = (area.entry && area.entry.sections) || [];
    const parts = [];
    if (sections.length) sections.forEach((section) => parts.push(...sectionRows(area, section)));
    const panels = panelsOf(area);
    const needle = (state.sideFilter[area.id] || "").toLowerCase();
    if (panels.length > SIDE_FILTER_AT) parts.push(sideFilter(area));
    if (panels.length) {
      if (sections.length) parts.push(el("div", { class: "tree-section-head", text: "Panels" }));
      let group = null;
      panels.filter((panel) => !needle || `${panel.title || panel.id} ${panel.help || ""}`.toLowerCase().includes(needle)).forEach((panel) => {
        if ((panel.heading || null) !== group) { group = panel.heading || null; if (group) parts.push(el("div", { class: "tree-group", plain: group })); }
        const key = `${area.id}:${panel.id}`;
        const row = el("button", { type: "button", class: "tree-node", "data-panel": panel.id, "aria-current": state.active === key ? "page" : null, title: panel.help || null, onclick: () => openPanel(area, panel) });
        row.append(chevron(false, true), el("span", { class: "name", [panel.plainTitle ? "plain" : "text"]: panel.title || panel.id }));
        const counts = K.status.panelCounts(panel);
        const bubbles = K.status.sideBubbles(counts);
        if (bubbles) { row.append(bubbles); row.setAttribute("aria-label", K.status.describe(panel.title || panel.id, counts)); }
        row.style.paddingLeft = "8px";
        parts.push(row);
      });
    }
    const keep = document.activeElement && document.activeElement.classList.contains("side-filter");
    keepFocus(body, () => body.replaceChildren(...(parts.length ? parts : [el("div", { class: "side-note", text: "This area declares nothing to list." })])));
    if (keep) { const box = body.querySelector(".side-filter"); if (box) { box.focus(); box.setSelectionRange(box.value.length, box.value.length); } }
    K.menus.apply();
  }

  // a long list (every command, say) gets a filter box on top; what was typed is kept per area
  const SIDE_FILTER_AT = 10;
  function sideFilter(area) {
    const box = el("input", { type: "search", class: "side-filter", placeholder: "Filter", "aria-label": "Filter the list" });
    box.value = state.sideFilter[area.id] || "";
    box.addEventListener("input", () => { state.sideFilter[area.id] = box.value; renderSide(); });
    return box;
  }

  function sectionKey(area, section) { return `sec:${area.id}/${section.id}`; }

  function sectionRows(area, section) {
    const key = sectionKey(area, section);
    const closed = state.open.has(`closed:${key}`);
    const head = el("button", { type: "button", class: "tree-section-head", "aria-expanded": String(!closed), onclick: () => { toggleSet(`closed:${key}`); renderSide(); } });
    head.append(chevron(!closed), el("span", { text: section.title }));
    const rows = [head];
    if (!closed) rows.push(...levelRows(area, section, "", 0));
    return rows;
  }

  function toggleSet(key) { if (state.open.has(key)) state.open.delete(key); else state.open.add(key); persistOpen(); }

  function persistOpen() {
    const ids = [...state.open].filter((key) => /^[A-Za-z0-9_.:/-]{1,96}$/.test(key));
    saveLayout({ open: ids.slice(0, 200) });
  }

  function treeUrl(section, parent, after) {
    const params = [];
    if (parent) params.push(`parent=${encodeURIComponent(parent)}`);
    if (after) params.push(`after=${encodeURIComponent(after)}`);
    if (!params.length) return section.tree;
    return `${section.tree}${section.tree.includes("?") ? "&" : "?"}${params.join("&")}`;
  }

  // a "more" node closes a long list: its cursor fetches the next page, which is appended
  function loadMore(area, section, parent, marker) {
    const cacheKey = `${area.id}/${section.id}/${parent}`;
    const cached = state.trees[cacheKey];
    if (!cached || cached.paging) return;
    cached.paging = true;
    renderSide();
    api(treeUrl(section, parent, marker.next)).then((payload) => {
      const kept = cached.nodes.filter((n) => !n.more);
      const known = new Set(kept.map((n) => n.id));
      state.trees[cacheKey] = { nodes: [...kept, ...(payload.nodes || []).filter((n) => !known.has(n.id))] };
      renderSide();
    }).catch((error) => { cached.paging = false; toast(error.message, true); renderSide(); });
  }

  function levelRows(area, section, parent, depth) {
    const cacheKey = `${area.id}/${section.id}/${parent}`;
    const cached = state.trees[cacheKey];
    if (!cached) {
      state.trees[cacheKey] = { loading: true, nodes: [] };
      api(treeUrl(section, parent)).then((payload) => { state.trees[cacheKey] = { nodes: payload.nodes || [] }; renderSide(); })
        .catch((error) => { state.trees[cacheKey] = { nodes: [], error: error.message }; renderSide(); });
      return [el("div", { class: "side-note", text: "Loading…" })];
    }
    if (cached.error) return [el("div", { class: "side-note error", text: cached.error })];
    if (!cached.nodes.length) return depth ? [] : [el("div", { class: "side-note", text: section.empty || "Nothing here." })];
    const rows = [];
    cached.nodes.forEach((node) => {
      if (node.more) {
        const more = el("button", { type: "button", class: "tree-node more", disabled: Boolean(cached.paging), onclick: () => loadMore(area, section, parent, node) });
        more.style.paddingLeft = `${8 + depth * 16}px`;
        more.append(chevron(false, true), el("span", { class: "name", plain: cached.paging ? t("Loading…") : node.label }));
        rows.push(more);
        return;
      }
      const openKey = `${area.id}/${section.id}/${node.id}`;
      const isOpen = node.has_children && state.open.has(openKey);
      const chosen = state.selected && state.selected.key === openKey;
      const row = el("button", {
        type: "button", class: "tree-node", "aria-current": chosen ? "true" : null,
        "aria-expanded": node.has_children ? String(Boolean(isOpen)) : null,
        onclick: () => {
          state.selected = { key: openKey, node, area: area.id, section: section.id };
          if (node.has_children) toggleSet(openKey);
          showNode(area, node);
          renderSide();
        },
      });
      row.style.paddingLeft = `${8 + depth * 16}px`;
      row.append(chevron(isOpen, !node.has_children), el("span", { class: "name", plain: node.label }));
      if (node.meta) row.append(el("span", { class: `meta${node.state ? ` state-${node.state}` : ""}`, plain: node.meta }));
      rows.push(row);
      if (isOpen) rows.push(...levelRows(area, section, node.id, depth + 1));
    });
    return rows;
  }

  function showNode(area, node) {
    $("crumb-item").textContent = node.label;
    renderInspector(Object.entries({ id: node.id, label: node.label, meta: node.meta, state: node.state, opens: node.opens }).filter(([, v]) => v));
    if (node.opens) {
      const panel = ((area.entry && area.entry.panels) || []).find((p) => p.id === node.opens);
      if (panel) openPanel(area, panel); else refreshNodePanels(area);
    } else refreshNodePanels(area);
    if (drawer()) $("app").classList.add("hide-side");
  }

  // a panel whose source holds {node} shows a different answer for each chosen node
  function refreshNodePanels(area) {
    const shown = [state.active, state.activeB].map((key) => state.tabs.find((tab) => tab.key === key)).filter(Boolean);
    if (shown.some((tab) => usesNode(tab.panel))) renderPanes();
    if (((area.entry && area.entry.panels) || []).some((panel) => panel.dock === "bottom" && usesNode(panel))) renderDock();
  }

  function renderInspector(pairs, ctx) {
    const body = $("inspector-body");
    // which row of which table is shown, so a table drawn anew can refresh or clear it (renderTable)
    state.inspected = pairs.length && ctx && ctx.panel && ctx.key !== undefined
      ? { area: ctx.area && ctx.area.id, module: ctx.area && ctx.area.entry ? ctx.area.entry.module : "", panelId: ctx.panel.id, key: ctx.key } : null;
    $("app").classList.toggle("no-inspect", !pairs.length); // the inspector opens when something is picked
    if (!pairs.length) { body.replaceChildren(el("div", { class: "side-note", text: "Click a row in a table or an item in the side list: its properties show here." })); return; }
    body.replaceChildren(pairList(pairs, null, ctx));
  }

  // ---- tabs and the main surface ---------------------------------------------------

  // tabs are a choice (layout.tabs = on); by default a picked screen replaces the one shown
  const tabsOn = () => layout().tabs === "on";

  function openPanel(area, panel) {
    const key = `${area.id}:${panel.id}`;
    if (!tabsOn()) {
      // one screen per area (two in a split view): the one in the other pane stays
      const other = splitMode() === "off" ? "" : state.focus === "b" ? state.active : state.activeB;
      state.tabs = state.tabs.filter((tab) => tab.area !== area.id || tab.key === key || tab.key === other);
    }
    if (!state.tabs.some((tab) => tab.key === key)) state.tabs.push({ key, area: area.id, panel, title: panel.title || panel.id });
    activate(key);
    if (drawer()) $("app").classList.add("hide-side"); // a panel picked from the list takes the page
  }

  const shownTabs = () => state.tabs.filter((tab) => tab.area === state.area || tab.key === state.active || tab.key === state.activeB);

  function closeTabs(keys) {
    const gone = new Set(keys);
    state.tabs = state.tabs.filter((tab) => !gone.has(tab.key));
    const same = state.tabs.filter((tab) => tab.area === state.area);
    const last = same[same.length - 1];
    if (gone.has(state.activeB)) state.activeB = last ? last.key : "";
    if (gone.has(state.active)) {
      if (last) { state.focus = "a"; activate(last.key); } else { state.active = ""; renderTabs(); renderPanes(); }
    } else { renderTabs(); renderPanes(); }
  }

  const closeTab = (key) => closeTabs([key]);

  // the tab menu (shell-frame.js): close this one, the others, the ones to its right, or all
  function closeGroup(which, key) {
    const shown = shownTabs();
    const index = shown.findIndex((tab) => tab.key === key);
    const pick = { one: (tab) => tab.key === key, others: (tab) => tab.key !== key,
      right: (_tab, i) => index >= 0 && i > index, all: () => true }[which];
    closeTabs(shown.filter(pick).map((tab) => tab.key));
  }

  function setTabs(mode) {
    saveLayout({ tabs: mode === "on" ? "on" : "off" });
    if (mode !== "on") {
      // keep the screen each area shows now (two in a split view); the rest close
      const keep = new Set([state.active, state.activeB, ...Object.values(state.lastTab)]);
      state.tabs = state.tabs.filter((tab) => keep.has(tab.key));
    }
    renderTabs();
    K.onLayout.forEach((hook) => hook());
  }

  // ---- deep links: #/<area>/<panel> names the screen, so it can be bookmarked or shared ----

  function writeRoute(key) {
    const tab = state.tabs.find((item) => item.key === key);
    const route = tab ? `#/${encodeURIComponent(tab.area)}/${encodeURIComponent(tab.panel.id)}` : `#/${encodeURIComponent(state.area || "")}`;
    K.address.write(route);
  }

  function readRoute() {
    if (!location.hash.startsWith("#/")) return null;
    try {
      const [area, panel] = location.hash.slice(2).split("/").map((part) => decodeURIComponent(part || ""));
      return { area, panel };
    } catch (error) { return null; } // a cut or mistyped address: open the start page
  }

  function followRoute() {
    const route = readRoute();
    if (!route || !state.manifest) return false;
    const area = areas().find((item) => item.id === route.area);
    if (!area) return false;
    K.address.quietly(() => {
      if (state.area !== area.id) selectArea(area.id);
      const panel = route.panel && panelsOf(area).find((item) => item.id === route.panel);
      if (panel) openPanel(area, panel);
    });
    return true;
  }

  // the tab strip shows the screens opened in this area; another area keeps its own
  function renderTabs() {
    const shown = shownTabs();
    const current = state.focus === "b" && splitMode() !== "off" ? state.activeB : state.active;
    $("tabbar").hidden = !tabsOn();
    const strip = shown.map((tab) => {
      const selected = tab.key === current;
      const button = el("button", { type: "button", role: "tab", class: "tab", id: `tab-${tab.key}`, "aria-selected": String(selected),
        "aria-controls": state.focus === "b" && splitMode() !== "off" ? "surface-b" : "surface", tabindex: selected ? "0" : "-1",
        onclick: () => activate(tab.key) });
      button.append(el("span", { text: tab.title }));
      button.addEventListener("keydown", (event) => tabKeys(event, tab.key, shown));
      // a right click (or the context-menu key) opens the tab menu for this tab
      button.addEventListener("contextmenu", (event) => { event.preventDefault(); K.tabMenu(tab.key); });
      const close = el("button", { type: "button", class: "tab-close", title: "Close", "aria-label": tf("Close {title}", { title: tab.title }), text: "×",
        onclick: () => closeTab(tab.key) });
      return el("span", { class: `tab-item${selected ? " current" : ""}`, role: "presentation" }, [button, close]);
    });
    keepFocus($("tabs"), () => $("tabs").replaceChildren(...strip));
    const node = document.getElementById(`tab-${current}`);
    if (node && tabsOn()) node.parentElement.scrollIntoView({ block: "nearest", inline: "nearest" });
    $("tabbar").classList.toggle("overflow", $("tabs").scrollWidth > $("tabs").clientWidth + 1);
  }

  // left and right walk the tabs, Home and End jump, Delete closes the focused one
  function tabKeys(event, key, shown) {
    const index = shown.findIndex((tab) => tab.key === key);
    const moves = { ArrowLeft: index - 1, ArrowRight: index + 1, Home: 0, End: shown.length - 1 };
    if (event.key === "Delete") { event.preventDefault(); closeTab(key); }
    if (!(event.key in moves) || !shown.length) return;
    event.preventDefault();
    const next = shown[(moves[event.key] + shown.length) % shown.length];
    activate(next.key);
    const node = document.getElementById(`tab-${next.key}`);
    if (node) node.focus();
  }

  function renderEmpty() { renderPanes(); }

  function clearTimers(list) { list.splice(0).forEach((id) => clearInterval(id)); }

  const splitMode = () => (narrow() ? "off" : (layout().split || "off"));
  const surfaceOf = (which) => $(which === "b" ? "surface-b" : "surface");

  // a tab opens in the pane that has the focus; with the split off that is always the first
  function activate(key) {
    if (state.focus === "b" && splitMode() !== "off") state.activeB = key; else state.active = key;
    const tab = state.tabs.find((item) => item.key === key);
    if (tab) state.lastTab[tab.area] = key;
    writeRoute(key);
    renderTabs();
    renderSide();
    renderPanes();
  }

  function renderPanes() {
    clearTimers(state.timers);
    clearTimers(state.timersB);
    keepFocus($("surface"), () => drawPane("a", state.active, state.timers));
    if (splitMode() !== "off") keepFocus($("surface-b"), () => drawPane("b", state.activeB, state.timersB));
    $("surface").classList.toggle("focused", state.focus === "a");
    $("surface-b").classList.toggle("focused", state.focus === "b");
  }

  function drawPane(which, key, timers) {
    const surface = surfaceOf(which);
    surface.replaceChildren();
    surface.classList.remove("filled");
    const tab = state.tabs.find((t) => t.key === key);
    if (!tab) { surface.append(el("p", { class: "empty", text: "Pick something in the side list. Every panel a module declares in its [ui] table appears here, with no GUI code." })); return; }
    const area = areas().find((a) => a.id === tab.area);
    const name = { [tab.panel.plainTitle ? "plain" : "text"]: tab.title };
    // a bare page names itself: its title is only read out, its buttons are in the View menu
    surface.append(tab.panel.bare ? el("h1", { class: "sr-only", ...name })
      : el("div", { class: "title-row" }, [el("h1", name), el("span", { class: "pins" }, screenButtons(tab))])); // the card carries the help
    surface.classList.toggle("filled", tab.panel.type === "embed" && tab.panel.height === "fill"); // the page is the screen
    const card = panelCard(tab.panel, area, timers);
    card.classList.add("solo"); // the title above names it; the card keeps only its help and body
    surface.append(card);
  }

  const screenButtons = (tab) => [ownPage(tab.panel), pinButton(tab), tab.area === "home" ? null : dockButton(tab)].filter(Boolean);

  // a framed page has an address of its own: a plain link, so it opens in a new tab without the console
  function ownPage(panel) {
    if (panel.type !== "embed") return null;
    return el("a", { class: "plain pin", title: "Open on its own", href: panel.src, target: "_blank", rel: "noopener" }, [icon("external", 16), el("span", { text: "Open on its own" })]);
  }

  // a star beside the title pins the panel to Home (layout.favorites, kdx ui menu --favorite)
  function pinButton(tab) {
    const id = `${tab.area}/${tab.panel.id}`;
    const pinned = () => (layout().favorites || []).includes(id);
    const button = el("button", { type: "button", class: "plain pin" });
    const draw = () => {
      const star = icon("star", 16);
      if (pinned()) star.setAttribute("fill", "currentColor");
      button.replaceChildren(star, el("span", { text: pinned() ? "Pinned to Home" : "Pin to Home" }));
      button.title = t(pinned() ? "Pinned to Home" : "Pin to Home");
      button.setAttribute("aria-pressed", String(pinned()));
    };
    button.addEventListener("click", () => { changeList("favorites", id, !pinned()); draw(); });
    draw();
    return button;
  }

  // pins the panel to the bottom panel, where it stays in every area (layout.docked,
  // kdx ui layout set --dock AREA/PANEL)
  const docked = () => layout().docked || [];
  function setDocked(id, on) {
    changeList("docked", id, on);
    if (on && hidden().includes("bottom")) setHidden(hidden().filter((pane) => pane !== "bottom"));
    renderDock();
  }

  function dockButton(tab) {
    const id = `${tab.area}/${tab.panel.id}`;
    const button = el("button", { type: "button", class: "plain pin" });
    const draw = () => {
      const on = docked().includes(id);
      button.replaceChildren(icon("pane-bottom", 16), el("span", { text: on ? "In the bottom panel" : "Pin to the bottom panel" }));
      button.title = t(on ? "In the bottom panel" : "Pin to the bottom panel");
      button.setAttribute("aria-pressed", String(on));
    };
    button.addEventListener("click", () => { setDocked(id, !docked().includes(id)); draw(); });
    draw();
    return button;
  }

  function setSplit(mode) {
    saveLayout({ split: mode });
    if (mode !== "off" && !state.activeB) state.activeB = state.active;
    state.focus = "a";
    applyLayout();
    renderTabs();
    renderPanes();
  }

  function renderDock() {
    clearTimers(state.dockTimers);
    const area = currentArea();
    const cards = ((area.entry && area.entry.panels) || []).filter((panel) => panel.dock === "bottom")
      .map((panel) => panelCard(panel, area, state.dockTimers));
    // the screens this person pinned here stay in every area; each card can be taken out
    docked().forEach((id) => {
      const [areaId, panelId] = id.split("/");
      const owner = areas().find((item) => item.id === areaId);
      const panel = owner && panelsOf(owner).find((item) => item.id === panelId);
      if (!owner || !panel) return;
      const card = panelCard(panel, owner, state.dockTimers);
      card.querySelector("h3").append(el("button", { type: "button", class: "plain undock", text: "Unpin", title: t("Take it out of the bottom panel"), onclick: () => { setDocked(id, false); renderPanes(); } }));
      cards.push(card);
    });
    const body = $("bottom-body");
    $("bottom").classList.toggle("empty", !cards.length);
    $("app").classList.toggle("no-dock", !cards.length); // the bottom panel shows only when something is docked
    if (!cards.length) {
      body.replaceChildren(el("div", { class: "side-note", text: "Nothing is pinned here yet. Open a screen and choose Pin to the bottom panel beside its title (or kdx ui layout set --dock AREA/PANEL)." }));
      return;
    }
    body.replaceChildren(...cards);
  }

  // ---- live panels (refresh_on) -------------------------------------------------------
  // A panel that declares refresh_on = ["queue.", ...] draws again when a bus event whose name
  // starts with one of those prefixes arrives. One stream (/api/v1/ui/events, read with fetch so
  // the header or the cookie authenticates it) serves every such panel; it closes when the last
  // one has left the page.

  const LIVE_RETRY_MS = 3000;
  const LIVE_DEBOUNCE_MS = 250;

  function watchTopics(prefixes, draw, card, area) {
    let timer = 0;
    const fire = () => {
      clearTimeout(timer);
      timer = setTimeout(draw, LIVE_DEBOUNCE_MS);
      if (hasCounts(area)) countsSoon();
    };
    state.live.add({ prefixes, card, fire });
    // the card is put into the page right after this returns: start once it is connected
    setTimeout(streamLive, 0);
  }

  // every event, as it arrives, for as long as node is on the page (the Events panel)
  function watchEvents(node, each, keep) {
    state.live.add({ prefixes: ["*"], card: node, each, keep: Boolean(keep) });
    setTimeout(streamLive, 0);
  }

  function liveEntries() {
    state.live.forEach((entry) => { if (!entry.card.isConnected && !entry.keep) state.live.delete(entry); });
    return state.live;
  }

  function onLiveEvent(event) {
    const name = String((event && event.name) || "");
    liveEntries().forEach((entry) => {
      if (entry.each) entry.each(event);
      else if (entry.prefixes.some((prefix) => prefix === "*" || name.startsWith(prefix))) entry.fire();
    });
  }

  async function readLive(response) {
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let pending = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) return;
      if (!liveEntries().size) { reader.cancel().catch(() => {}); return; }
      pending += decoder.decode(value, { stream: true });
      const frames = pending.split("\n\n");
      pending = frames.pop();
      frames.forEach((frame) => {
        const data = frame.split("\n").filter((line) => line.startsWith("data: ")).map((line) => line.slice(6)).join("\n");
        if (!data) return;
        try { onLiveEvent(JSON.parse(data)); } catch (e) { /* a malformed frame is skipped */ }
      });
    }
  }

  async function openLive() {
    const send = () => fetch("/api/v1/ui/events", { headers: authHeaders(), cache: "no-store" });
    const carried = Boolean(state.token);
    const response = await send();
    // the same rule as call(): a stale kept token must not hide a valid session cookie
    if (response.status !== 401 || !carried || !KdxToken.policy.cookie) return response;
    KdxToken.drop();
    state.token = "";
    return send();
  }

  async function streamLive() {
    if (state.streaming) return;
    state.streaming = true;
    while (liveEntries().size) {
      try {
        const response = await openLive();
        if (response.status === 401 || response.status === 403) break;
        if (response.ok && response.body) await readLive(response);
      } catch (error) { /* the daemon stopped or the network dropped: try again below */ }
      await new Promise((resolve) => setTimeout(resolve, LIVE_RETRY_MS));
    }
    state.streaming = false;
  }

  // ---- panel renderers -----------------------------------------------------------------

  const SLOW_MS = 400;
  const KEEPS_INPUT = new Set(["form", "actions", "settings"]);

  // a redraw makes new controls: the one in the same place takes the focus the old one had
  const CAN_FOCUS = "a[href], button, input, select, textarea, summary, [tabindex]";
  function keepFocus(root, redraw) {
    const held = document.activeElement;
    if (!held || held === root || !root.contains(held)) return redraw();
    const row = held.closest("[data-row-key]");
    const inRow = row && root.contains(row);
    const spots = (scope) => [scope, ...scope.querySelectorAll(CAN_FOCUS)];
    const at = spots(inRow ? row : root).indexOf(held);
    const back = () => {
      if (held.isConnected || (document.activeElement && document.activeElement !== document.body)) return;
      const scope = inRow ? [...root.querySelectorAll("[data-row-key]")].find((item) => item.dataset.rowKey === row.dataset.rowKey) : root;
      const same = held.id && document.getElementById(held.id);
      const next = [same, ...(scope && at >= 0 ? spots(scope).slice(at) : [])].find((node) => node && !node.disabled && node !== root);
      if (next) next.focus({ preventScroll: true });
    };
    const done = redraw();
    back();
    if (done && done.then) done.then(back, back);
    return done;
  }

  // a table drawn again changes its rows only: a form in use, a running job and a result stay
  function tableParts(content) {
    const kept = content.tableParts;
    if (kept && kept.top.parentNode === content) return kept;
    const parts = { top: el("div", { class: "table-top" }), detail: el("div", { class: "detail" }), runs: el("div", { class: "runs" }) };
    content.replaceChildren(parts.top, parts.detail, parts.runs);
    content.tableParts = parts;
    return parts;
  }

  function panelCard(panel, area, timers) {
    const content = el("div", { class: "content" });
    const card = el("section", { class: "card" }, [el("h3", { text: panel.title || panel.id })]);
    if (panel.help && panel.type !== "text") card.append(el("div", { class: "help", plain: panel.help }));
    card.append(content);
    // the same screen from a terminal, when the module says which command it is
    if (panel.terminal) card.append(el("p", { class: "muted terminal-line" }, [el("span", { text: "Same in a terminal:" }), el("code", { plain: panel.terminal })]));
    const slow = setTimeout(() => { if (!content.firstChild) content.append(el("p", { class: "muted", text: "Loading…" })); }, SLOW_MS);
    const draw = async () => {
      if (KEEPS_INPUT.has(panel.type) && content.querySelector("form, .row")) return; // nothing to read again, much to lose
      try { await keepFocus(content, () => fill(content, panel, area)); } catch (error) {
        if (error instanceof AuthError) { showGate(error.message); return; }
        (content.tableParts ? content.tableParts.top : content).replaceChildren(problem(error, draw));
      } finally { clearTimeout(slow); }
    };
    draw();
    if (panel.refresh > 0) timers.push(setInterval(draw, panel.refresh * 1000));
    if ((panel.refresh_on || []).length) watchTopics(panel.refresh_on, draw, card, area);
    return card;
  }

  // what went wrong in words a person can act on, and a button to try again
  function explain(error) {
    if (error instanceof TypeError) return t("The daemon does not answer. Check that it runs (kdx status in a terminal), then try again.");
    return error.message;
  }

  function problem(error, retry) {
    return el("div", { class: "problem", role: "alert" }, [el("p", { class: "error", plain: explain(error) }),
      ...(retry ? [el("button", { type: "button", text: "Try again", onclick: retry })] : [])]);
  }

  async function fill(content, panel, area) {
    switch (panel.type) {
      case "text": content.replaceChildren(el("p", { text: panel.text || "" })); return;
      case "keyvalue": {
        const data = dig(await api(withNode(panel.source)), panel.path) || {};
        content.replaceChildren(pairList(Object.entries(data), null, { area, panel, technical: panel.technical, show: panel.show }));
        return;
      }
      case "log": {
        const data = dig(await api(withNode(panel.source)), panel.path);
        const text = Array.isArray(data) ? data.join("\n") : fmt(data);
        content.replaceChildren(el("pre", { class: "log", text }));
        return;
      }
      case "table": renderTable(content, panel, dig(await api(withNode(panel.source)), panel.path) || [], area); return;
      case "data": renderData(content, dig(await api(withNode(panel.source)), panel.path)); return;
      case "form": renderForm(content, panel, area); return;
      case "actions": renderActions(content, panel); return;
      case "embed": renderEmbed(content, panel); return;
      case "settings": await renderSettings(content, panel, area); return;
      default:
        if (K.renderers && K.renderers[panel.type]) { await K.renderers[panel.type](content, panel, area); return; }
        content.replaceChildren(el("p", { class: "muted", text: tf("Unknown panel type {type}.", { type: panel.type }) }));
    }
  }

  // An embed panel frames a page another module serves from this daemon. The token never goes
  // into the URL: the page asks for it with a message and gets it only if the asker is the very
  // frame this panel created and shares this origin. Embed protocol v1 (kernel/ui_embed.py):
  // an empty token with cookie: true means "the session cookie already authenticates you".
  function renderEmbed(content, panel) {
    // the devices the panel's own module asked for ([ui] permissions); the dot shows their use
    const owner = (state.manifest.modules || []).find((entry) => (entry.panels || []).includes(panel));
    const devices = (owner && owner.permissions) || [];
    const frame = el("iframe", {
      class: "embed", src: panel.src, title: panel.title || panel.id,
      sandbox: "allow-scripts allow-same-origin allow-forms allow-downloads",
      referrerpolicy: "no-referrer", allow: devices.map((name) => `${name} 'self'`).join("; ") || null,
    });
    frame.addEventListener("load", () => { try { window.kdxDevices.watch(frame.contentWindow); } catch (_) { /* not same-origin: nothing to watch */ } });
    frame.style.height = `${Number(panel.height) || 360}px`; // "fill" (.surface.filled) wins over it on its own screen; docked it is 360
    const listen = (event) => {
      if (!frame.isConnected) { window.removeEventListener("message", listen); return; }
      if (event.source !== frame.contentWindow || event.origin !== location.origin) return;
      if (!event.data || event.data.type !== "kdx-embed-ready") return;
      const cookie = !state.token && Boolean(KdxToken.policy.cookie);
      frame.contentWindow.postMessage({ type: "kdx-embed-token", version: 1, token: state.token, cookie }, location.origin);
    };
    window.addEventListener("message", listen);
    content.replaceChildren(frame);
  }

  function fmtBytes(value) {
    let n = Number(value);
    if (!Number.isFinite(n)) return String(value);
    const units = ["B", "KB", "MB", "GB", "TB"];
    let i = 0;
    while (Math.abs(n) >= 1024 && i < units.length - 1) { n /= 1024; i += 1; }
    return `${i ? n.toFixed(n < 10 ? 1 : 0) : n} ${units[i]}`;
  }

  function fmtDuration(value) {
    const total = Math.floor(Number(value));
    if (!Number.isFinite(total)) return String(value);
    const d = Math.floor(total / 86400), h = Math.floor((total % 86400) / 3600), m = Math.floor((total % 3600) / 60), s = total % 60;
    return d ? `${d}d ${h}h` : h ? `${h}h ${m}m` : m ? `${m}m ${s}s` : `${s}s`;
  }

  const fmtTime = (value) => K.rows.timeText(value, i18n.locale); // the person's language, in every place a time is drawn

  // A path of this host: a browser reads "/\host" and "/<tab>/host" as another host too.
  const ownPath = (text) => /^\/(?![/\\])/.test(text) && !/[\\\u0000-\u001f]/.test(text);

  // a link is followed only when it is a web address or a path of this host
  function safeHref(value) {
    const text = String(value).trim();
    return /^https?:\/\//i.test(text) || ownPath(text) ? text : "";
  }

  // a prose cell: paragraphs on blank lines, clipped at six lines (CSS) with a "more"/"less" button that
  // shows only while the text really is longer than that; a native button, so the keyboard reaches it
  function proseNode(text) { return el("td", { class: "cell-prose" }, [K.proseBox(text)]); }

  // an open cell is a button that jumps to a panel: "panel" of this table's area, or "module:panel";
  // a target the shell does not know leaves plain text
  function openNode(column, text, area) {
    const [owner, name] = String(column.opens || "").includes(":") ? column.opens.split(":") : [area && area.id, column.opens];
    const target = areas().find((item) => item.id === owner);
    if (!target || !panelsOf(target).some((panel) => panel.id === name)) return el("td", { plain: text });
    const button = el("button", { type: "button", class: "plain open-link", plain: text,
      onclick: (event) => { event.stopPropagation(); go(owner, name); } });
    return el("td", { class: "cell-open" }, [button]);
  }

  function cellNode(column, value, area) {
    if (value === null || value === undefined) return el("td", { plain: "-" });
    const text = fmt(value);
    switch (column.kind) {
      case "prose": return proseNode(text);
      case "open": return openNode(column, text, area);
      case "chip": { // a state word: translated when known; a value no state names stays uncoloured
        const state = K.rows.stateOf(value, column.states, column.ranges);
        return el("td", {}, [el("span", { class: `chip${state ? ` state-${state}` : ""}`, plain: tm(area && area.entry, text) })]);
      }
      case "bytes": return el("td", { class: "cell-fit", plain: fmtBytes(value) });
      case "duration": return el("td", { class: "cell-fit", plain: fmtDuration(value) });
      case "time": return el("td", { class: "cell-fit", plain: fmtTime(value) });
      // several lines (a config to paste) keep their lines in a block; one line stays inline
      case "code": return el("td", {}, [text.includes("\n") ? el("pre", { class: "block", plain: text }) : el("code", { plain: text })]);
      case "media": return el("td", {}, [mediaNode(value)]);
      case "link": {
        const href = safeHref(text);
        return el("td", {}, [href ? el("a", { href, target: "_blank", rel: "noopener noreferrer", plain: text }) : document.createTextNode(text)]);
      }
      default: return el("td", { plain: text });
    }
  }

  // A media cell holds a path of a static mount on this daemon. With the session cookie (or an
  // open mount) the element loads the path itself, with Range requests; with a header token the
  // file is fetched once and played from a blob, because <audio src> cannot send a header.
  const MEDIA_KINDS = {
    audio: /\.(mp3|wav|ogg|oga|flac|m4a|aac|opus)$/i,
    video: /\.(mp4|webm|ogv|mov)$/i,
    image: /\.(png|jpe?g|gif|webp|avif|svg)$/i,
  };
  const MEDIA_CACHE = 16; // blobs of whole files: keep few, a revisit fetches again

  function mediaPath(value) {
    const text = typeof value === "string" ? value.trim() : "";
    const ok = ownPath(text) && !text.includes("..") && !text.startsWith("/api/");
    return ok ? text : "";
  }

  function mediaUrl(path) {
    if (!state.token) return Promise.resolve(path);
    if (state.media.has(path)) return state.media.get(path);
    const loading = fetch(path, { headers: authHeaders(), cache: "no-store" })
      .then((response) => (response.ok ? response.blob() : Promise.reject(new Error(`HTTP ${response.status}`))))
      .then((blob) => URL.createObjectURL(blob));
    loading.catch(() => state.media.delete(path));
    state.media.set(path, loading);
    if (state.media.size > MEDIA_CACHE) {
      const [oldest, url] = state.media.entries().next().value;
      state.media.delete(oldest);
      url.then((href) => URL.revokeObjectURL(href)).catch(() => {});
    }
    return loading;
  }

  // signing out drops every fetched file: a blob holds the bytes the old session could read
  function forgetMedia() {
    state.media.forEach((url) => url.then((href) => URL.revokeObjectURL(href)).catch(() => {}));
    state.media.clear();
  }

  function mediaNode(value) {
    const path = mediaPath(value);
    if (!path) return document.createTextNode(fmt(value));
    const clean = path.split(/[?#]/)[0];
    const kind = Object.keys(MEDIA_KINDS).find((name) => MEDIA_KINDS[name].test(clean)) || "file";
    const node = kind === "audio" ? el("audio", { controls: true, preload: "none" })
      : kind === "video" ? el("video", { class: "media", controls: true, preload: "none" })
        : kind === "image" ? el("img", { class: "media", alt: clean })
          : el("a", { target: "_blank", rel: "noopener noreferrer", plain: clean.split("/").pop() });
    mediaUrl(path)
      .then((url) => node.setAttribute(kind === "file" ? "href" : "src", url))
      .catch((error) => node.replaceWith(el("span", { class: "error", plain: error.message })));
    return node;
  }

  // {column} placeholders in a row action's args or a detail route are filled from the row
  function fillRow(template, row, urlSafe) {
    return String(template).replace(/\{([^{}]+)\}/g, (match, name) => {
      let value = dig(row, name);
      if ((value === null || value === undefined) && name === "node") value = nodeId();
      const text = value === null || value === undefined ? "" : String(value);
      return urlSafe ? encodeURIComponent(text) : text;
    });
  }

  function rowArgs(args, row) {
    const out = {};
    Object.entries(args || {}).forEach(([name, value]) => { out[name] = typeof value === "string" ? fillRow(value, row, false) : value; });
    return out;
  }

  function renderTable(content, panel, rows, area) {
    const list = Array.isArray(rows) ? rows : Object.entries(rows).map(([name, value]) => ({ name, value }));
    const declared = (panel.columns && panel.columns.length) ? panel.columns : Object.keys(list[0] || {}).map((key) => ({ key, label: key }));
    const columns = K.rows.withStatus(declared, panel.status); // chip and row read one state (shell-rows.js)
    const inspect = (row) => ({ area, panel, technical: panel.technical, show: panel.show, key: K.rows.rowKey(columns, row), labels: K.labelsOf(columns), kinds: K.rows.kindsOf(columns) });
    // this panel's row is in the inspector: show the row with the same key as it is now, or clear it
    const followInspector = () => {
      if (!K.rows.sameTable(state.inspected, area, panel)) return; // another panel's (or area's) row stays
      const row = list.find((item) => K.rows.rowKey(columns, item) === state.inspected.key);
      if (row) renderInspector(Object.entries(row), inspect(row)); else renderInspector([]);
    };
    const { top, detail, runs } = tableParts(content);
    if (!list.length) { top.replaceChildren(el("p", { class: "muted", text: "Nothing to show." })); followInspector(); return; }
    const actions = panel.actions || [];
    const extra = actions.length || panel.detail ? 1 : 0;
    const reload = () => fill(content, panel, area).catch(() => {});
    // a form opened from a row: what the row knows is filled in and folded away, the rest is asked
    const openRowForm = (action, row) => {
      const command = commandEntry(action.command);
      const secret = (dest) => Boolean(command && command.args.some((arg) => arg.dest === dest && arg.secret === true));
      const shape = K.rowForm.plan(action, row, columns, secret);
      renderForm(detail, { id: `${panel.id || "table"}-${action.id}`, command: action.command, args: {}, fields: action.fields || {} }, area, { plan: shape, after: reload, close: () => detail.replaceChildren(), confirm: Boolean(action.confirm || action.danger) });
    };
    const actionCell = (row) => {
      const cell = el("td", { class: "row-actions" });
      if (panel.detail) {
        cell.append(el("button", { type: "button", class: "plain", text: "Details", onclick: async (event) => {
          event.stopPropagation(); // a row button is not picking the row
          try {
            const value = dig(await api(fillRow(panel.detail.source, row, true)), panel.detail.path);
            const pairs = value && typeof value === "object" ? Object.entries(value) : [["value", value]];
            detail.replaceChildren(pairList(pairs, Object.assign({}, K.rows.kindsOf(columns), panel.detail.kinds), { area, panel, technical: panel.detail.technical, show: panel.detail.show }), el("button", { type: "button", class: "plain", text: "Close", onclick: () => detail.replaceChildren() }));
          } catch (error) { toast(error.message, true); }
        } }));
      }
      actions.filter((action) => K.rows.applies(action, row)).forEach((action) => {
        const command = commandEntry(action.command);
        const button = el("button", { type: "button", class: action.danger ? "plain danger" : "plain", text: action.label });
        if (!command || !command.remote || !can(command.role)) button.disabled = true;
        button.addEventListener("click", (event) => {
          event.stopPropagation(); // the button works on its row; it does not change the row in the inspector
          if (action.form) { openRowForm(action, row); return; }
          if ((action.confirm || action.danger) && !armed(button, "Click again to run")) return;
          if (action.secret) { askSecret(runs, action, row, reload); return; }
          runCommand(runs, action.command, rowArgs(action.args, row)).then(reload);
        });
        cell.append(button);
      });
      return cell;
    };
    const head = el("tr", {}, [...columns.map((c) => el("th", { text: c.label || c.key })), ...(extra ? [el("th")] : [])]);
    // a table that declares `status` gets a View menu; what it does is the person's choice (shell-rows.js)
    const view = panel.status && area ? K.rows.viewOf(area, panel) : null;
    const shown = view ? K.rows.sortRows(list, panel.status, view.sort) : list;
    const body = shown.map((row) => {
      // below 900 px the CSS makes this row a card: the same DOM, the column label in data-label, focusable
      const open = () => renderInspector(Object.entries(row), inspect(row));
      const tr = el("tr", { "data-row-key": K.rows.rowKey(columns, row), tabindex: "0", onclick: open,
        onkeydown: (event) => { if (event.key === "Enter" && event.target === tr) open(); } },
      [...columns.map((c) => { const cell = cellNode(c, c.key ? dig(row, c.key) : row, area); cell.setAttribute("data-label", t(c.label || c.key || "")); return cell; }),
        ...(extra ? [actionCell(row)] : [])]);
      tr.setAttribute("aria-label", K.rows.cardTitle(columns, row)); // the row's own text, never translated
      if (view && view.highlight) K.rows.markRow(tr, panel.status, row);
      return tr;
    });
    const tools = view ? [el("div", { class: "table-tools" }, [K.rows.viewMenu(area, panel, view, () => renderTable(content, panel, rows, area))])] : [];
    keepFocus(top, () => top.replaceChildren(...tools, el("div", { class: "scroll-x" }, [el("table", { class: "rows" }, [el("thead", {}, [head]), el("tbody", { class: view && view.highlight ? "tinted" : "" }, body)])])));
    followInspector();
  }

  // ---- running commands: forms, buttons, output ------------------------------------------

  const ROLE_RANK = { viewer: 0, operator: 1, admin: 2 };
  const JOB_POLL_MS = 500;
  const JOB_RETRY_MS = 2000; // the job runs on while the daemon does not answer
  const JOB_LOST_MS = 30000;
  const CONFIRM_MS = 5000;

  function can(role) {
    const mine = state.me && state.me.role;
    if (!mine) return true; // anonymous with auth off; the daemon still decides
    return (ROLE_RANK[mine] ?? -1) >= (ROLE_RANK[role] ?? 99);
  }

  const commandEntry = (path) => state.catalog.find((command) => command.path === path);
  const shellQuote = (token) => (/^[\w./:=@,+-]+$/.test(token) ? token : `'${token.replace(/'/g, "'\\''")}'`);

  // a risky button asks twice: the first click arms it for a few seconds, the second acts
  function armed(button, label) {
    if (button.dataset.armed === "1") { button.dataset.armed = ""; button.textContent = button.dataset.label; return true; }
    button.dataset.label = button.dataset.label || button.textContent;
    button.dataset.armed = "1";
    button.textContent = t(label);
    clearTimeout(button.armTimer);
    button.armTimer = setTimeout(() => { button.dataset.armed = ""; button.textContent = button.dataset.label; }, CONFIRM_MS);
    return false;
  }

  // the argv a terminal user would type; the daemon parses it with the command's own declaration
  function argvFrom(command, values) {
    const argv = [];
    command.args.forEach((arg) => {
      const value = values[arg.dest];
      if (arg.secret || value === undefined || value === null || value === "") return; // a secret goes in the body, never in argv
      const flag = arg.flags[arg.flags.length - 1];
      if (arg.kind === "flag") {
        const on = value === true || value === "true";
        if (on !== (arg.default === true)) argv.push(flag);
        return;
      }
      const many = Array.isArray(value) ? value.map(String)
        : (arg.nargs === "*" || arg.nargs === "+") ? String(value).split(/\s+/) : [String(value)];
      if (arg.positional) { argv.push(...many); return; }
      if (arg.action === "append") { many.forEach((part) => argv.push(flag, part)); return; }
      argv.push(flag, ...many);
    });
    return argv;
  }

  function runCard(line, host) {
    const output = el("pre", { class: "log", text: "starting…" });
    const meta = el("div", { class: "muted", role: "status", "aria-busy": "true", text: "running" }); // read out once it is over
    const cancel = el("button", { type: "button", class: "plain", hidden: true, text: "Cancel" });
    const card = el("div", { class: "run" }, [el("div", { class: "row" }, [el("code", { text: `$ ${line}` }), cancel]), output, meta]);
    card.output = output; card.meta = meta; card.cancel = cancel;
    host.prepend(card);
    while (host.children.length > 10) host.lastChild.remove();
    return card;
  }

  function finishCard(card, text, meta, failed) {
    card.cancel.hidden = true;
    card.output.textContent = text;
    card.meta.textContent = meta;
    card.meta.removeAttribute("aria-busy");
    card.classList.toggle("failed", Boolean(failed));
  }

  async function followJob(id, card) {
    for (let lost = 0; ;) {
      let job;
      try { job = await api(`/api/v1/jobs?id=${encodeURIComponent(id)}`); lost = 0; }
      catch (error) {
        lost = lost || Date.now();
        // a daemon that answers and does not know the job, or the person, will not know them later
        const final = error instanceof AuthError || (error.status >= 400 && error.status < 500 && error.status !== 429);
        if (final || Date.now() - lost > JOB_LOST_MS) { finishCard(card, card.output.textContent, `lost track of ${id}: ${error.message}`, true); return; }
        card.meta.textContent = `${id} · ${t("no answer, trying again")}`;
        await new Promise((resolve) => setTimeout(resolve, JOB_RETRY_MS));
        continue;
      }
      if (job.state === "running" || job.state === "cancelling") {
        card.output.textContent = job.output || "running…";
        card.meta.textContent = `${id} · ${t(job.state)} ${job.seconds}s${job.user ? ` · by ${job.user}` : ""}`;
        const mine = !state.me || state.me.role === "admin" || state.me.name === job.user;
        card.cancel.hidden = !mine || job.state === "cancelling";
        if (!card.cancel.onclick) {
          card.cancel.onclick = () => {
            if (!armed(card.cancel, "Click again to cancel")) return;
            api("/api/v1/jobs", { method: "POST", body: { cancel: id } }).then(() => { card.cancel.hidden = true; }).catch((e) => toast(e.message, true));
          };
        }
        await new Promise((resolve) => setTimeout(resolve, JOB_POLL_MS));
        continue;
      }
      const text = job.error ? `${job.output || ""}${job.error}` : (job.output || "(no output)");
      finishCard(card, text, `${id} · ${t(job.state)} · exit ${job.exit_code ?? "-"} · ${job.seconds}s`, job.state !== "done");
      return;
    }
  }

  // An action that needs a secret asks for it here: masked, sent in the request body under the
  // argument's name, never in the argument list, the run card, the preferences or the address.
  function askSecret(host, action, row, then) {
    host.querySelectorAll(".ask-secret").forEach((old) => old.remove());
    const id = `secret-${action.id}`;
    const input = el("input", { id, type: "password", autocomplete: "new-password", maxlength: String(K.PASSWORD_MAX), "aria-label": action.label });
    const cancel = el("button", { type: "button", class: "plain", text: "Cancel" });
    const box = el("form", { class: "row ask-secret" }, [el("label", { for: id, plain: `${action.label}: ${dig(row, "name") ?? ""}` }), input, el("button", { type: "submit", text: "Save" }), cancel]);
    cancel.addEventListener("click", () => box.remove());
    box.addEventListener("submit", (event) => {
      event.preventDefault();
      if (!input.value) return;
      const secret = { [action.secret]: input.value };
      input.value = "";
      box.remove();
      runCommand(host, action.command, rowArgs(action.args, row), secret).then(then);
    });
    host.prepend(box);
    input.focus();
  }

  // the second click of a double click is not a second order
  const TWICE_MS = 700;
  function twice(host, what) {
    const last = host.lastOrder || {};
    if (last.what === what && Date.now() - last.at < TWICE_MS) return true;
    host.lastOrder = { what, at: Date.now() };
    return false;
  }

  async function runCommand(host, path, values, secrets) {
    const command = commandEntry(path);
    if (!command || !command.remote || !can(command.role)) {
      toast(command ? "this command is not available to you here" : "unknown command", true);
      return;
    }
    const argv = argvFrom(command, values || {});
    if (twice(host, JSON.stringify([path, argv]))) return;
    const card = runCard(["kdx", ...path.split(" "), ...argv].map(shellQuote).join(" "), host);
    try {
      const { status, payload } = await call("/api/v1/rpc", { method: "POST", body: { command: path, args: Object.assign({ argv }, secrets || {}), background: true } });
      if (!payload.ok) { finishCard(card, payload.error || `HTTP ${status}`, `refused · HTTP ${status}`, true); return; }
      await followJob(payload.job.id, card);
    } catch (error) {
      if (error instanceof AuthError) showGate(error.message); else finishCard(card, error.message, "failed", true);
    } finally {
      refreshCounts().catch(() => {}); // the bubbles follow a command at once, success or failure
    }
  }

  // *changes* that depend on a whole list or map are a function of what is stored now: another window
  // may have changed it since this one loaded
  async function savePrefs(changes) {
    const layoutKept = state.prefs.layout;
    saved("saving");
    try {
      if (typeof changes === "function") changes = changes(await api("/api/v1/ui/prefs"));
      state.prefs = await api("/api/v1/ui/prefs", { method: "PATCH", body: changes });
    } catch (error) { saved("failed"); throw error; }
    saved("saved");
    state.prefs.layout = Object.assign({}, layoutKept, changes.layout || {});
  }

  function renderActions(content, panel) {
    const runs = el("div", { class: "runs" });
    const row = el("div", { class: "row" }, panel.buttons.map((button) => {
      const command = commandEntry(button.command);
      const node = el("button", { type: "button", class: button.danger ? "plain danger" : "plain", text: button.label });
      if (!command || !command.remote || !can(command.role)) node.disabled = true;
      node.addEventListener("click", () => {
        if ((button.confirm || button.danger) && !armed(node, "Click again to run")) return;
        runCommand(runs, button.command, nodeArgs(button.args));
      });
      return node;
    }));
    content.replaceChildren(row, runs);
  }

  function renderForm(content, panel, area, options) {
    const command = commandEntry(panel.command);
    if (!command) { content.replaceChildren(el("p", { class: "error", text: tf("unknown command: {command}", { command: panel.command }) })); return; }
    const rowPlan = options && options.plan; // opened from a table row: its values lead, nothing of it is remembered
    const formKey = `${area ? area.id : "row"}.${panel.id}`;
    const prefs = () => state.prefs;
    const fresh = () => Object.assign({}, nodeArgs(panel.args), rowPlan ? rowPlan.values : ((prefs().defaults || {})[formKey] || {}));
    const remembered = () => (rowPlan ? fresh() : Object.assign(fresh(), (prefs().values || {})[formKey] || {}));
    const inputs = new Map();
    const later = [];
    const numeric = (arg) => arg.kind === "int" || arg.kind === "float";
    const fields = command.args.map((arg) => {
      const spec = (panel.fields || {})[arg.dest] || {};
      const secret = spec.kind === "password" || arg.secret === true; // masked, never remembered, sent in the body only
      const label = spec.label || K.rowForm.fieldWords(area && area.entry, arg.dest); // a declared label is already in the person's language
      let input;
      let extra = null;
      const id = `f-${panel.id}-${arg.dest}`;
      if (secret) input = el("input", { id, type: "password", autocomplete: "new-password", maxlength: String(K.PASSWORD_MAX) });
      else if (arg.kind === "flag") input = el("input", { type: "checkbox", id });
      else if (spec.choices_from) { input = el("select", { id }, [el("option", { value: "", text: "(default)" })]); later.push({ input, arg, spec }); }
      else if (arg.choices && arg.choices.length) input = el("select", { id }, [el("option", { value: "", text: "(default)" }), ...arg.choices.map((c) => el("option", { value: c, plain: c }))]);
      else if (spec.kind === "textarea") input = el("textarea", { id, rows: String(spec.rows || 4), placeholder: arg.metavar || "" });
      else if (numeric(arg) && (spec.kind === "slider" || spec.kind === "number" || arg.minimum != null || arg.maximum != null)) {
        const slide = spec.kind === "slider" && arg.minimum != null && arg.maximum != null;
        input = el("input", { id, type: slide ? "range" : "number", min: arg.minimum != null ? String(arg.minimum) : null, max: arg.maximum != null ? String(arg.maximum) : null,
          step: arg.step != null ? String(arg.step) : (arg.kind === "float" ? "any" : "1"), placeholder: arg.default != null ? tf("default: {value}", { value: arg.default }) : "" });
        if (slide) { const shown = el("output", { class: "muted", text: input.value }); input.addEventListener("input", () => { shown.textContent = input.value; }); extra = shown; }
      } else input = el("input", { id, type: numeric(arg) ? "number" : "text", step: arg.kind === "float" ? "any" : null, placeholder: arg.default != null ? tf("default: {value}", { value: arg.default }) : (arg.metavar || "") });
      inputs.set(arg.dest, { input, arg, spec, secret });
      const hint = el("small", { class: "muted", text: spec.kind === "password" ? "At least 8 characters. The console does not remember it." : (arg.help ? tm(area && area.entry, arg.help) : "") });
      const field = arg.kind === "flag"
        ? el("div", { class: "field check" }, [input, el("label", { for: id, plain: label }), hint])
        : el("div", { class: "field" }, [el("label", { for: id, plain: label }), input, ...(extra ? [extra] : []), hint]);
      field.dataset.dest = arg.dest;
      inputs.get(arg.dest).label = label;
      return field;
    });
    const isFolded = (node) => K.rowForm.folded(node.dataset.dest, (panel.fields || {})[node.dataset.dest], rowPlan && rowPlan.hidden.has(node.dataset.dest));
    const folded = fields.filter(isFolded);
    const visible = fields.filter((node) => !isFolded(node));
    const fold = K.rowForm.formFold(folded, rowPlan ? folded.filter((node) => rowPlan.hidden.has(node.dataset.dest)).length : 0);
    later.forEach(({ input, arg, spec }) => api(spec.choices_from).then((payload) => {
      const wanted = remembered()[arg.dest];
      const items = dig(payload, spec.path);
      (Array.isArray(items) ? items : []).forEach((item) => {
        const value = spec.value ? dig(item, spec.value) : item;
        const text = spec.text ? dig(item, spec.text) : value;
        if (value === null || value === undefined || typeof value === "object") return;
        input.append(el("option", { value: String(value), plain: text === null || text === undefined ? String(value) : String(text) }));
      });
      if (wanted !== undefined && wanted !== null) input.value = String(wanted);
    }).catch((error) => toast(error.message, true)));
    const apply = (values) => inputs.forEach(({ input, arg }, dest) => {
      const value = values[dest];
      if (arg.kind === "flag") input.checked = value === true || value === "true" || (value === undefined && arg.default === true);
      else input.value = value === undefined || value === null ? "" : String(value);
    });
    const collect = () => {
      const out = {};
      inputs.forEach(({ input, arg, spec, secret }, dest) => {
        if (secret) return; // a secret is never part of the remembered values, the preview or argv
        if (arg.kind === "flag") out[dest] = input.checked;
        else if (input.value.trim() !== "") out[dest] = numeric(arg) ? Number(input.value) : (spec.kind === "textarea" ? input.value : input.value.trim());
      });
      return out;
    };
    const secrets = () => {
      const out = {};
      inputs.forEach(({ input, secret }, dest) => { if (secret && input.value) { out[dest] = input.value; input.value = ""; } });
      return out;
    };
    const forget = (stored, current) => { const wipe = {}; Object.keys(stored || {}).forEach((name) => { if (!(name in current)) wipe[name] = null; }); return Object.assign(wipe, current); };
    apply(remembered());
    const runs = el("div", { class: "runs" });
    const allowed = command.remote && can(command.role);
    const notice = !command.remote ? t("This command runs only in a terminal on the daemon's machine. Copy the line below into a terminal there.")
      : !can(command.role) ? tf("This command needs the {role} role; you are {mine}. An admin can change that: kdx users role NAME {role}", { role: command.role, mine: (state.me && state.me.role) || "-" })
        : command.danger ? t("This command changes files or state, so Run asks for a second click.") : "";
    const preview = el("code", { class: "preview" });
    const problem = el("p", { class: "error", role: "alert" });
    // a required argument left empty is named, and its fold is opened so it can be reached
    const firstMissing = () => {
      for (const entry of inputs.values()) {
        if (entry.arg.required && entry.arg.kind !== "flag" && entry.input.value.trim() === "") return { entry };
      }
      return null;
    };
    const showPreview = () => { preview.textContent = ["kdx", ...command.path.split(" "), ...argvFrom(command, collect())].map(shellQuote).join(" "); };
    const run = el("button", { type: "submit", text: "Run", disabled: !allowed });
    const personal = [
      el("button", { type: "button", class: "plain", text: "Save as default", onclick: () => savePrefs({ defaults: { [formKey]: forget((prefs().defaults || {})[formKey], collect()) } }).then(() => toast("Default saved")).catch((e) => toast(e.message, true)) }),
      el("button", { type: "button", class: "plain", text: "Restore defaults", onclick: () => apply(fresh()) }),
      el("button", { type: "button", class: "plain", text: "Add to Home as a button", disabled: !allowed, onclick: () => askButton(form, command, collect()) }),
    ];
    const close = rowPlan ? [el("button", { type: "button", class: "plain", text: "Close", onclick: options.close })] : [];
    const form = el("form", rowPlan ? { class: "row-form" } : {}, [...(rowPlan ? [el("h3", { class: "form-title", plain: rowPlan.title })] : []),
      ...(notice ? [el("p", { class: `notice${allowed ? " warning" : ""}`, plain: notice })] : []), ...visible, ...(fold ? [fold] : []),
      problem, el("div", { class: "preview-row" }, [el("span", { class: "muted", text: "Same in a terminal:" }), preview]),
      el("div", { class: "row" }, [run, ...(rowPlan ? close : personal)])]);
    form.addEventListener("input", () => { problem.textContent = ""; showPreview(); });
    form.addEventListener("change", showPreview);
    showPreview();
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      if (!allowed || Date.now() - (form.sentAt || 0) < TWICE_MS) return; // a double click
      const missing = firstMissing();
      if (missing) {
        if (fold && fold.contains(missing.entry.input)) fold.open = true;
        problem.textContent = tf("{field} is required.", { field: missing.entry.label });
        missing.entry.input.focus();
        return;
      }
      if ((command.danger || (rowPlan && options.confirm)) && !armed(run, t("Click again to run"))) return; // a row action's confirm/danger survives the form
      form.sentAt = Date.now();
      const values = collect();
      if (!rowPlan) savePrefs({ values: { [formKey]: forget((prefs().values || {})[formKey], values) } }).catch(() => {});
      runCommand(runs, panel.command, values, secrets()).then(() => { if (rowPlan && options.after) options.after(); });
    });
    content.replaceChildren(form, runs);
    if (rowPlan) {
      const first = visible.map((node) => node.querySelector("input, select, textarea")).find(Boolean);
      if (first) first.focus();
      form.scrollIntoView({ block: "nearest" });
    }
  }

  // a person's own button: this command with these values, one click away on Home (prefs.buttons)
  function askButton(form, command, values) {
    const old = form.querySelector(".ask-button");
    if (old) old.remove();
    const label = el("input", { type: "text", "aria-label": "Button label", maxlength: "60" });
    label.value = command.path;
    const save = async () => {
      const entry = { id: `b-${Date.now().toString(36)}`, label: label.value.trim() || command.path, command: command.path, args: values, danger: Boolean(command.danger) };
      try { await savePrefs((stored) => ({ buttons: [...(stored.buttons || []), entry] })); toast(t("The button is on Home")); box.remove(); } catch (error) { toast(error.message, true); }
    };
    const box = el("div", { class: "row ask-button" }, [el("span", { text: "Label:" }), label,
      el("button", { type: "button", text: "Save", onclick: save }), el("button", { type: "button", class: "plain", text: "Cancel", onclick: () => box.remove() })]);
    form.append(box);
    label.focus();
    label.select();
  }

  // typed form of the declared config keys; one admin-only POST saves them to the local layer
  async function renderSettings(content, panel, area) {
    const query = new URLSearchParams();
    if (panel.module) query.set("module", panel.module);
    if (panel.group) query.set("group", panel.group);
    const payload = await api(`${panel.source}?${query}`);
    const mayEdit = can("admin");
    const prefix = panel.module ? `modules.${panel.module}.` : "";
    const inputs = new Map();
    const result = el("div", { class: "settings-result" });
    const rows = (payload.keys || []).map((item) => {
      const name = prefix && item.key.startsWith(prefix) ? item.key.slice(prefix.length) : item.key;
      const id = `s-${item.key}`;
      let input;
      if (item.type === "bool") { input = el("input", { id, type: "checkbox" }); input.checked = item.value === true; }
      else if (item.choices && item.choices.length) { input = el("select", { id }, item.choices.map((c) => el("option", { value: c, plain: c }))); input.value = item.value == null ? "" : String(item.value); }
      else if (item.type === "int" || item.type === "float") { input = el("input", { id, type: "number", step: item.type === "float" ? "any" : "1", min: item.minimum != null ? String(item.minimum) : null, max: item.maximum != null ? String(item.maximum) : null }); input.value = item.value == null ? "" : String(item.value); }
      else if (item.sealed) { input = el("input", { id, type: "password", autocomplete: "new-password", placeholder: t("sealed: type a new value to replace it") }); }
      else { input = el("input", { id, type: "text" }); input.value = Array.isArray(item.value) ? item.value.join(", ") : (item.value == null ? "" : typeof item.value === "object" ? JSON.stringify(item.value) : String(item.value)); }
      input.disabled = !mayEdit || !item.editable;
      inputs.set(item.key, { input, item });
      const badges = el("span", { class: "row" }, [
        el("span", { class: "chip", plain: item.layer }),
        el("span", { class: `chip state-${item.live ? "ok" : "warning"}`, text: item.live ? "applies live" : "needs restart" }),
        ...(item.overridden ? [el("span", { class: "chip state-error", text: "overridden by environment or CLI" })] : []),
        ...(item.secret ? [el("span", { class: `chip state-${item.sealed ? "ok" : "error"}`, text: item.sealed ? "secret: kept encrypted" : "secret: set it in .env" })] : []),
      ]);
      const unset = el("button", { type: "button", class: "plain", text: "Reset", hidden: !String(item.layer).startsWith("local") || !mayEdit, onclick: () => submit({}, [item.key]) });
      return el("div", { class: "field" }, [el("label", { for: id, text: name }), input, el("small", { class: "muted", text: item.description || "" }), badges, unset]);
    });
    const changes = () => {
      const set = {};
      inputs.forEach(({ input, item }, key) => {
        if (input.disabled) return;
        let value;
        if (item.type === "bool") value = input.checked;
        else if (input.value.trim() === "") return;
        else if (item.type === "int" || item.type === "float") value = Number(input.value);
        else if (item.type === "list") value = input.value.split(",").map((part) => part.trim()).filter(Boolean);
        else value = input.value;
        if (JSON.stringify(value) !== JSON.stringify(item.value)) set[key] = value;
      });
      return set;
    };
    async function submit(set, unset) {
      const { ok, payload: answer } = await call("/api/v1/ui/config/edit", { method: "POST", body: { set, unset } });
      if (!ok) { result.replaceChildren(el("p", { class: "error", text: [answer.error, answer.hint].filter(Boolean).join(" - ") })); return; }
      const words = { live: "applied now", restart: "saved; needs a restart", shadowed: "saved, but a higher layer still wins", saved: "saved" };
      const lines = answer.keys.map((row) => el("p", { class: row.applied === "shadowed" ? "error" : "muted", plain: `${row.key}: ${t(words[row.applied] || row.applied)}` }));
      toast("Settings saved");
      await renderSettings(content, panel, area);
      content.append(...lines);
    }
    const save = el("button", { type: "button", text: "Save changes", disabled: !mayEdit, onclick: async () => {
      const set = changes();
      if (!Object.keys(set).length) { toast("Nothing changed"); return; }
      try { await submit(set, []); } catch (error) { toast(error.message, true); }
    } });
    content.replaceChildren(...(rows.length ? rows : [el("p", { class: "muted", text: "No declared settings." })]),
      el("div", { class: "row" }, [save, ...(mayEdit ? [] : [el("span", { class: "muted", text: "Saving needs the admin role." })])]), result);
  }

  // a generic view for System: scalars as key/value, arrays of objects as tables
  function renderData(content, data) {
    if (Array.isArray(data)) { renderTable(content, { columns: null }, data); return; }
    if (!data || typeof data !== "object") { content.replaceChildren(el("pre", { class: "log", text: fmt(data) })); return; }
    const parts = [];
    const scalars = Object.entries(data).filter(([, value]) => typeof value !== "object" || value === null);
    if (scalars.length) {
      const list = el("dl", { class: "kv" });
      scalars.forEach(([key, value]) => list.append(el("dt", { plain: key }), el("dd", { plain: fmt(value) })));
      parts.push(list);
    }
    Object.entries(data).forEach(([key, value]) => {
      if (Array.isArray(value) && value.length && typeof value[0] === "object") {
        const holder = el("div", {});
        renderTable(holder, { columns: null }, value);
        parts.push(el("h2", { text: key }), holder);
      } else if (value && typeof value === "object" && !Array.isArray(value)) {
        const list = el("dl", { class: "kv" });
        Object.entries(value).forEach(([k, v]) => list.append(el("dt", { plain: k }), el("dd", { plain: fmt(v) })));
        parts.push(el("h2", { text: key }), list);
      }
    });
    content.replaceChildren(...parts);
  }

  // ---- parts: the built-in areas live in their own file and get these helpers ---------------

  function go(areaId, panelId) {
    const area = areas().find((item) => item.id === areaId);
    if (!area) return;
    if (state.area !== area.id) selectArea(area.id);
    const panel = panelsOf(area).find((item) => item.id === panelId);
    if (panel) openPanel(area, panel);
  }

  Object.assign(K, {
    state, el, t, tf, tm, api, call, toast, keepFocus, fmt, icon, ICONS, can, armed, go, pairList, valueNode, dig, fillRow, nodeId, cellNode, renderTable, renderInspector,
    renderForm, runCommand, runCard, followJob, commandEntry, watchEvents, fmtDuration, fmtBytes, fmtTime, AuthError,
    areas, currentArea, openPanel, openPalette, screenButtons, panelsOf, savePrefs, problem, narrow, openShortcuts, shortcuts: () => SHORTCUTS, afterBoot: [],
    declaredAreas, declaredPanels, layout, saveLayout, changeList, applyLayout, setSize, sizeOf, LIMITS, loadTheme, chooseTheme,
    applyLook, contrast, renderRibbon, renderSide, $, togglePane, paneVisible, setSplit, setHidden, hidden, splitMode, PANES, languages,
    setLocale, showGate, refreshStatus, saved, selectArea, tabsOn, setTabs, closeGroup, shownTabs, onLayout: [], onStatus: [],
  });
  (window.kdxShellParts || []).forEach((part) => part(K));

  // ---- boot --------------------------------------------------------------------------

  // while the sign-in page shows, everything behind it is asleep: no focus, no clicks
  function behindGate(asleep) {
    [...document.body.children].forEach((node) => { if (node.id !== "token-gate" && node.id !== "toast") node.inert = asleep; });
    if (asleep) { $("palette").hidden = true; $("shortcuts").hidden = true; }
  }

  // Another person may sign in here next, so nothing of this session stays in the page: it loads
  // anew and then gives the reason. Signing out always does; an ended session only when the page
  // is not just loaded, because a route that refuses for a reason of its own must not loop.
  const RELOAD_PAUSE_MS = 10000;
  function startOver(message, chosen) {
    if (!chosen && Date.now() - KdxToken.note().at < RELOAD_PAUSE_MS) return false;
    if (!KdxToken.note({ at: Date.now(), message })) return false;
    location.reload();
    return true;
  }

  function showGate(message, chosen) {
    if (state.manifest && startOver(message || "", chosen)) return;
    ["surface", "surface-b", "bottom-body", "inspector-body"].forEach((id) => $(id).replaceChildren());
    forgetMedia();
    $("token-gate").hidden = false;
    behindGate(true);
    K.status.forget(); // the next person never sees this one's bubbles
    if (state.manifest) { renderRibbon(); renderSide(); }
    // the words need no token: the browser's language (or core.locale) even before sign-in
    const words = Object.keys(i18n.messages).length ? Promise.resolve() : loadI18n().then(fillKeep).catch(() => undefined);
    $("state-pill").textContent = t("locked");
    K.onStatus.forEach((hook) => hook());
    K.signIn.show(message, words); // what the page offers: shell-signin.js
  }

  // the session is over (signed out elsewhere, the user removed): say it now, not at the next click
  function ended(error) { if (error instanceof AuthError) showGate(error.message); }

  // an admin may change this person's role while the page is open: what it offers follows
  async function noticeRole() {
    if (!state.me || !state.me.role) return;
    const me = await api("/api/v1/whoami");
    if (!me.role || me.role === state.me.role) return;
    state.me = { ...state.me, role: me.role };
    renderRibbon(); renderSide(); renderPanes(); renderDock();
  }

  async function refreshStatus() {
    try {
      state.status = await api("/api/v1/status");
      await noticeRole();
      const app = state.status.app || {};
      const label = app.state || "online";
      $("state-pill").textContent = t(String(label));
      $("state-pill").className = `pill ${label === "running" || label === "online" ? "ok" : "warning"}`;
      const name = (state.status.project && state.status.project.name) || app.name;
      if (name) { $("app-name").textContent = name; document.title = name; }
      if (!$("banner").hidden) { $("banner").hidden = true; renderPanes(); renderDock(); }
      K.onStatus.forEach((hook) => hook());
    } catch (error) {
      if (error instanceof AuthError) throw error;
      if (error.status === 403 && startOver("")) return; // the console closed for this person: the page says so
      $("state-pill").textContent = t("offline");
      $("state-pill").className = "pill error";
      $("banner-text").textContent = tf("The daemon does not answer. The page tries again every {seconds} seconds; in a terminal, kdx status tells whether it runs.", { seconds: COUNTS_MS / 1000 });
      $("banner").hidden = false;
      state.status = null;
      K.onStatus.forEach((hook) => hook());
    }
  }

  // below core.ui.console_role: a fresh sign-in goes on to the application, a visit says why not here
  function closeConsole(me, fresh) {
    if (fresh && me.home) { location.assign(me.home); return; }
    $("token-gate").hidden = false;
    behindGate(true);
    $("state-pill").textContent = t("locked");
    K.signIn.closed(me);
  }

  async function boot(signedIn) {
    try {
      const me = await api("/api/v1/whoami").catch((error) => { if (error instanceof AuthError) throw error; return {}; });
      const prefs = await api("/api/v1/ui/prefs");
      await loadI18n((prefs.settings || {}).locale);
      if (me.console === false) { closeConsole(me, signedIn === true); return; }
      state.manifest = await api(`/api/v1/ui/manifest?locale=${encodeURIComponent(i18n.locale)}`);
      state.prefs = prefs;
      state.prefs.layout = prefs.layout || {};
      await loadTheme();
      state.catalog = (await api("/api/v1/ui/catalog").catch(() => ({}))).commands || [];
      state.me = me.name ? me : null;
      $("token-gate").hidden = true;
      behindGate(false);
    } catch (error) {
      if (error instanceof AuthError) showGate(error.message); else toast(error.message, true);
      return;
    }
    state.open = new Set(layout().open || []);
    applyLayout();
    (manifest => (manifest.issues || []).forEach((issue) => toast(`${issue.module}: ${issue.message}`, true)))(state.manifest);
    const all = areas();
    const wanted = layout().area;
    renderRibbon();
    const start = (state.prefs.settings || {}).start_area || "home";
    const first = start === "last" ? wanted : start;
    if (!followRoute()) K.address.quietly(() => selectArea(all.some((a) => a.id === first) ? first : all[0].id));
    (K.afterBoot || []).forEach((hook) => { try { hook(); } catch (error) { toast(error.message, true); } });
    if (drawer()) $("app").classList.add("hide-side"); // start on the content, the list is a tap away
    await refreshStatus();
    try { await refreshCounts(); } catch (error) { /* a bubble never blocks the shell */ }
    // signing in again (after a sign-out, or with a link) boots once more: one timer is enough
    if (!state.ticking) state.ticking = setInterval(() => { refreshStatus().catch(ended); refreshCounts().catch(ended); }, COUNTS_MS);
  }

  // ---- command palette and shortcut sheet --------------------------------------------------

  const palette = { items: [], shown: [], index: 0, returnTo: null };
  const SHORTCUTS = [
    ["Ctrl+K", "Command palette"], ["Ctrl+B", "Show or hide the side list"], ["Ctrl+Alt+B", "Show or hide the inspector"],
    ["Ctrl+J", "Show or hide the bottom panel"], ["Ctrl+\\", "Split the main surface: off, side by side, stacked"],
    ["?", "This list"], ["Esc", "Close the palette or this list"], ["Arrow keys", "Resize a focused splitter by 12 px"],
  ];

  function paletteItems() {
    const items = [];
    areas().forEach((area) => {
      items.push({ kind: "Area", label: area.title, run: () => selectArea(area.id) });
      panelsOf(area).forEach((panel) => items.push({
        kind: "Panel", label: `${area.title} / ${panel.title || panel.id}`,
        run: () => { if (state.area !== area.id) selectArea(area.id); openPanel(area, panel); },
      }));
    });
    [["ribbon", "Show or hide the ribbon"], ["side", "Show or hide the side list"], ["bottom", "Show or hide the bottom panel"], ["inspector", "Show or hide the inspector"]]
      .forEach(([pane, label]) => items.push({ kind: "View", label, run: () => togglePane(pane) }));
    items.forEach((item) => { if (item.kind === "View") item.translated = true; });
    items.push({ kind: "View", translated: true, label: "Focus: hide or show all panels", run: () => togglePane("focus") },
      { kind: "View", translated: true, label: "Split view: off, side by side, stacked", run: () => togglePane("split") });
    ((state.themes && state.themes.themes) || []).forEach((theme) => items.push({ kind: "Theme", label: tf("Theme: {name}", { name: theme.name }), run: () => chooseTheme(theme.name).catch((e) => toast(e.message, true)) }));
    items.push({ kind: "Help", translated: true, label: "Keyboard shortcuts", run: openShortcuts });
    return items;
  }

  function renderPalette() {
    const words = $("palette-input").value.toLowerCase().split(/\s+/).filter(Boolean);
    palette.shown = palette.items.filter((item) => words.every((word) => `${item.kind} ${item.label}`.toLowerCase().includes(word))).slice(0, 50);
    palette.index = Math.min(palette.index, Math.max(0, palette.shown.length - 1));
    const list = $("palette-list");
    list.replaceChildren(...(palette.shown.length ? palette.shown.map((item, index) => {
      const row = el("li", { id: `palette-item-${index}`, role: "option", "aria-selected": String(index === palette.index), onclick: () => runPalette(index) },
        [el("span", { class: "kind", text: item.kind }), el("span", { plain: item.translated ? t(item.label) : item.label })]);
      return row;
    }) : [el("li", { class: "muted", text: "Nothing matches." })]));
    $("palette-input").setAttribute("aria-activedescendant", palette.shown.length ? `palette-item-${palette.index}` : "");
    const chosen = $(`palette-item-${palette.index}`);
    if (chosen) chosen.scrollIntoView({ block: "nearest" });
  }

  // while a dialog is open the page behind it is asleep, so Tab stays in the dialog
  function dialog(id, open) {
    $(id).hidden = !open;
    [...document.body.children].forEach((node) => { if (node.id !== id && node.id !== "toast") node.inert = open; });
  }

  function openPalette() {
    if (!state.manifest) return;
    palette.returnTo = document.activeElement;
    palette.items = paletteItems();
    palette.index = 0;
    $("palette-input").value = "";
    dialog("palette", true);
    renderPalette();
    $("palette-input").focus();
  }

  function closePalette() {
    dialog("palette", false);
    if (palette.returnTo && palette.returnTo.focus) palette.returnTo.focus();
  }

  function runPalette(index) {
    const item = palette.shown[index];
    closePalette();
    if (item) item.run();
  }

  function openShortcuts() {
    palette.returnTo = document.activeElement;
    $("shortcuts-list").replaceChildren(...SHORTCUTS.flatMap(([keys, what]) => [el("dt", {}, [el("kbd", { text: keys })]), el("dd", { text: what })]));
    dialog("shortcuts", true);
    $("shortcuts-close").focus();
  }

  function closeShortcuts() {
    dialog("shortcuts", false);
    if (palette.returnTo && palette.returnTo.focus) palette.returnTo.focus();
  }

  function shortcuts(event) {
    if (!$("token-gate").hidden) return; // the sign-in page has no shortcuts
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test((event.target && event.target.tagName) || "");
    if (event.key === "Escape") {
      if (!$("palette").hidden) closePalette(); else if (!$("shortcuts").hidden) closeShortcuts();
      return;
    }
    if (event.key === "?" && !typing && !event.ctrlKey && !event.metaKey && !event.altKey) { event.preventDefault(); openShortcuts(); return; }
    if (!(event.ctrlKey || event.metaKey) || event.shiftKey) return;
    const key = event.key.toLowerCase();
    if (key === "k") { event.preventDefault(); if ($("palette").hidden) openPalette(); else closePalette(); return; }
    if (key === "\\") { event.preventDefault(); togglePane("split"); return; }
    const pane = key === "b" ? (event.altKey ? "inspector" : "side") : (key === "j" && !event.altKey ? "bottom" : "");
    if (!pane) return;
    event.preventDefault();
    togglePane(pane);
  }

  $("btn-palette").addEventListener("click", openPalette);
  $("palette-icon").append(icon("search", 14));
  $("palette-input").addEventListener("input", () => { palette.index = 0; renderPalette(); });
  $("palette-input").addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const count = palette.shown.length;
      if (count) palette.index = (palette.index + (event.key === "ArrowDown" ? 1 : count - 1)) % count;
      renderPalette();
    } else if (event.key === "Enter") { event.preventDefault(); runPalette(palette.index); }
  });
  $("palette").addEventListener("mousedown", (event) => { if (event.target === $("palette")) closePalette(); });
  $("shortcuts").addEventListener("mousedown", (event) => { if (event.target === $("shortcuts")) closeShortcuts(); });
  $("shortcuts-close").addEventListener("click", closeShortcuts);
  ["a", "b"].forEach((which) => surfaceOf(which).addEventListener("mousedown", () => {
    if (state.focus === which) return;
    state.focus = which;
    $("surface").classList.toggle("focused", which === "a");
    $("surface-b").classList.toggle("focused", which === "b");
    renderTabs();
  }));

  $("token-form").addEventListener("submit", (event) => {
    event.preventDefault();
    state.token = $("token-input").value.trim();
    const choice = $("token-keep").value;
    $("token-input").value = "";
    KdxToken.remember(state.token, choice).catch(() => {}).then(() => {
      if (KdxToken.policy.cookie) state.token = "";
      boot();
    });
  });
  $("token-forget").addEventListener("click", () => {
    KdxToken.forget().then(() => { state.token = ""; showGate(t("Token forgotten."), true); });
  });
  $("btn-collapse").append(icon("collapse", 16));
  $("btn-collapse").addEventListener("click", () => {
    [...state.open].filter((key) => !key.startsWith("closed:")).forEach((key) => state.open.delete(key));
    persistOpen();
    renderSide();
  });
  $("btn-list").append(icon("list", 20));
  $("btn-list").addEventListener("click", () => $("app").classList.remove("hide-side"));
  document.querySelector(".center").addEventListener("click", () => { if (drawer()) $("app").classList.add("hide-side"); });
  document.querySelector(".crumbs").addEventListener("click", () => { if (drawer()) $("app").classList.remove("hide-side"); });
  $("side-back").addEventListener("click", () => $("app").classList.add("hide-side"));
  // a narrower window keeps the current tab in view and says when the row runs on
  window.addEventListener("resize", () => {
    const node = document.querySelector('#tabs .tab[aria-selected="true"]');
    if (node) node.parentElement.scrollIntoView({ block: "nearest", inline: "nearest" });
    $("tabbar").classList.toggle("overflow", $("tabs").scrollWidth > $("tabs").clientWidth + 1);
  });
  // a mouse wheel scrolls the tab row sideways: it never scrolls up and down
  $("tabs").addEventListener("wheel", (event) => {
    if (Math.abs(event.deltaY) <= Math.abs(event.deltaX)) return;
    $("tabs").scrollLeft += event.deltaY;
    event.preventDefault();
  }, { passive: false });
  $("banner-retry").addEventListener("click", () => refreshStatus().catch((error) => { if (error instanceof AuthError) showGate(error.message); }));
  $("brand-logo").append(icon("logo", 20));
  $("skip").addEventListener("click", () => surfaceOf(state.focus).focus());
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && drawer() && !$("app").classList.contains("hide-side") && $("palette").hidden) $("app").classList.add("hide-side");
  });
  $("brand").addEventListener("click", () => { if (state.manifest) selectArea(areas()[0].id); }); // the first area, Home unless moved
  markStatic();
  splitter($("split-side"), "side", "x", 1);
  splitter($("split-bottom"), "bottom", "y", -1);
  splitter($("split-inspector"), "inspector", "x", -1);
  document.addEventListener("keydown", shortcuts);
  window.addEventListener("hashchange", () => { followRoute(); });
  // signed in by the sign-in page or by a link opened in this tab (token-store.js): no reload
  window.addEventListener("kdx-signed-in", () => {
    if (state.manifest && (readToken() || KdxToken.policy.cookie)) { location.reload(); return; } // somebody was signed in: start with a clean page
    state.token = readToken();
    boot(true);
  });
  window.addEventListener("resize", () => { if (state.prefs) applyLayout(); });
  renderInspector([]);
  KdxToken.ready.then(async () => {
    state.token = readToken();
    fillKeep();
    if (state.token || await KdxToken.probe()) boot(); else showGate(KdxToken.note().message);
  });
})();
