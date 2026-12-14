// Rows by state: colour and order, only when the person asks for them.
// A table whose panel declares `status = { column, map, since }` is drawn exactly as the module
// declared it; the state shows only as a chip in its column. A small "View" menu above such a
// table lets a person colour the rows by state and/or sort them (what waits first, longest
// waiting). The choice is theirs alone, kept per panel on the daemon (layout.views, the same as
// `kdx ui layout set --panel AREA/PANEL --highlight on --sort waiting_first`). Sorting works on
// the rows already loaded and never changes the server's order or paging.
// A coloured row is never colour alone: its first cell gets an icon and a word for screen readers.
// Everything is written with textContent, never as HTML.
"use strict";

(window.kdxShellParts = window.kdxShellParts || []).push((K) => {
  const { el, t, tf, icon } = K;

  const STATES = ["error", "waiting", "warning", "running", "ok", "done"]; // severity order
  const SORTS = ["original", "waiting_first", "oldest_first"];
  const WORDS = { error: "Error", waiting: "Waiting", warning: "Warning", running: "Running", ok: "OK", done: "Done" };
  Object.assign(K.ICONS, {
    "row-ok": "M5 12.5l4.5 4.5L19 7.5",
    "row-done": "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z|M8.5 12.5l2.5 2.5 4.5-5",
  });

  const dig = (row, path) => String(path).split(".").reduce((node, key) => (node === null || node === undefined ? undefined : node[key]), row);

  // the usual words for each state, read when no map names a value
  const STATE_WORDS = {
    ok: ["ok", "ready", "success", "succeeded", "passed", "active", "enabled", "up", "true", "yes"],
    warning: ["warn", "warning", "degraded", "stale", "retrying", "slow"],
    error: ["bad", "error", "failed", "failure", "dead", "down", "refused", "denied", "false", "no"],
    waiting: ["waiting", "queued", "pending"],
    running: ["running", "busy", "starting", "stopping"],
    done: ["done", "finished", "cancelled"],
  };

  // a range key ["op", number, state] holds for a value that is a number: a number, or a text that
  // is one ("3"); a blank text, null, a boolean or "12 GB" is no number, so no range holds
  const COMPARE = { ">": (a, b) => a > b, ">=": (a, b) => a >= b, "<": (a, b) => a < b, "<=": (a, b) => a <= b };
  function rangeState(value, ranges) {
    const number = typeof value === "number" || (typeof value === "string" && value.trim() !== "") ? Number(value) : NaN;
    if (!Number.isFinite(number)) return "";
    const hit = (ranges || []).find((range) => COMPARE[range[0]] && COMPARE[range[0]](number, Number(range[1])));
    return hit ? String(hit[2]).toLowerCase() : "";
  }

  // THE state of a value, for the chip, the row colour, the cards and the sorting alike: a declared
  // map first (the exact value), then the first range that holds, then the usual words; case never
  // matters; a value nothing names has no state ("": no colour)
  function stateOf(value, map, ranges) {
    if (value === null || value === undefined) return "";
    const word = String(value).toLowerCase();
    const own = Object.entries(map || {}).find(([key]) => String(key).toLowerCase() === word);
    const named = own ? String(own[1]).toLowerCase() : rangeState(value, ranges) || Object.keys(STATE_WORDS).find((state) => STATE_WORDS[state].includes(word));
    return STATES.includes(named) ? named : "";
  }

  // the word and icon that tell a state beside its colour (cards; rows have their own mark)
  function stateWord(state) {
    return el("small", { class: "state-word" }, [icon(state === "ok" || state === "done" ? `row-${state}` : `state-${state}`, 12), el("span", { plain: t(WORDS[state]) })]);
  }

  const rowState = (status, row) => stateOf(dig(row, status.column), status.map);

  // the columns as drawn: the status column's chip also reads the panel's status.map
  function withStatus(columns, status) {
    if (!status) return columns;
    return columns.map((c) => (c.key === status.column ? Object.assign({}, c, { states: Object.assign({}, c.states, status.map) }) : c));
  }

  // a time as milliseconds, or NaN. A JSON number is epoch seconds (milliseconds above 1e12); a string
  // is read only as a date text, never as digits ("2026" or "20261209" are not times).
  function timeOf(value) {
    if (typeof value === "number") return Number.isFinite(value) ? (value > 1e12 ? value : value * 1000) : NaN;
    if (typeof value !== "string" || /^\s*\d+\s*$/.test(value)) return NaN;
    return Date.parse(value);
  }

  // a time cell's text in the person's page language (the i18n locale), not the browser's default:
  // a JSON number below 1e11 is epoch seconds, above it milliseconds, anything else a date text
  function timeText(value, locale) {
    const n = Number(value);
    const date = Number.isFinite(n) && String(value).trim() !== "" ? new Date(n < 1e11 ? n * 1000 : n) : new Date(value);
    if (Number.isNaN(date.getTime())) return String(value);
    try { return date.toLocaleString(locale || undefined); } catch (e) { return date.toLocaleString(); }
  }

  // A new array; the rows are never changed. Stable: ties keep their original order.
  //   waiting_first: most severe state first (error, waiting, warning, running, ok, done), a row of
  //                  unknown state after them all
  //   oldest_first:  rows not yet ok or done, oldest `since` first; then every other row (ok, done,
  //                  a `since` that cannot be read) in its original order
  function sortRows(rows, status, sort) {
    const marked = rows.map((row, index) => ({ row, index, state: rowState(status, row) }));
    const rank = (item) => (STATES.includes(item.state) ? STATES.indexOf(item.state) : STATES.length);
    if (sort === "waiting_first") {
      return marked.sort((a, b) => rank(a) - rank(b) || a.index - b.index).map((item) => item.row);
    }
    if (sort === "oldest_first" && status.since) {
      marked.forEach((item) => { item.time = item.state === "ok" || item.state === "done" ? NaN : timeOf(dig(item.row, status.since)); });
      const aged = marked.filter((item) => !Number.isNaN(item.time)).sort((a, b) => a.time - b.time || a.index - b.index);
      return [...aged, ...marked.filter((item) => Number.isNaN(item.time))].map((item) => item.row);
    }
    return rows.slice();
  }

  const keyOf = (area, panel) => `${area && area.id}/${panel.id}`;

  // what this person chose for the panel; the default is "nothing": rows as declared
  function viewOf(area, panel) {
    const mine = (K.layout().views || {})[keyOf(area, panel)];
    const own = mine && typeof mine === "object" ? mine : {};
    const sort = SORTS.includes(own.sort) && (own.sort !== "oldest_first" || panel.status.since) ? own.sort : "original";
    return { highlight: own.highlight === true, sort };
  }

  function remember(area, panel, view) {
    const key = keyOf(area, panel);
    const plain = !view.highlight && view.sort === "original";
    // only this panel is sent: the daemon merges per panel, so another tab's choice for another panel stays
    K.saveLayout({ views: { [key]: plain ? null : view } });
  }

  // a coloured row: its class (the tint comes from CSS under tbody.tinted) and, in its first
  // cell, an icon and a word, so the state is never told by colour alone
  function markRow(tr, status, row) {
    const state = rowState(status, row);
    if (!state) return;
    tr.classList.add(`state-${state}`);
    const word = tf("State: {state}", { state: t(WORDS[state]) });
    const mark = el("span", { class: "row-state", title: word }, [
      icon(state === "ok" || state === "done" ? `row-${state}` : `state-${state}`, 12),
      el("span", { class: "sr-only", plain: `${word}. ` }),
    ]);
    const cell = tr.firstElementChild;
    if (cell) cell.prepend(mark);
  }

  let openKey = ""; // the menu that is open stays open when the table is drawn again,
  let focusId = ""; // and the control the person was on keeps the keyboard

  // The "View" menu: a native <details>, so Enter/Space open it and Tab walks its controls.
  function viewMenu(area, panel, view, redraw) {
    const key = keyOf(area, panel);
    const menu = el("details", { class: "view-menu" });
    const summary = el("summary", { text: "View", "aria-label": "View: colour and order of the rows" });
    const change = (patch, control) => { openKey = key; focusId = control; remember(area, panel, Object.assign({}, view, patch)); redraw(); };
    const tick = el("input", { type: "checkbox", id: `view-colour-${panel.id}` });
    tick.checked = view.highlight;
    tick.addEventListener("change", () => change({ highlight: tick.checked }, tick.id));
    const choices = [["original", "Original order"], ["waiting_first", "What waits first"]];
    if (panel.status.since) choices.push(["oldest_first", "Longest waiting"]);
    const radios = el("fieldset", { class: "view-sort" }, [el("legend", { text: "Sort rows" }), ...choices.map(([value, label]) => {
      const radio = el("input", { type: "radio", id: `view-sort-${panel.id}-${value}`, name: `view-sort-${panel.id}`, value });
      radio.checked = view.sort === value;
      radio.addEventListener("change", () => change({ sort: value }, radio.id));
      return el("label", {}, [radio, el("span", { text: label })]);
    })]);
    const terminal = el("p", { class: "muted", plain: `${t("Same in a terminal:")} kdx ui layout set --panel ${key} --highlight on --sort waiting_first` });
    menu.append(summary, el("div", { class: "view-pop" }, [el("label", {}, [tick, el("span", { text: "Colour rows by state" })]), radios, terminal]));
    menu.addEventListener("toggle", () => { openKey = menu.open ? key : (openKey === key ? "" : openKey); });
    menu.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && menu.open) { menu.open = false; summary.focus(); event.stopPropagation(); }
    });
    if (openKey === key) {
      menu.open = true;
      setTimeout(() => { (focusId && document.getElementById(focusId) || summary).focus(); focusId = ""; }, 0);
    }
    return menu;
  }

  // the key of a row: the value of its first column, "" when there is none; the inspector finds the
  // same row again by it after a table is drawn anew
  function rowKey(columns, row) {
    const first = (columns || [])[0];
    const value = first && first.key ? dig(row, first.key) : undefined;
    return value === undefined || value === null ? "" : String(value);
  }

  // the kind of each declared column by key, for the inspector (it draws a time, a size, prose as the table does)
  function kindsOf(columns) {
    const out = {};
    (columns || []).forEach((c) => { if (c.key && c.kind) out[c.key] = c.kind; });
    return out;
  }

  // the inspected row belongs to this table: the same area, module and panel (two areas may share a panel id)
  function sameTable(inspected, area, panel) {
    return Boolean(inspected) && inspected.panelId === panel.id
      && inspected.area === (area && area.id) && inspected.module === (area && area.entry ? area.entry.module : "");
  }

  // the title of a card: the text of the row's first column ("" when there is none). The manifest has no
  // "title" key on a column, so the first column is the title (no new key without the owner)
  function cardTitle(columns, row) {
    const first = (columns || [])[0];
    const value = first && first.key ? dig(row, first.key) : undefined;
    return value === undefined || value === null ? "" : String(value);
  }

  // does a row action apply to this row? `when = { column = [values] }` on the action: every named column
  // must hold one of its values, compared as text (case matters). A column the row lacks (or holds null)
  // never matches, so the button is simply not drawn; an action without `when` applies to every row.
  function applies(action, row) {
    const when = action && action.when;
    if (!when) return true;
    return Object.entries(when).every(([column, values]) => {
      const value = dig(row, column);
      return value !== undefined && value !== null && Array.isArray(values) && values.includes(String(value));
    });
  }

  K.rows = { timeText, applies, rowKey, kindsOf, sameTable, cardTitle, stateOf, stateWord, rowState, withStatus, sortRows, viewOf, viewMenu, markRow };
});
