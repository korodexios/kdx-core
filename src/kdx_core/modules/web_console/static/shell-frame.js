// The frame around the panels: the View menu (which panes show, split view, theme, language,
// density), the connection details behind the state pill (address, state, up time, version,
// who is signed in, sign out) and the status bar. Everything here has a terminal twin:
// kdx ui layout set, kdx ui theme set, kdx locale set, kdx ui look, kdx status, kdx whoami.
"use strict";

(window.kdxShellParts = window.kdxShellParts || []).push((K) => {
  const { el, t, tf, state, $ } = K;
  const PANE_NAMES = { ribbon: "Areas strip", side: "Side list", bottom: "Bottom panel", inspector: "Inspector" };
  const fail = (error) => K.toast(error.message, true);

  // ---- popovers: one open at a time, Esc or a click elsewhere closes it -----------------------

  const popovers = { "view-menu": "btn-view", conn: "state-pill", "tab-menu": "tab-more" };
  let openId = "";

  function closePopover(returnFocus) {
    if (!openId) return;
    const button = $(popovers[openId]);
    $(openId).hidden = true;
    button.setAttribute("aria-expanded", "false");
    openId = "";
    if (returnFocus) button.focus();
  }

  function openPopover(id, draw) {
    if (openId === id) { closePopover(true); return; }
    closePopover(false);
    const box = $(id);
    const button = $(popovers[id]);
    draw(box);
    box.hidden = false;
    button.setAttribute("aria-expanded", "true");
    openId = id;
    // under its button, kept inside the window
    const rect = button.getBoundingClientRect();
    const width = Math.min(box.offsetWidth || 300, window.innerWidth - 16);
    box.style.top = `${Math.round(rect.bottom + 6)}px`;
    box.style.left = `${Math.round(Math.max(8, Math.min(rect.right - width, window.innerWidth - width - 8)))}px`;
    const first = box.querySelector("input, select, button");
    if (first) first.focus();
  }

  document.addEventListener("mousedown", (event) => {
    if (!openId) return;
    const box = $(openId);
    if (!box.contains(event.target) && !$(popovers[openId]).contains(event.target)) closePopover(false);
  });
  document.addEventListener("keydown", (event) => { if (event.key === "Escape" && openId) { event.stopPropagation(); closePopover(true); } }, true);

  // ---- the View menu ---------------------------------------------------------------------------

  function select(id, label, options, value, onChange) {
    const node = el("select", { id }, options.map(([key, text]) => el("option", { value: key, plain: text })));
    node.value = value;
    node.addEventListener("change", () => onChange(node.value));
    return el("label", { class: "menu-row", for: id }, [el("span", { text: label }), node]);
  }

  function drawView(box) {
    const off = K.hidden();
    const panes = K.PANES.map((pane) => {
      const box = el("input", { type: "checkbox", "data-pane": pane });
      box.checked = K.paneVisible(pane); // what is on screen, so an empty pane is not a ticked box that shows nothing
      box.addEventListener("change", () => K.togglePane(pane));
      return el("label", { class: "inline" }, [box, el("span", { text: PANE_NAMES[pane] })]);
    });
    const all = K.PANES.every((pane) => off.includes(pane));
    const focus = el("button", { type: "button", class: "plain", "data-pane": "focus", "aria-pressed": String(all),
      text: all ? "Show all panes" : "Focus: hide all panes", onclick: () => K.togglePane("focus") });
    const look = (state.prefs && state.prefs.settings) || {};
    const themes = ((state.themes && state.themes.themes) || []).map((theme) => [theme.name, theme.name]);
    const tabs = el("input", { type: "checkbox", id: "view-tabs" });
    tabs.checked = K.tabsOn();
    tabs.addEventListener("change", () => K.setTabs(tabs.checked ? "on" : "off"));
    const bare = state.tabs.find((tab) => tab.key === state.active && tab.panel.bare);
    box.replaceChildren(
      ...(bare ? [el("fieldset", { class: "menu-group" }, [el("legend", { text: "This screen" }), ...K.screenButtons(bare)])] : []),
      el("fieldset", { class: "menu-group" }, [el("legend", { text: "Show" }), ...panes,
        el("label", { class: "inline", title: "Keep each opened screen as a tab; off: one screen at a time" }, [tabs, el("span", { text: "Tabs" })]), focus]),
      ...(K.narrow() ? [] : [select("view-split", t("Split view"), [["off", t("Off")], ["vertical", t("Side by side")], ["horizontal", t("Stacked")]],
        K.layout().split || "off", (mode) => K.setSplit(mode))]), // a phone has room for one pane
      select("theme-select", t("Theme"), themes, state.themes ? state.themes.active : "",
        (name) => K.chooseTheme(name).then(() => drawView(box)).catch(fail)),
      select("lang", t("Language"), K.languages(), document.documentElement.lang || "en", K.setLocale),
      select("view-density", t("Density"), [["comfortable", t("Comfortable")], ["compact", t("Compact")]], look.density || "comfortable",
        (value) => K.savePrefs({ settings: { density: value === "comfortable" ? null : value } }).then(K.applyLook).catch(fail)),
      el("button", { type: "button", class: "plain", text: "All settings", onclick: () => { closePopover(false); K.go("settings", "appearance"); } }));
  }

  // ---- the tab menu: close several tabs at once (the ⋯ button, or a right click on a tab) -----

  function drawTabMenu(box, key) {
    const shown = K.shownTabs();
    const current = key || state.active;
    const index = shown.findIndex((tab) => tab.key === current);
    const item = (text, which, disabled) => el("button", { type: "button", class: "plain", text, disabled: disabled || null,
      onclick: () => { closePopover(true); K.closeGroup(which, current); } });
    const title = index >= 0 ? shown[index].title : "";
    box.replaceChildren(
      ...(title ? [el("p", { class: "muted", plain: title })] : []),
      item("Close this tab", "one", index < 0),
      item("Close the other tabs", "others", shown.length < 2 || index < 0),
      item("Close the tabs to the right", "right", index < 0 || index === shown.length - 1),
      item("Close all tabs", "all", !shown.length),
      el("button", { type: "button", class: "plain", text: "Turn tabs off", onclick: () => { closePopover(false); K.setTabs("off"); } }),
      el("p", { class: "muted", plain: `${t("Same in a terminal:")} kdx ui layout set --tabs off` }));
  }

  K.tabMenu = (key) => openPopover("tab-menu", (box) => drawTabMenu(box, key));
  $("tab-more").append(K.icon("more", 18));
  $("tab-more").addEventListener("click", () => K.tabMenu(""));

  $("view-icon").append(K.icon("pane-split", 16));
  $("btn-view").addEventListener("click", () => openPopover("view-menu", drawView));
  // a pane switched by a shortcut redraws an open menu, so its boxes never lie
  K.onLayout.push(() => { if (openId === "view-menu") drawView($("view-menu")); });

  // ---- connection details and the status bar -----------------------------------------------------

  function upTime(seconds) {
    if (typeof seconds !== "number") return "";
    const s = Math.floor(seconds);
    if (s < 60) return tf("{n} s", { n: s });
    if (s < 3600) return tf("{m} min", { m: Math.floor(s / 60) });
    if (s < 86400) return tf("{h} h {m} min", { h: Math.floor(s / 3600), m: Math.floor((s % 3600) / 60) });
    return tf("{d} d {h} h", { d: Math.floor(s / 86400), h: Math.floor((s % 86400) / 3600) });
  }

  const app = () => (state.status && state.status.app) || {};
  const who = () => (state.me ? `${state.me.name} · ${state.me.role}` : t("anonymous"));

  function drawConn(box) {
    const status = app();
    const pairs = [
      [t("Address"), location.origin],
      [t("State"), state.status ? t(String(status.state || "online")) : t("offline")],
      [t("Up for"), upTime(status.uptime_seconds) || "-"],
      [t("Version"), status.version || "-"],
      [t("Signed in as"), who()],
    ];
    box.replaceChildren(
      el("h2", { text: "Connection" }),
      K.pairList(pairs),
      el("p", { class: "muted", plain: `${t("Same in a terminal:")} kdx status · kdx whoami` }),
      el("div", { class: "row" }, [
        el("button", { type: "button", class: "plain", text: "Check now", onclick: () => K.refreshStatus().then(() => drawConn(box)).catch(fail) }),
        el("span", { class: "grow" }),
        el("button", { type: "button", class: "plain", text: "Sign out", onclick: signOut }),
      ]));
  }

  // forget the remembered token (or the session cookie) and show the sign-in page
  function signOut() {
    closePopover(false);
    KdxToken.forget().catch(() => {}).then(() => { state.token = ""; K.showGate(t("Signed out."), true); });
  }

  $("state-pill").addEventListener("click", () => openPopover("conn", drawConn));

  K.onStatus.push(() => {
    const status = app();
    $("status-state").textContent = state.status ? tf("Daemon {state}", { state: t(String(status.state || "online")) }) : t("Daemon offline");
    $("status-uptime").textContent = state.status && status.uptime_seconds !== undefined ? tf("up {time}", { time: upTime(status.uptime_seconds) }) : "";
    $("status-version").textContent = status.version ? `v${status.version}` : "";
    $("status-user").textContent = who();
    if (openId === "conn") drawConn($("conn"));
  });
});
