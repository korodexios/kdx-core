// What the console counts while the statistics of use are on (kernel route /api/v1/insights/page):
// a screen that opened, a command that was pressed, a form that was left, a search that found
// nothing. Only names the daemon itself knows leave this page, never what a person wrote, and there
// is no recording of the mouse or the keys. While the statistics are off, nothing here runs.
"use strict";

(window.kdxShellParts = window.kdxShellParts || []).push((K) => {
  const PATH = "/api/v1/insights/page";
  const EVERY_MS = 20000;
  const MAX = 100; // what the daemon takes at once
  const AGAIN_MS = 2000; // the same order so soon after the last one is impatience
  const DOUBLE_MS = 700; // but a double click is a habit
  const ASKED_MS = 1500; // a question is finished when nobody has written for so long
  const on = () => Boolean(K.state.manifest && K.state.manifest.counting);
  const now = () => performance.now();
  const since = (start) => Math.round(now() - start) / 1000;
  let queue = [];
  let forms = [];
  const orders = new Map(); // command -> {at, open}
  const asked = new Map(); // screen -> the timer of its question

  function note(event) {
    if (!on()) return;
    queue.push(event);
    if (queue.length >= MAX) send();
  }

  function send(leaving) {
    forms = forms.filter((form) => {
      if (form.node.isConnected && !leaving) return true;
      if (form.touched && !form.sent) note({ kind: "forms", name: form.name, ended: "left", field: form.field || undefined });
      return false;
    });
    const events = queue.splice(0, MAX);
    if (!on() || !events.length) return;
    const headers = { "Content-Type": "application/json", ...(K.state.token ? { "X-Kdx-Token": K.state.token } : {}) };
    // a lost report is not worth a word: the person is doing something else
    fetch(PATH, { method: "POST", headers, body: JSON.stringify({ events }), keepalive: true, credentials: "same-origin" }).catch(() => {});
  }

  // the console's own areas are counted whole, a module's screen by its name
  const nameOf = (area, panel) => (area.builtin || !area.entry ? area.id : `${area.entry.module}/${panel.id}`);

  // a screen was opened: call the answer once its first content is there
  function screen(area, panel) {
    const start = now();
    let told = false;
    return () => { if (!told && area) note({ kind: "screens", name: nameOf(area, panel), seconds: since(start) }); told = true; };
  }

  // a command was pressed: {answered()} at the first sign of the daemon, {ended(how)} at the end
  function order(name) {
    const last = orders.get(name) || { at: -Infinity, open: 0 };
    const start = now();
    const gap = start - last.at;
    const again = gap > DOUBLE_MS && (last.open > 0 || gap < AGAIN_MS);
    const mine = { at: start, open: last.open + 1 };
    orders.set(name, mine);
    let seconds = null;
    return {
      answered: () => { if (seconds === null) seconds = since(start); },
      ended: (how) => {
        const entry = orders.get(name);
        if (entry) entry.open = Math.max(0, entry.open - 1);
        note({ kind: "clicks", name, seconds: seconds === null ? since(start) : seconds, ended: how, ...(again ? { again: true } : {}) });
      },
    };
  }

  // a form is on the screen; it counts as left when somebody wrote into it and it went unsent
  function form(node, name) {
    const entry = { node, name, touched: false, sent: false, field: "" };
    node.addEventListener("input", () => { entry.touched = true; });
    forms.push(entry);
    return {
      stopped: (field) => { entry.field = field; },
      sent: () => { if (!entry.sent) note({ kind: "forms", name, ended: "done" }); entry.sent = true; },
    };
  }

  // the answer of a search: whether anything was found, once the question is finished
  function search(area, panel, question, found) {
    const name = nameOf(area, panel);
    clearTimeout(asked.get(name));
    if (question) asked.set(name, setTimeout(() => note({ kind: "searches", name, found }), ASKED_MS));
  }

  setInterval(send, EVERY_MS);
  window.addEventListener("pagehide", () => send(true));
  K.seen = { screen, order, form, search };
});
