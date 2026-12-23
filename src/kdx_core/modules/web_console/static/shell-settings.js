// The Settings area: make the shell your own. Appearance (theme, accent colour, density, text
// size, language), Menu (order, names and visibility of areas and their screens, start area,
// ribbon labels), Home (favourites and your own buttons), Layout (panes) and Account (your own
// password). Each change is saved on the daemon at once, and each has a terminal twin:
// kdx ui look | menu | layout | theme, kdx users passwd. Appearance also holds the status colours:
// a colour per state, which states show as bubbles, number or dot (settings.states, kdx ui look).
"use strict";

(window.kdxShellParts = window.kdxShellParts || []).push((K) => {
  const { el, t, tf, toast, state } = K;

  const settingsOf = () => state.prefs.settings || {};
  const fail = (error) => toast(error.message, true);
  const row = (label, id, control) => el("div", { class: "setting" }, [el("label", { for: id, text: label }), control]);
  const terminal = (text) => el("p", { class: "muted", plain: `${t("Same in a terminal:")} ${text}` });

  function select(id, options, value, onChange) {
    const node = el("select", { id }, options.map(([key, label]) => el("option", { value: key, plain: label })));
    node.value = value;
    node.addEventListener("change", () => onChange(node.value));
    return node;
  }

  async function saveLook(change, content) {
    try { await K.savePrefs({ settings: change }); } catch (error) { fail(error); return; }
    if ("accent" in change && !change.accent) await K.loadTheme(); else K.applyLook();
    renderAppearance(content);
  }

  // ---- Appearance: status colours and bubbles ------------------------------------------------

  const STATE_NAMES = { error: "Error", waiting: "Waiting", warning: "Warning", running: "Running", ok: "OK", done: "Done" };
  const BUBBLE_STATES = ["error", "waiting", "warning", "running"];
  const statesOf = () => settingsOf().states || {};

  // the first theme in use a colour is lost on (its panel needs 3:1, as the server asks), else null
  function weakOn(colour) {
    const found = K.status.themesInUse().find((theme) => K.contrast(colour, theme.panel) < 3);
    return found ? { scheme: found.name, ratio: K.contrast(colour, found.panel) } : null;
  }

  // *stored* with only what this window changed from *before* to *next*
  function changed(before = {}, next = {}, stored = {}) {
    const result = { ...stored };
    new Set([...Object.keys(before), ...Object.keys(next)]).forEach((key) => {
      if (JSON.stringify(before[key]) === JSON.stringify(next[key])) return;
      if (next[key] === undefined) delete result[key]; else result[key] = next[key];
    });
    return result;
  }

  async function saveStates(next, content) {
    const before = statesOf();
    try {
      await K.savePrefs((stored) => {
        const clean = changed(before, next, (stored.settings || {}).states);
        clean.colors = changed(before.colors, next.colors, ((stored.settings || {}).states || {}).colors);
        if (!Object.keys(clean.colors).length) delete clean.colors; // an empty bubbles list stays: no bubbles
        return { settings: { states: Object.keys(clean).length ? clean : null } };
      });
    } catch (error) { fail(error); return; }
    K.applyLook();
    K.renderRibbon();
    K.renderSide();
    renderAppearance(content);
  }

  function stateRows(content) {
    const mine = statesOf();
    const note = el("p", { class: "contrast-note error", role: "status", hidden: true });
    const warn = (weak) => { note.hidden = !weak; note.textContent = weak ? tf("This colour is hard to see on the {scheme} theme: contrast {ratio}:1, at least 3:1 is needed.", { scheme: weak.scheme, ratio: weak.ratio.toFixed(1) }) : ""; };
    const lines = Object.entries(STATE_NAMES).map(([name, word]) => {
      const now = K.status.colourOf(name) || "#808080";
      const input = el("input", { id: `look-state-${name}`, type: "color", value: now, "aria-label": t(word) });
      input.addEventListener("input", () => warn(weakOn(input.value)));
      input.addEventListener("change", () => {
        if (weakOn(input.value)) { input.value = now; return; } // refused: the colour stays as it was
        saveStates({ ...mine, colors: { ...(mine.colors || {}), [name]: input.value } }, content);
      });
      const sample = el("span", { class: `chip state-${name}` }, [K.icon(BUBBLE_STATES.includes(name) ? `state-${name}` : `row-${name}`, 12), el("span", { text: word })]);
      const shown = mine.bubbles || BUBBLE_STATES;
      const box = el("input", { id: `look-state-bubble-${name}`, type: "checkbox", disabled: !BUBBLE_STATES.includes(name) });
      box.checked = shown.includes(name);
      box.addEventListener("change", () => saveStates({ ...mine, bubbles: BUBBLE_STATES.filter((item) => (item === name ? box.checked : shown.includes(item))) }, content));
      const faint = K.status.ignored().includes(name) ? [el("span", { class: "muted", role: "status", text: "Too faint on this theme; the default is used." })] : [];
      return el("div", { class: "state-line" }, [el("label", { for: `look-state-${name}`, text: word }), input, sample, ...faint,
        ...(BUBBLE_STATES.includes(name) ? [el("label", { class: "inline" }, [box, el("span", { text: "Show as a bubble" })])] : [])]);
    });
    const style = select("look-bubble-style", [["number", t("Number")], ["dot", t("Dot")]], mine.bubble_style || "number", (value) => saveStates({ ...mine, bubble_style: value }, content));
    const reset = el("button", { type: "button", class: "plain", text: "Reset to defaults", disabled: !Object.keys(mine).length, onclick: () => saveStates({}, content) });
    return [el("h2", { text: "Status colours" }), el("div", { class: "state-look" }, lines), note, row("Bubbles show", "look-bubble-style", style), reset,
      el("p", { class: "muted", text: "A colour must stand out on the theme you use (3:1). The icon of each state stays, so colour is never the only sign." }),
      terminal("kdx ui look --state-color waiting=#b45309 --bubbles error,waiting --bubble-style dot --states-reset")];
  }

  // ---- Appearance ---------------------------------------------------------------------------

  function renderAppearance(content) {
    const look = settingsOf();
    const themes = state.themes.themes.map((theme) => [theme.name, `${theme.name} (${theme.source})`]);
    const theme = select("look-theme", themes, state.themes.active, (name) => K.chooseTheme(name).then(() => renderAppearance(content)).catch(fail));
    const colour = el("input", { id: "look-accent", type: "color", value: look.accent || "#5b3fd1" });
    colour.addEventListener("change", () => saveLook({ accent: colour.value }, content));
    const accent = el("span", { class: "row" }, [colour,
      el("button", { type: "button", class: "plain", text: "Use the theme's colour", disabled: !look.accent, onclick: () => saveLook({ accent: null }, content) })]);
    // the accent marks the current area and links: it must stand out from the page (3:1 at least)
    const background = getComputedStyle(document.documentElement).getPropertyValue("--kdx-bg").trim();
    const ratio = look.accent && /^#[0-9a-f]{6}$/i.test(background) ? K.contrast(look.accent, background) : 0;
    const contrastNote = ratio && ratio < 3
      ? el("p", { class: "contrast-note error", role: "status", plain: tf("This colour is hard to see on this theme: contrast {ratio}:1, at least 3:1 is needed.", { ratio: ratio.toFixed(1) }) })
      : null;
    const density = select("look-density", [["comfortable", t("Comfortable")], ["compact", t("Compact")]], look.density || "comfortable",
      (value) => saveLook({ density: value === "comfortable" ? null : value }, content));
    const size = select("look-size", [["small", t("Small")], ["normal", t("Normal")], ["large", t("Large")]], look.font_size || "normal",
      (value) => saveLook({ font_size: value === "normal" ? null : value }, content));
    const technical = el("input", { id: "look-technical", type: "checkbox" });
    technical.checked = look.technical === "shown";
    technical.addEventListener("change", () => saveLook({ technical: technical.checked ? "shown" : null }, content));
    const language = select("look-language", K.languages(), document.documentElement.lang || "en", K.setLocale);
    K.keepFocus(content, () => content.replaceChildren(
      row("Theme", "look-theme", theme), row("Accent colour", "look-accent", accent), ...(contrastNote ? [contrastNote] : []), row("Density", "look-density", density),
      row("Text size", "look-size", size), row("Language", "look-language", language),
      row("Always show technical details", "look-technical", technical),
      el("p", { class: "muted", text: "Themes are CSS token files: built in, <project>/themes/ and data/ui/themes/." }),
      terminal("kdx ui theme set NAME · kdx ui look --accent #5b3fd1 --density compact --font-size large --technical always · kdx locale set sk"),
      ...stateRows(content)));
  }

  // ---- Menu ---------------------------------------------------------------------------------

  async function saveMenu(change, content) {
    try { await K.savePrefs(change); } catch (error) { fail(error); return; }
    K.renderRibbon();
    K.renderSide();
    renderMenu(content);
  }

  // up and down swap neighbours in the visible order and write the whole order once
  function move(list, index, step, content) {
    const order = list.map((area) => area.id);
    const target = index + step;
    if (target < 0 || target >= order.length) return;
    [order[index], order[target]] = [order[target], order[index]];
    const nav = {};
    order.forEach((id, at) => { nav[id] = { order: at }; });
    saveMenu({ nav }, content);
  }

  function nameInput(id, original, current, save) {
    const input = el("input", { id, type: "text", placeholder: original, "aria-label": tf("Name for {name}", { name: original }) });
    input.value = current || "";
    input.addEventListener("change", () => save(input.value.trim() || null));
    return input;
  }

  function visibleBox(id, shown, locked, save) {
    const box = el("input", { id, type: "checkbox", disabled: locked, "aria-label": "Shown" });
    box.checked = shown;
    box.addEventListener("change", () => save(box.checked ? null : true));
    return box;
  }

  function areaRows(content) {
    const nav = state.prefs.nav || {};
    const shown = K.areas();
    const declared = K.declaredAreas();
    // the visible areas in their order, then the hidden ones, so a hidden area can come back
    const list = [...shown.map((area) => declared.find((item) => item.id === area.id)), ...declared.filter((area) => !shown.some((item) => item.id === area.id))];
    return list.map((area, index) => {
      const own = nav[area.id] || {};
      const locked = area.id === "settings" || area.id === "help";
      const panels = K.declaredPanels(area).map((panel) => {
        const key = `${area.id}.${panel.id}`;
        const mine = (state.prefs.panels || {})[key] || {};
        const save = (field) => (value) => saveMenu({ panels: { [key]: { [field]: value } } }, content);
        return el("div", { class: "menu-panel" }, [
          visibleBox(`menu-p-${key}`, !mine.hidden, false, save("hidden")),
          nameInput(`menu-pn-${key}`, panel.title || panel.id, mine.label, save("label"))]);
      });
      const save = (field) => (value) => saveMenu({ nav: { [area.id]: { [field]: value } } }, content);
      const visibleIndex = shown.findIndex((item) => item.id === area.id);
      // the controls sit outside <summary>: a space typed in a name must not fold the row
      return el("div", { class: "menu-area" }, [
        el("div", { class: "row" }, [
          K.icon(area.icon, 18),
          nameInput(`menu-n-${area.id}`, area.title, own.label, save("label")),
          el("label", { class: "inline" }, [visibleBox(`menu-v-${area.id}`, !own.hidden, locked, save("hidden")), el("span", { text: "Shown" })]),
          el("button", { type: "button", id: `menu-up-${area.id}`, class: "plain", text: "Up", "aria-label": tf("Move {name} up", { name: area.title }), disabled: visibleIndex <= 0, onclick: () => move(shown, visibleIndex, -1, content) }),
          el("button", { type: "button", id: `menu-down-${area.id}`, class: "plain", text: "Down", "aria-label": tf("Move {name} down", { name: area.title }), disabled: visibleIndex < 0 || visibleIndex >= shown.length - 1, onclick: () => move(shown, visibleIndex, 1, content) }),
        ]),
        ...(panels.length ? [el("details", {}, [el("summary", { plain: tf("Screens ({count})", { count: panels.length }) }), el("div", { class: "menu-panels" }, panels)])] : []),
      ]);
    });
  }

  function renderMenu(content) {
    const look = settingsOf();
    const start = select("menu-start", [["home", t("Home")], ["last", t("Where I left off")], ...K.declaredAreas().filter((a) => a.id !== "home").map((a) => [a.id, a.title])],
      look.start_area || "home", (value) => saveMenu({ settings: { start_area: value === "home" ? null : value } }, content));
    const labels = el("input", { id: "menu-labels", type: "checkbox" });
    labels.checked = K.layout().ribbon !== "icons";
    labels.addEventListener("change", () => { K.saveLayout({ ribbon: labels.checked ? "labels" : "icons" }); K.applyLayout(); });
    const reset = el("button", { type: "button", class: "plain", text: "Reset the menu", onclick: async () => {
      try { await K.savePrefs({ nav: Object.fromEntries(Object.keys(state.prefs.nav || {}).map((k) => [k, null])), panels: Object.fromEntries(Object.keys(state.prefs.panels || {}).map((k) => [k, null])) }); }
      catch (error) { fail(error); return; }
      saveMenu({}, content);
    } });
    K.keepFocus(content, () => content.replaceChildren(
      row("Open on", "menu-start", start),
      el("div", { class: "setting" }, [el("label", { for: "menu-labels", text: "Names beside the icons" }), labels]),
      el("p", { class: "muted", text: "Rename, hide or move an area; open it to rename or hide its screens. An empty name brings back the original." }),
      el("div", { class: "menu-areas" }, areaRows(content)), reset,
      terminal("kdx ui menu --order home,commands --rename commands=Run --hide activity/audit · kdx ui look --start last")));
  }

  // ---- Home: favourites and own buttons -----------------------------------------------------

  function renderHomeItems(content) {
    const favourites = K.layout().favorites || [];
    const buttons = state.prefs.buttons || [];
    const listOf = (items, describe, remove, emptyText) => (items.length
      ? el("ul", { class: "plain-list" }, items.map((item, index) => el("li", { class: "row" }, [
        el("span", { class: "grow", plain: describe(item) }),
        el("button", { type: "button", class: "plain", text: "Remove", onclick: () => remove(index) })])))
      : el("p", { class: "muted", text: emptyText }));
    K.keepFocus(content, () => content.replaceChildren(
      el("h2", { text: "Favourites" }),
      listOf(favourites, (id) => id, (index) => { K.changeList("favorites", favourites[index], false); setTimeout(() => renderHomeItems(content), 0); },
        "Nothing pinned yet. The star beside a screen's title pins it to Home."),
      el("h2", { text: "Your buttons" }),
      listOf(buttons, (own) => `${own.label} - kdx ${own.command}`, (index) => K.savePrefs((stored) => ({ buttons: (stored.buttons || []).filter((own) => own.id !== buttons[index].id) })).then(() => renderHomeItems(content)).catch(fail),
        "No buttons yet. A command form can add itself to Home as a button, with the values you typed."),
      terminal("kdx ui menu --favorite system/daemon --unfavorite system/daemon · kdx ui prefs show")));
  }

  // ---- Layout -------------------------------------------------------------------------------

  const PANE_NAMES = { ribbon: "Areas strip", side: "Side list", bottom: "Bottom panel", inspector: "Inspector" };

  function renderLayout(content) {
    const hidden = K.layout().hidden || [];
    const panes = Object.entries(PANE_NAMES).map(([pane, label]) => {
      const box = el("input", { id: `pane-${pane}`, type: "checkbox" });
      box.checked = !hidden.includes(pane);
      box.addEventListener("change", () => {
        const now = (K.layout().hidden || []).filter((item) => item !== pane);
        K.saveLayout({ hidden: box.checked ? now : [...now, pane] });
        K.applyLayout();
      });
      return el("label", { class: "inline" }, [box, el("span", { text: label })]);
    });
    const sizes = Object.keys(K.LIMITS).map((key) => {
      const input = el("input", { id: `size-${key}`, type: "number", min: K.LIMITS[key][0], max: K.LIMITS[key][1], value: String(K.sizeOf(key)) });
      input.addEventListener("change", () => { input.value = String(K.setSize(key, Number(input.value) || K.LIMITS[key][2], true)); });
      return row(tf("{pane} (px)", { pane: t(PANE_NAMES[key]) }), `size-${key}`, input);
    });
    const reset = el("button", { type: "button", class: "plain", text: "Reset layout", onclick: async () => {
      const favourites = K.layout().favorites || [];
      try { await K.api("/api/v1/ui/prefs?section=layout", { method: "DELETE" }); } catch (error) { fail(error); return; }
      state.prefs.layout = {};
      if (favourites.length) K.saveLayout({ favorites: favourites }); // favourites belong to the menu
      K.applyLayout();
      renderLayout(content);
    } });
    const list = select("side-list", [["auto", t("Hide it while it holds one item")], ["always", t("Always show it")]],
      K.menus.kept() ? "always" : "auto", (value) => { K.saveLayout({ side_list: value }); K.applyLayout(); });
    K.keepFocus(content, () => content.replaceChildren(el("div", { class: "row" }, panes), row("Side list", "side-list", list), ...sizes, reset,
      el("p", { class: "muted", text: "Drag a splitter, or focus it and use the arrow keys." }),
      terminal("kdx ui layout show | set --hide inspector --side-list always | reset")));
  }

  // ---- Account: change your own password (shown for stored users; the owner token has none) ----

  function renderAccount(content) {
    const name = (state.me && state.me.name) || "";
    const field = (id, label, auto) => el("div", { class: "gate-field" }, [
      el("label", { for: id, text: label }), el("input", { id, type: "password", autocomplete: auto })]);
    const error = el("p", { id: "account-error", class: "gate-error", role: "alert", tabindex: "-1", hidden: true });
    const done = el("p", { id: "account-done", class: "muted", role: "status" });
    const button = el("button", { type: "submit", text: "Change password" });
    const form = el("form", { class: "account-form", novalidate: true }, [
      // the name lets a password manager file the new password under the right account
      el("input", { type: "text", autocomplete: "username", value: name, hidden: true, tabindex: "-1", "aria-hidden": "true" }),
      field("account-old", "Current password", "current-password"), field("account-new", "New password", "new-password"),
      field("account-again", "New password again", "new-password"), error, el("div", {}, [button]), done]);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (button.disabled) return;
      done.textContent = "";
      const values = ["account-old", "account-new", "account-again"].map((id) => form.querySelector(`#${id}`).value);
      const { problem, status } = await K.signIn.changePassword(...values, button);
      if (status === 401) form.querySelector("#account-old").value = ""; // wrong: type it again
      if (problem) { K.signIn.say(error, problem); return; }
      error.hidden = true;
      form.querySelectorAll("input[type=password]").forEach((input) => { input.value = ""; });
      done.textContent = t("Password changed. Your other devices are signed out.");
    });
    content.replaceChildren(
      el("p", { plain: tf("Signed in as {name}.", { name }) }),
      el("h2", { text: "Change password" }), form,
      terminal(`kdx users passwd ${name}`));
  }

  K.renderers = Object.assign(K.renderers || {}, {
    appearance: renderAppearance, menu: renderMenu, "home-items": renderHomeItems, layout: renderLayout, account: renderAccount,
  });
});
