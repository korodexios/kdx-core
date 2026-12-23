// The panel type "run" (kernel/ui_run.py): work somebody waits for. A sentence, a bar, the steps in
// words, the log folded. Cancelling asks first and says what stays; a failed step stays open with its
// reason and can be tried again from there. A redraw keeps the open log, the question and the outputs.
// Every value from the daemon is written as text, never as HTML.
"use strict";

(window.kdxShellParts = window.kdxShellParts || []).push((K) => {
  const { el, t, tf } = K;
  const roughly = (seconds) => (seconds < 90 ? `${Math.round(seconds)} s` : `${Math.round(seconds / 60)} min`); // a guess has no seconds
  const MOVES = ["running", "waiting"];

  function skeleton(content) {
    const parts = {
      top: el("div"), steps: el("ol", { class: "run-steps" }), log: el("pre", { class: "log" }),
      ask: el("div", { class: "run-ask" }), outputs: el("div", { class: "runs" }), asking: false,
    };
    parts.fold = el("details", { class: "fold", "data-fold": "log" }, [el("summary", { text: "Log" }), parts.log]);
    content.replaceChildren(el("div", { class: "run-panel" }, [parts.top, parts.steps, parts.ask, parts.fold, parts.outputs]));
    content.runParts = parts;
    return parts;
  }

  function top(data) {
    const word = data.state || "running";
    const nodes = [el("p", { class: `big-sentence state-${word}`, role: "status" }, [K.icon(word === "ok" || word === "done" ? `row-${word}` : `state-${word}`, 22), el("span", { plain: data.sentence || "-" })])];
    if (data.total > 0) {
      const done = Math.min(100, (Number(data.done) / Number(data.total)) * 100);
      const fill = el("i", { class: `state-${word}` });
      fill.style.width = `${done}%`;
      nodes.push(el("div", { class: "run-bar", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": String(Math.round(done)), "aria-label": "How far it is" }, [fill]));
    }
    if (data.left !== undefined) nodes.push(el("p", { class: "muted", plain: tf("About {time} left", { time: roughly(data.left) }) }));
    return nodes;
  }

  function stepNode(item, retry) {
    const word = item.state ? K.rows.stateWord(item.state) : el("small", { class: "state-word", text: "Not yet" });
    return el("li", { class: item.state ? `state-${item.state}` : "later", "data-step": item.id }, [
      el("div", { class: "run-line" }, [word, el("span", { plain: item.label }), item.note ? el("small", { class: "muted", plain: item.note }) : null].filter(Boolean)),
      item.reason ? el("pre", { class: "block", plain: item.reason }) : null,
      item.state === "error" && retry ? el("button", { type: "button", text: "Try again from here", onclick: () => retry(item) }) : null,
    ].filter(Boolean));
  }

  const filled = (button, data, step) => Object.fromEntries(Object.entries(button.args || {}).map(([name, value]) =>
    [name, typeof value === "string" ? value.replaceAll("{id}", data.id || "").replaceAll("{step}", step || "") : value]));

  // Cancel, and once it is pressed the question in its place: what stays, and the two answers
  function drawAsk(parts, panel, data) {
    if (!panel.cancel || !MOVES.includes(data.state) || !K.can((K.commandEntry(panel.cancel.command) || {}).role)) { parts.ask.replaceChildren(); parts.asking = false; return; }
    const open = (yes) => { parts.asking = yes; drawAsk(parts, panel, data); parts.ask.querySelector("button").focus(); };
    if (!parts.asking) {
      parts.ask.replaceChildren(el("button", { type: "button", class: "danger", text: "Cancel this work", onclick: () => open(true) }));
      return;
    }
    parts.ask.replaceChildren(el("p", { role: "alert" }, [el("b", { text: "Really cancel?" }), ...(data.keeps ? [" ", el("span", { plain: data.keeps })] : [])]),
      el("button", { type: "button", text: "Keep it running", onclick: () => open(false) }),
      el("button", { type: "button", class: "danger", text: "Yes, cancel", onclick: () => { parts.asking = false; parts.ask.replaceChildren(); K.runCommand(parts.outputs, panel.cancel.command, filled(panel.cancel, data)); } }));
  }

  async function renderRun(content, panel) {
    const data = K.dig(await K.api(panel.source), panel.path) || {};
    const parts = content.runParts && content.runParts.top.isConnected ? content.runParts : skeleton(content);
    const retry = panel.retry && K.can((K.commandEntry(panel.retry.command) || {}).role)
      ? (item) => K.runCommand(parts.outputs, panel.retry.command, filled(panel.retry, data, item.id)) : null;
    parts.top.replaceChildren(...top(data));
    parts.steps.replaceChildren(...(data.steps || []).map((item) => stepNode(item, retry)));
    parts.fold.hidden = !data.log;
    const atEnd = parts.log.scrollTop + parts.log.clientHeight >= parts.log.scrollHeight - 8;
    parts.log.textContent = data.log || "";
    if (atEnd) parts.log.scrollTop = parts.log.scrollHeight; // follows the end, unless somebody scrolled up
    if (!parts.asking || !MOVES.includes(data.state)) drawAsk(parts, panel, data); // a question is not redrawn under the finger
  }

  K.renderers = Object.assign(K.renderers || {}, { run: renderRun });
});
