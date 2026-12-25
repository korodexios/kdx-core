// The panel type "reader" (kernel/ui_reader.py): a list beside the whole text, for what a person
// reads and answers. The open item is part of the address (#/<area>/<panel>/<item>), so a link and the
// browser's Back work; J and K move in the list. An answer asks in the bar under the text, never over
// it, and says in words what happened. The list is read again after every answer and every refresh, and
// the open text, the filter, a question being asked and a form in use all stay.
// Every value from the daemon is written as text or drawn by markdown.js, never as HTML.
"use strict";

(window.kdxShellParts = window.kdxShellParts || []).push((K) => {
  const { el, t, tf, api, dig, fmt } = K;
  const NARROW = 700; // the room of the screen itself, as in reader.css
  const PAGE = 200; // rows drawn at once
  const FILTER_FROM = 6; // a shorter list is read faster than filtered
  const shown = new Set(); // the readers on the page
  const last = new Map(); // "<area>/<panel>" -> the item open last, for the way back from another area

  const word = (value) => (value === null || value === undefined ? "" : fmt(value));
  const flat = (text) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
  const alive = () => { shown.forEach((reader) => { if (!reader.root.isConnected) shown.delete(reader); }); return [...shown]; };

  // ---- the address -------------------------------------------------------------------------

  const baseOf = (reader) => `#/${encodeURIComponent(reader.area.id)}/${encodeURIComponent(reader.panel.id)}`;
  const inAddress = (reader) => location.hash === baseOf(reader) || location.hash.startsWith(`${baseOf(reader)}/`);

  function keyInAddress(reader) {
    if (!inAddress(reader)) return "";
    try { return decodeURIComponent(location.hash.slice(baseOf(reader).length + 1)); } catch (error) { return ""; }
  }

  function writeAddress(reader, key, push) {
    const route = baseOf(reader) + (key ? `/${encodeURIComponent(key)}` : "");
    if (!inAddress(reader) || location.hash === route) return; // docked, or in the other pane: the address is not its
    const url = location.pathname + location.search + route;
    if (push) history.pushState({ kdxItem: true }, "", url); else history.replaceState(history.state, "", url);
  }

  // ---- the parts ---------------------------------------------------------------------------

  const column = (reader, row, name) => dig(row, reader.panel.item[name]);
  const keyOf = (reader, row) => word(column(reader, row, "key"));
  const titleOf = (reader, row) => word(column(reader, row, "title")) || keyOf(reader, row);
  const stateOf = (reader, row) => K.rows.stateOf(column(reader, row, "state"), reader.panel.item.states, reader.panel.item.ranges);
  const stateNode = (state) => el("span", { class: `reader-state state-${state}` }, [K.rows.stateWord(state)]);
  const timeOf = (reader, row) => { const at = column(reader, row, "at"); return word(at) ? K.fmtTime(at) : ""; };
  const inPages = (reader) => reader.panel.type === "pages"; // pages under pages (shell-pages.js)
  const isSearch = (reader) => reader.panel.type === "search"; // its list answers a question (shell-search.js)
  const isNarrow = (reader) => reader.root.clientWidth <= NARROW;
  // a search opens a page by its address before anything was asked
  const find = (reader, key) => reader.rows.find((row) => keyOf(reader, row) === key) || (isSearch(reader) && key ? { [reader.panel.item.key]: key } : undefined);

  function skeleton(content, panel, area) {
    const filter = el("input", { type: "search", placeholder: t("Filter the list"), "aria-label": t("Filter the list") });
    const count = el("small", { role: "status" });
    const top = el("div", { class: "reader-find", hidden: true }, [filter, count]);
    const list = el("ul", { class: "reader-list" });
    const problem = el("div");
    const page = el("article", { class: "reader-page" });
    const scroll = el("div", { class: "reader-scroll" }, [page]);
    const answers = el("div", { class: "reader-answers" });
    const form = el("div", { class: "reader-form" });
    const runs = el("div");
    const output = el("details", { class: "reader-output", hidden: true }, [el("summary", { text: "What the command said" }), runs]);
    const bar = el("div", { class: "reader-bar", role: "group", "aria-label": t("Your answer"), hidden: true }, [answers, form, output]);
    const body = el("div", { class: "reader-body", "data-view": "list" }, [
      el("div", { class: "reader-side" }, [problem, top, list]), el("div", { class: "reader-main" }, [scroll, bar])]);
    const reader = { panel, area, content, root: el("div", { class: "reader" }, [body]), body, filter, count, top, list, problem, page, scroll, answers, form, runs, output, bar,
      rows: [], key: "", limit: PAGE, text: "", offers: "", at: 0, busy: false, asking: false, turn: 0 };
    if (isSearch(reader)) K.search.field(reader, () => { reader.limit = PAGE; askAgain(reader); });
    else filter.addEventListener("input", () => { reader.limit = PAGE; drawList(reader); });
    content.replaceChildren(reader.root);
    content.reader = reader;
    shown.add(reader);
    return reader;
  }

  // ---- the list ----------------------------------------------------------------------------

  function filtered(reader) {
    const wanted = flat(reader.filter.value.trim());
    if (!wanted || isSearch(reader)) return reader.rows;
    return reader.rows.filter((row) => flat(["title", "note", "by", "state"].map((name) => word(column(reader, row, name))).join("\n")).includes(wanted));
  }

  function rowNode(reader, row) {
    const key = keyOf(reader, row);
    const state = stateOf(reader, row);
    const about = [word(column(reader, row, "by")), timeOf(reader, row)].filter(Boolean).join(" · ");
    const note = word(column(reader, row, "note"));
    const button = el("button", { type: "button", class: "reader-row", "aria-current": key === reader.key ? "true" : null, onclick: () => open(reader, key, { push: true, focus: true }) }, [
      el("b", {}, seen(reader, titleOf(reader, row))), about ? el("small", { plain: about }) : null, note ? el("small", { class: "reader-note" }, seen(reader, note)) : null,
      state ? stateNode(state) : null].filter(Boolean));
    if (!inPages(reader) || reader.filter.value.trim()) return el("li", { "data-row-key": key }, [button]);
    const line = el("li", { "data-row-key": key, class: "reader-page-row" }, [K.pages.branchNode(reader, key, titleOf(reader, row), () => drawList(reader)), button]);
    line.style.paddingLeft = `${K.pages.indent(reader, key) * 16}px`;
    return line;
  }

  const seen = (reader, text) => (isSearch(reader) ? K.search.marked(text, K.search.questionOf(reader)) : [text]);

  function drawList(reader) {
    const filtering = Boolean(reader.filter.value.trim());
    const rows = inPages(reader) && !filtering ? K.pages.visible(reader, (row) => keyOf(reader, row)) : filtered(reader);
    const at = rows.findIndex((row) => keyOf(reader, row) === reader.key);
    if (at >= reader.limit) reader.limit = at + PAGE;
    reader.top.hidden = !isSearch(reader) && !filtering && reader.rows.length < FILTER_FROM;
    reader.count.textContent = filtering && !isSearch(reader) ? tf("{shown} of {count}", { shown: rows.length, count: reader.rows.length }) : "";
    const nodes = rows.slice(0, reader.limit).map((row) => rowNode(reader, row));
    if (rows.length > reader.limit) nodes.push(el("li", {}, [el("button", { type: "button", class: "reader-row", text: "Show more", onclick: () => { reader.limit += PAGE; drawList(reader); } })]));
    if (!rows.length) nodes.push(el("li", {}, [el("p", { class: "reader-empty", plain: filtering ? t("Nothing in the list matches.") : (reader.panel.empty || t("Nothing to show.")) })]));
    const scrolled = reader.list.scrollTop;
    K.keepFocus(reader.list, () => reader.list.replaceChildren(...nodes));
    reader.list.scrollTop = scrolled;
  }

  function mark(reader) {
    reader.list.querySelectorAll("li[data-row-key]").forEach((node) => {
      const button = node.querySelector(".reader-row");
      if (node.dataset.rowKey !== reader.key) { button.removeAttribute("aria-current"); return; }
      button.setAttribute("aria-current", "true");
      button.scrollIntoView({ block: "nearest" });
    });
  }

  // ---- the text ----------------------------------------------------------------------------

  const backButton = (reader) => el("button", { type: "button", class: "rd-btn reader-back", onclick: () => toList(reader) }, [el("span", { plain: `‹ ${t("Back to the list")}` })]);

  function note(reader, text) {
    reader.page.replaceChildren(backButton(reader), el("p", { class: "muted", plain: text }));
    reader.bar.hidden = true;
  }

  function toList(reader) {
    const key = reader.key;
    if (history.state && history.state.kdxItem && keyInAddress(reader)) { history.back(); return; } // follow() does the rest
    showList(reader, key);
    writeAddress(reader, "", false);
  }

  function showList(reader, key) {
    reader.body.dataset.view = "list";
    const row = [...reader.list.children].find((node) => node.dataset.rowKey === key);
    if (row && isNarrow(reader)) row.querySelector(".reader-row").focus();
  }

  function head(reader, row, named) {
    const state = stateOf(reader, row);
    const about = [word(column(reader, row, "by")), timeOf(reader, row)].filter(Boolean).join(" · ");
    const path = inPages(reader) ? K.pages.pathNode(reader, keyOf(reader, row), (item) => titleOf(reader, item), (key) => open(reader, key, { push: true, focus: true })) : null;
    return [backButton(reader), ...(path ? [path] : []), el("h2", { tabindex: "-1", plain: named || titleOf(reader, row) }),
      el("p", { class: "reader-about" }, [about ? el("span", { plain: about }) : null, state ? stateNode(state) : null].filter(Boolean))];
  }

  // the text of the detail route: the text itself, or { text, kind, warning } (ui_reader.document)
  async function readText(reader, row) {
    const found = dig(await api(K.fillRow(reader.panel.detail.source, row, true)), reader.panel.detail.path);
    const answer = found !== null && typeof found === "object" ? found : { text: found };
    return { text: word(answer.text), kind: answer.kind || reader.panel.detail.kind, warning: word(answer.warning), title: word(answer.title), links: answer.links || null };
  }

  function textNodes(answer, title) {
    const body = el("div", { class: answer.kind === "markdown" ? "md" : "md md-plain" });
    if (!answer.text.trim()) body.append(el("p", { class: "muted", text: "Nothing to show." }));
    else body.append(answer.kind === "markdown" ? window.kdxMarkdown.draw(answer.text, title, answer.links) : answer.text);
    return [answer.warning ? el("p", { class: "reader-warning" }, [el("b", { plain: `${t("Warning")}. ` }), el("span", { plain: answer.warning })]) : null, body].filter(Boolean);
  }

  // a handbook goes on from the end of a page: the ones before and after it in reading order
  function steps(reader, row) {
    if (!inPages(reader)) return [];
    const node = K.pages.stepsNode(reader, keyOf(reader, row), (item) => titleOf(reader, item), (item) => keyOf(reader, item), (key) => open(reader, key, { push: true, focus: true }));
    return node ? [node] : [];
  }
  const around = (reader, row) => (inPages(reader) ? [...K.pages.above(reader, keyOf(reader, row)).map((page) => page.row), ...K.pages.neighbours(reader, keyOf(reader, row))].map((item) => (item ? titleOf(reader, item) : "")) : []);

  // reads the open item; *fresh* starts at its top, else what a person sees changes only when the text did
  async function show(reader, fresh) {
    const turn = reader.turn += 1;
    const row = find(reader, reader.key);
    if (!row) return;
    if (fresh) { reader.text = ""; reader.page.replaceChildren(...head(reader, row), el("p", { class: "muted", text: "Loading…" })); reader.scroll.scrollTop = 0; }
    let nodes;
    let answer;
    let read;
    try {
      answer = await readText(reader, row);
      read = JSON.stringify([row, answer, around(reader, row)]);
      if (read === reader.text) return;
      nodes = [...textNodes(answer, answer.title || titleOf(reader, row)), ...steps(reader, row)];
    } catch (error) {
      if (error instanceof K.AuthError) { K.showGate(error.message); return; }
      if (!fresh && reader.text) return; // the text on screen is still right; the next refresh tries again
      nodes = [K.problem(error, () => show(reader, true))];
    }
    if (turn !== reader.turn) return; // another item was opened meanwhile
    reader.text = read || "";
    const focused = document.activeElement && document.activeElement.parentNode === reader.page && document.activeElement.tagName === "H2";
    const scrolled = reader.scroll.scrollTop;
    reader.page.replaceChildren(...head(reader, row, answer && answer.title), ...nodes);
    reader.scroll.scrollTop = scrolled;
    if (focused) reader.page.querySelector("h2").focus({ preventScroll: true });
  }

  function open(reader, key, { push = false, focus = false } = {}) {
    if (reader.busy) return; // an answer is on its way: its result belongs to the open item
    const row = find(reader, key);
    const same = key === reader.key && reader.text;
    reader.key = key;
    reader.body.dataset.view = "item";
    last.set(`${reader.area.id}/${reader.panel.id}`, key);
    writeAddress(reader, key, push);
    if (row && inPages(reader) && K.pages.reveal(reader, key)) drawList(reader);
    mark(reader);
    if (!row) { note(reader, t("This item is no longer in the list.")); return; }
    reader.at = reader.rows.indexOf(row);
    if (!same) { reader.asking = false; reader.form.replaceChildren(); reader.output.hidden = true; drawBar(reader, row); show(reader, true); }
    if (focus && isNarrow(reader)) reader.page.querySelector("h2").focus({ preventScroll: true });
  }

  function step(reader, by) {
    const rows = filtered(reader);
    if (!rows.length) return;
    const at = rows.findIndex((row) => keyOf(reader, row) === reader.key);
    const next = rows[at < 0 ? 0 : Math.max(0, Math.min(rows.length - 1, at + by))];
    const inList = reader.list.contains(document.activeElement);
    if (rows.indexOf(next) >= reader.limit) { reader.limit += PAGE; drawList(reader); }
    open(reader, keyOf(reader, next));
    const button = reader.list.querySelector('[aria-current="true"]');
    if (inList && button) button.focus();
  }

  // ---- the answers -------------------------------------------------------------------------

  const button = (label, kind, onclick) => el("button", { type: "button", class: `rd-btn ${kind}`, plain: label, onclick });
  const said = (text, failed) => el("p", { class: `reader-said${failed ? " failed" : ""}`, role: "status", plain: text });

  function offered(reader, row) {
    return (reader.panel.actions || []).filter((action) => K.rows.applies(action, row));
  }

  // what the bar shows for this row: it is drawn again only when that changed, so a focused button stays
  const barOf = (reader, row) => offered(reader, row).map((action) => action.id).join(" ");

  // one coloured button: the first answer that is not dangerous; a dangerous one stands apart
  function drawBar(reader, row, message) {
    const all = offered(reader, row);
    reader.offers = barOf(reader, row);
    const main = all.find((action) => !action.danger);
    const node = (action) => {
      const command = K.commandEntry(action.command);
      const made = button(action.label, action === main ? "rd-go" : action.danger ? "rd-no rd-apart" : "", () => ask(reader, row, action));
      made.disabled = !command || !command.remote || !K.can(command.role);
      made.dataset.action = action.id;
      return made;
    };
    const danger = all.filter((action) => action.danger).map(node);
    const others = all.filter((action) => !action.danger && action !== main).map(node);
    reader.answers.replaceChildren(...danger, ...(message ? [message] : []), ...others, ...(main ? [node(main)] : []));
    reader.bar.hidden = !all.length && !message;
  }

  function ask(reader, row, action) {
    reader.output.hidden = true;
    if (action.form) { openForm(reader, row, action); return; }
    if (!action.confirm && !action.danger) { answer(reader, row, action); return; }
    reader.asking = true;
    const keep = button(t("Not now"), "", () => { reader.asking = false; drawBar(reader, row); focusOn(reader, action.id); });
    const yes = button(action.label, action.danger ? "rd-no" : "rd-go", () => answer(reader, row, action));
    reader.answers.replaceChildren(said(action.ask || tf("{action}: are you sure?", { action: action.label })), keep, yes);
    keep.focus(); // a double click on the first button must not answer the question
  }

  const focusOn = (reader, id) => { const node = [...reader.answers.children].find((item) => item.dataset.action === id); if (node) node.focus(); };

  const argsOf = (action, row) => Object.fromEntries(Object.entries(action.args || {}).map(([name, value]) => [name, typeof value === "string" ? K.fillRow(value, row, false) : value]));

  // the command's own last words: a refusal says why
  function reasonIn(text) {
    const lines = text.split("\n").map((line) => line.trim()).filter(Boolean);
    const marked = lines.filter((line) => line.startsWith("[!]")).map((line) => line.slice(3).trim());
    return (marked.length ? marked.slice(0, 2) : lines.slice(-3)).join(" ").slice(0, 400);
  }

  // `done` is one sentence, or one for each result by its name; a result without a sentence is named
  function doneWords(action, outcome) {
    if (typeof action.done === "string" && action.done) return action.done;
    const own = (action.done || {})[outcome || "SUCCESS"];
    return own || tf("Done: {action}", { action: action.label }) + (outcome ? ` (${outcome})` : "");
  }

  async function answer(reader, row, action) {
    if (reader.busy) return;
    reader.busy = true;
    reader.answers.replaceChildren(said(tf("{action}: running", { action: action.label })));
    reader.runs.replaceChildren();
    await K.runCommand(reader.runs, action.command, argsOf(action, row));
    reader.busy = false;
    reader.asking = false;
    const card = reader.runs.firstElementChild;
    const failed = !card || card.classList.contains("failed");
    reader.output.hidden = !card;
    reader.output.open = false;
    const words = failed ? `${t("Not done.")} ${card ? reasonIn(card.output.textContent) : ""}` : doneWords(action, card.dataset.outcome);
    await after(reader, said(words, failed));
  }

  // the command may have changed the item, taken it off the list, or found it changed by someone else
  async function after(reader, message) {
    try { await readList(reader); } catch (error) { if (error instanceof K.AuthError) { K.showGate(error.message); return; } }
    if (!reader.root.isConnected) return;
    const row = find(reader, reader.key);
    if (row) { drawBar(reader, row, message); show(reader, false); return; }
    const next = reader.rows[Math.min(reader.at, reader.rows.length - 1)];
    const go = next ? [button(t("Next"), "rd-go", () => open(reader, keyOf(reader, next), { focus: true }))] : [];
    if (message) reader.answers.replaceChildren(message, ...go);
    reader.bar.hidden = !message;
    if (go.length && message) go[0].focus();
  }

  function openForm(reader, row, action) {
    const command = K.commandEntry(action.command);
    const secret = (dest) => Boolean(command && command.args.some((arg) => arg.dest === dest && arg.secret === true));
    const plan = K.rowForm.plan(action, row, [{ key: reader.panel.item.title }], secret);
    const close = () => { reader.asking = false; reader.form.replaceChildren(); drawBar(reader, row); focusOn(reader, action.id); };
    reader.asking = true;
    reader.answers.replaceChildren();
    K.renderForm(reader.form, { id: `${reader.panel.id}-${action.id}`, command: action.command, args: {}, fields: action.fields || {} }, reader.area,
      { plan, close, confirm: Boolean(action.confirm || action.danger), after: () => after(reader, null) });
  }

  // ---- reading again, the address, the keys -------------------------------------------------

  async function readList(reader) {
    const found = dig(await api(isSearch(reader) ? K.search.sourceOf(reader) : reader.panel.source), reader.panel.path);
    reader.rows = (Array.isArray(found) ? found : []).filter((row) => row !== null && typeof row === "object" && keyOf(reader, row));
    if (inPages(reader)) K.pages.settle(reader, (row) => keyOf(reader, row), (row) => word(dig(row, reader.panel.item.parent)));
    reader.problem.replaceChildren();
    if (isSearch(reader)) K.seen.search(reader.area, reader.panel, K.search.questionOf(reader), reader.rows.length > 0);
    drawList(reader);
  }

  // the person wrote another question: only the last one draws, and the open page stays
  async function askAgain(reader) {
    const question = K.search.questionOf(reader);
    try { await readList(reader); } catch (error) {
      if (error instanceof K.AuthError) { K.showGate(error.message); return; }
      reader.problem.replaceChildren(K.problem(error, () => askAgain(reader)));
      return;
    }
    if (question !== K.search.questionOf(reader)) await askAgain(reader);
  }

  async function renderReader(content, panel, area) {
    const kept = content.reader && content.reader.root.parentNode === content ? content.reader : null;
    const reader = kept || skeleton(content, panel, area);
    if (reader.busy) return;
    try { await readList(reader); } catch (error) {
      if (!kept || error instanceof K.AuthError) { delete content.reader; throw error; } // the card says it and offers to try again
      reader.problem.replaceChildren(K.problem(error, () => renderReader(content, panel, area)));
      return;
    }
    if (!kept) { start(reader); return; }
    const row = find(reader, reader.key);
    if (row) { if (!reader.asking && reader.output.hidden && barOf(reader, row) !== reader.offers) drawBar(reader, row); show(reader, false); }
    else if (!reader.key) start(reader);
  }

  // the item in the address, else the one open last, else (with room for both) the first
  function start(reader) {
    const wanted = keyInAddress(reader);
    const before = last.get(`${reader.area.id}/${reader.panel.id}`);
    const first = reader.rows[0] && keyOf(reader, reader.rows[0]);
    if (wanted) open(reader, wanted);
    else if (!isNarrow(reader) && first && !isSearch(reader)) open(reader, find(reader, before) ? before : first);
    else if (!reader.key) note(reader, reader.rows.length ? t("Pick something in the list.") : "");
    if (!wanted && isNarrow(reader)) reader.body.dataset.view = "list";
  }

  // Back and Forward, or an address typed by hand
  function follow(reader) {
    const key = keyInAddress(reader);
    if (key && key !== reader.key) open(reader, key, { focus: true });
    else if (key) reader.body.dataset.view = "item";
    else showList(reader, reader.key);
  }
  window.addEventListener("hashchange", () => alive().filter(inAddress).forEach(follow));

  window.addEventListener("keydown", (event) => {
    const by = { j: 1, k: -1 }[event.key];
    if (!by || event.ctrlKey || event.metaKey || event.altKey || event.defaultPrevented) return;
    const target = event.target instanceof Element ? event.target : document.body;
    if (target.closest("input, textarea, select, [contenteditable], [role=dialog]")) return;
    const readers = alive().filter((reader) => reader.root.clientWidth);
    const reader = readers.find((item) => item.root.contains(target)) || readers.find(inAddress);
    if (reader && !reader.asking) { event.preventDefault(); step(reader, by); }
  });

  // shell.js asks: this screen is on the page and follows the address by itself
  K.followsAddress = (panel) => ["reader", "pages", "search"].includes(panel.type) && alive().some((reader) => reader.panel === panel && inAddress(reader));
  K.renderers = Object.assign(K.renderers || {}, { reader: renderReader, pages: renderReader, search: renderReader });
});
