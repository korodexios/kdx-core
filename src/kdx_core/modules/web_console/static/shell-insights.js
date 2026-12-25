// Settings, "Statistics and feedback": the one place where a person turns the counting on, reads what
// it says in sentences, sees the exact text that would leave, and writes an idea to the author. It
// never calls for attention: no bubble, no window, one line in Help that a person can put away for good.
"use strict";

(window.kdxShellParts = window.kdxShellParts || []).push((K) => {
  const { el, t, tf, toast, state } = K;
  const LINE = "insights_line"; // settings: "gone" once a person put the line away
  const LEVELS = [["off", "Off: nothing is counted"], ["basic", "Basic: what is used and how it ends"],
    ["full", "Full: how long it takes, too"], ["debug", "Debug: every step, for one hour, only on this machine"]];
  const PLACES = { author: "The author of this application", own: "My own address" };
  const GROUPS = { use: "What is used", speed: "How long it takes", reliability: "How it ends", security: "Security settings, only yes or no" };
  const code = (value) => el("pre", { class: "block", plain: JSON.stringify(value, null, 2) });
  const fold = (name, title, nodes) => el("details", { class: "fold", "data-fold": name }, [el("summary", { text: title }), ...nodes]);
  const muted = (text) => el("p", { class: "muted", text });

  async function command(words) {
    const [name, sub, ...argv] = words;
    const answer = await K.api("/api/v1/rpc", { method: "POST", body: { command: `${name} ${sub}`, args: { argv } } });
    const result = answer.result || {};
    if (answer.ok === false || result.exit_code) throw new Error(answer.error || result.output || t("The change was not saved."));
  }

  async function change(content, words, after) {
    try { await command(words); if (after) after(); } catch (error) { toast(error.message, true); }
    await renderInsights(content);
  }

  function levelRow(content, view) {
    const select = el("select", { id: "insights-level" }, LEVELS.map(([value, label]) => el("option", { value, text: label })));
    select.value = view.level;
    const sure = el("div", { class: "row" });
    const save = (level) => change(content, level === "off" ? ["insights", "off"] : ["insights", "on", level], () => { state.manifest.counting = level !== "off"; });
    select.addEventListener("change", () => {
      if (select.value !== "off" || !view.rows.length) { save(select.value); return; }
      sure.replaceChildren(el("span", { role: "alert", text: "This also deletes everything that was counted." }),
        el("button", { type: "button", class: "danger", text: "Turn off and delete", onclick: () => save("off") }),
        el("button", { type: "button", class: "plain", text: "Cancel", onclick: () => { select.value = view.level; sure.replaceChildren(); } }));
    });
    return el("div", {}, [el("div", { class: "setting" }, [el("label", { for: "insights-level", text: "Statistics of use" }), select]), sure,
      muted("The numbers are kept on this machine. They hold no names, no paths and nothing that you write.")]);
  }

  function told(view) {
    if (view.level === "off") return [];
    if (!view.rows.length) return [muted("Nothing was counted yet.")];
    const lines = view.sentences.map((item) => el("li", { class: `state-${item.state}` }, [K.icon(item.state === "ok" ? "row-ok" : `state-${item.state}`, 16), el("span", { plain: item.text })]));
    const head = ["Week", "What", "How often", "Usual time (s)", "Longest time (s)"].map((text) => el("th", { text }));
    const cells = (row) => [row.week, [row.text || row.event.replace(/\./g, " "), ...Object.values(row.words)].join(" · "), row.count, row.median ?? "-", row.slowest ?? "-"];
    const rows = [...view.rows].reverse().slice(0, 200).map((row) => el("tr", {}, cells(row).map((value) => el("td", { plain: String(value) }))));
    return [el("ul", { class: "insights-told" }, lines),
      fold("numbers", "All numbers", [el("div", { class: "table-wrap" }, [el("table", {}, [el("thead", {}, [el("tr", {}, head)]), el("tbody", {}, rows)])])])];
  }

  // an <a download>: the record stays with the person, who reads it before giving it to anybody
  async function saveSteps() {
    try {
      const { steps } = await K.api("/api/v1/insights/steps");
      const link = el("a", { download: "debug-record.jsonl", href: URL.createObjectURL(new Blob([steps.map((step) => JSON.stringify(step)).join("\n")], { type: "application/json" })) });
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    } catch (error) { toast(error.message, true); }
  }

  function debugRow(view) {
    if (view.level !== "debug") return [];
    return [el("p", { class: "notice", text: "The debug record may hold what commands were given. It is never sent. Read it before you give it to anybody." }),
      el("button", { type: "button", class: "plain", text: "Save the debug record as a file", onclick: saveSteps })];
  }

  const tick = (content, name, label, checked) => {
    const box = el("input", { id: `insights-${name}`, type: "checkbox" });
    box.checked = checked;
    box.addEventListener("change", () => change(content, ["insights", "share", name, box.checked ? "on" : "off"]));
    return el("label", { class: "inline" }, [box, el("span", { text: label })]);
  };

  function sending(content, view) {
    if (view.level === "off" || !view.places.length) return [];
    const some = view.places.some((place) => place.on);
    const nodes = [el("h2", { text: "Send the numbers" }),
      muted(some ? "Finished weeks are sent once a week." : "Nothing is sent until you choose a place."),
      el("div", { class: "row" }, view.places.map((place) => tick(content, place.id, PLACES[place.id], place.on))),
      ...view.places.map((place) => el("p", { class: "muted", plain: place.address })),
      el("div", { class: "row" }, Object.entries(GROUPS).map(([name, label]) => tick(content, name, label, view.groups[name]))),
      muted("The other side sees the address of your internet connection, as every website does."),
      fold("preview", "Exactly this would be sent", [code(view.preview)])];
    if (view.sent.length) nodes.push(fold("sent", "Everything that was sent", view.sent.map((item) => el("div", {}, [el("p", { class: "muted", plain: `${K.fmtTime(item.at)} · ${item.to}` }), code(item.body)]))));
    return nodes;
  }

  // ---- an idea or a problem in one's own words ----------------------------------------------

  function writing(view) {
    const text = el("textarea", { id: "insights-text", rows: "4", maxlength: "4000" });
    const who = { app: "The author of this application", core: "The author of kdx-core" };
    const to = el("select", { id: "insights-to" }, view.writers.map((item) => el("option", { value: item.id, text: who[item.id] })));
    const kind = el("select", { id: "insights-kind" }, [el("option", { value: "idea", text: "An idea" }), el("option", { value: "problem", text: "A problem" })]);
    const facts = el("input", { id: "insights-facts", type: "checkbox" });
    const out = el("div", { class: "insights-out", role: "status" });
    const said = (send) => ({ text: text.value, to: to.value, kind: kind.value, technical: facts.checked, send });
    const ask = async (send) => {
      try { return await K.api("/api/v1/insights/message", { method: "POST", body: said(send) }); } catch (error) { out.replaceChildren(el("p", { class: "error", plain: error.message })); return null; }
    };
    const show = async () => {
      const made = await ask(false);
      if (!made) return;
      const body = typeof made.body === "string" ? el("pre", { class: "block", plain: made.body }) : code(made.body);
      const go = made.url
        ? [muted("GitHub opens with this text filled in. It is sent only when you confirm it there. It will be public, under your account."),
          el("a", { href: made.url, target: "_blank", rel: "noopener noreferrer", text: "Open GitHub" })]
        : [el("p", { class: "muted", plain: tf("It goes to {address}.", { address: made.to.address }) }), el("button", { type: "button", text: "Send", onclick: deliver })];
      out.replaceChildren(el("h3", { text: "This is what will be sent" }), body, ...go);
    };
    const deliver = async () => {
      const made = await ask(true);
      if (!made) return;
      if (made.sent) text.value = "";
      out.replaceChildren(el("p", made.sent ? { text: "Sent. Thank you." } : { class: "error", text: "The other side did not take it. Try again later." }));
    };
    const form = el("form", {}, [el("h2", { text: "Write an idea or a problem" }),
      el("div", { class: "field" }, [el("label", { for: "insights-text", text: "Your words" }), text]),
      el("div", { class: "row" }, [el("label", { for: "insights-to", text: "To" }), to, el("label", { for: "insights-kind", text: "It is" }), kind,
        el("label", { class: "inline" }, [facts, el("span", { text: "Add the versions of the application and the system" })])]),
      muted("Do not write passwords or names of other people."),
      el("button", { type: "submit", text: "Show what will be sent" }), out]);
    form.addEventListener("submit", (event) => { event.preventDefault(); show(); });
    form.addEventListener("input", () => out.replaceChildren()); // a preview is only true for the text it was made from
    return form;
  }

  async function renderInsights(content) {
    const view = await K.api("/api/v1/insights");
    const open = [...content.querySelectorAll("details[open]")].map((node) => node.dataset.fold);
    const kept = content.querySelector("form"); // half a message is not thrown away by a tick box
    K.keepFocus(content, () => content.replaceChildren(levelRow(content, view), ...told(view), ...debugRow(view), ...sending(content, view),
      kept || writing(view), el("p", { class: "muted", plain: `${t("Same in a terminal:")} kdx insights show | on full | share own on | send "…" | log | off` })));
    content.querySelectorAll("details").forEach((node) => { node.open = open.includes(node.dataset.fold); });
  }

  // ---- the one line in Help ------------------------------------------------------------------

  const available = () => K.can("admin") && Boolean(K.commandEntry("insights show"));
  function helpLine() {
    if (!available() || ((state.prefs || {}).settings || {})[LINE] === "gone") return [];
    const line = el("p", { class: "muted insights-line" }, [el("span", { text: "Something missing, or does not work?" }), " ",
      el("button", { type: "button", class: "plain", text: "Statistics and feedback", onclick: () => K.go("settings", "insights") }), " ",
      el("button", { type: "button", class: "plain", text: "Do not show again", onclick: () => { line.remove(); K.savePrefs({ settings: { [LINE]: "gone" } }).catch((error) => toast(error.message, true)); } })]);
    return [line];
  }

  K.insights = { helpLine, available };
  K.renderers = Object.assign(K.renderers || {}, { insights: renderInsights });
});
