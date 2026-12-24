// Technical fields and forms opened from a row.
// Hashes, ETags, revisions and ids are out of the way: in a detail, a key/value panel or the
// inspector they sit in a closed "Technical details" fold. A field is technical when its name matches
// the core's patterns (sent in the manifest as technical_fields.patterns, never copied here) or the
// panel's own `technical` list, or when its value looks like a hash (hex or base64, 32+ characters).
// A name the panel lists in `show`, or an admin chose to show to everyone (core.ui.show_fields,
// entries "area/panel:field"), stays visible: show always wins over every guess. A person can also
// keep everything open for themselves (Settings -> Look, settings.technical = "shown").
// Nothing is lost: the fold is a native <details> (keyboard and screen reader), every value in it
// can be selected or copied. A form opened from a table row fills each argument that comes from a
// {column}; those fields move under the form's own fold, so a person fills only what is left.
// Everything is written with textContent, never as HTML.
"use strict";

(window.kdxShellParts = window.kdxShellParts || []).push((K) => {
  const { el, t, tf, state } = K;

  const HEX = /^[0-9a-fA-F]{32,}$/;
  const BASE64 = /^[A-Za-z0-9+/_.=-]{32,}$/;
  const SECRET_NAME = /(^|[._-])(token|password|passwd|passphrase|secret|credentials?|key)([._-]|$)/i; // never filled from a row, whatever the catalogue says
  const ENTRY = /^[A-Za-z0-9_.-]{1,64}\/[A-Za-z0-9_.-]{1,64}:[A-Za-z0-9_.-]{1,64}$/;
  const SHOW_KEY = "core.ui.show_fields";
  const globs = new Map();

  // a name pattern with * and ? (the fnmatch of the manifest), case does not matter
  function glob(pattern) {
    if (!globs.has(pattern)) {
      const source = pattern.replace(/[.+^${}()|[\]\\]/g, "\\$&").replace(/\*/g, ".*").replace(/\?/g, ".");
      globs.set(pattern, new RegExp(`^${source}$`, "i"));
    }
    return globs.get(pattern);
  }

  // what a person reads for a field: the column label when the table names the key, else the key itself
  // a declared column label is already in the person's language; a raw key is looked up in the module's words
  const labelOf = (ctx, name) => (ctx && ctx.labels && ctx.labels[name]) || K.tm(ctx && ctx.area && ctx.area.entry, name);
  const labelsOf = (columns) => Object.fromEntries((columns || []).filter((c) => c.key && c.label).map((c) => [c.key, c.label]));

  const matches = (list, name) => (list || []).some((pattern) => glob(String(pattern)).test(name));
  const declared = () => (state.manifest && state.manifest.technical_fields) || { patterns: [], show: [] };
  const always = () => ((state.prefs && state.prefs.settings) || {}).technical === "shown";
  const entryOf = (ctx, name) => (ctx.area && ctx.panel && ctx.panel.id ? `${ctx.area.id}/${ctx.panel.id}:${name}` : "");

  // A value that looks like a hash. An ETag is read without its W/ and quotes. Then: hex of 32+ characters; or
  // 32+ base64/base64url characters (letters, digits, + / _ = . -) with a digit, a lower and an upper case letter
  // and no word in it: split at - _ / . no piece may be four or more plain letters, so a slug, a path, a domain
  // or a file name stays in view. No space, @ or : is allowed, so sentences, addresses and URLs never match.
  function looksHashed(value) {
    if (typeof value !== "string") return false;
    const text = value.replace(/^W\//, "").replace(/^"(.*)"$/, "$1");
    if (HEX.test(text)) return true;
    if (!BASE64.test(text) || !/\d/.test(text) || !/[a-z]/.test(text) || !/[A-Z]/.test(text)) return false;
    return !text.split(/[-_/.]+/).some((piece) => /^[A-Za-z]{4,}$/.test(piece));
  }

  const isShown = (ctx, name) => matches(ctx.show, name) || (declared().show || []).includes(entryOf(ctx, name));
  const isTechnical = (ctx, name, value) => matches(ctx.technical, name) || matches(declared().patterns, name) || looksHashed(value);

  // [key, value] pairs into what stays in view and what folds away
  function split(pairs, ctx) {
    const shown = [];
    const folded = [];
    pairs.forEach((pair) => {
      const [name, value] = pair;
      const fold = !always() && !isShown(ctx, name) && isTechnical(ctx, name, value);
      (fold ? folded : shown).push(pair);
    });
    return { shown, folded };
  }

  function copy(text, node) {
    const done = () => K.toast(t("Copied"));
    const select = () => {
      const range = document.createRange();
      range.selectNodeContents(node);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      try { if (document.execCommand("copy")) done(); } catch (error) { /* the text stays selected for ctrl+c */ }
    };
    if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(done, select); else select();
  }

  // the saved list is read fresh, so two admins do not overwrite each other's choice
  async function showToEveryone(ctx, name, redraw) {
    const entry = entryOf(ctx, name);
    let list = declared().show || [];
    try {
      const answer = await K.api(`/api/v1/ui/config/schema?group=${SHOW_KEY}`);
      const row = (answer.keys || []).find((item) => item.key === SHOW_KEY);
      if (row && Array.isArray(row.value)) list = row.value;
    } catch (error) { if (error instanceof K.AuthError) throw error; }
    const next = list.includes(entry) ? list : [...list, entry];
    const { ok, payload } = await K.call("/api/v1/ui/config/edit", { method: "POST", body: { set: { [SHOW_KEY]: next } } });
    if (!ok) { K.toast([payload.error, payload.hint].filter(Boolean).join(" - "), true); return; }
    if (state.manifest && state.manifest.technical_fields) state.manifest.technical_fields.show = next;
    K.toast(t("Shown to everyone"));
    redraw();
  }

  function foldedField(name, value, kinds, ctx, redraw) {
    const shown = K.valueNode(value, (kinds || {})[name]);
    const holder = el("code", { class: "tech-value" }, [shown]);
    const tools = [el("button", { type: "button", class: "plain small", text: "Copy", "aria-label": tf("Copy {field}", { field: name }),
      onclick: () => copy(typeof value === "object" && value !== null ? JSON.stringify(value) : String(value), holder) })];
    if (K.can("admin") && ENTRY.test(entryOf(ctx, name))) {
      tools.push(el("button", { type: "button", class: "plain small", text: "Show to everyone", "aria-label": tf("Show {field} to everyone", { field: name }),
        onclick: () => showToEveryone(ctx, name, redraw).catch((error) => K.toast(error.message, true)) }));
    }
    return [el("dt", { plain: labelOf(ctx, name) }), el("dd", {}, [holder, el("div", { class: "tech-tools" }, tools)])];
  }

  // pairs drawn by `make` (the shell's key/value list); what folds goes in a closed details beneath
  function view(pairs, kinds, ctx, make) {
    const wrap = el("div", { class: "kv-wrap" });
    let open = false;
    const draw = () => {
      const { shown, folded } = split(pairs, ctx);
      const parts = [make(shown)];
      if (folded.length) {
        const list = el("dl", { class: "kv" });
        folded.forEach(([name, value]) => list.append(...foldedField(name, value, kinds, ctx, draw)));
        const fold = el("details", { class: "technical" }, [el("summary", { plain: tf("Technical details ({count})", { count: folded.length }) }), list]);
        fold.open = open;
        fold.addEventListener("toggle", () => { open = fold.open; });
        parts.push(fold);
      }
      wrap.replaceChildren(...parts);
    };
    draw();
    return wrap;
  }

  // ---- forms opened from a row -------------------------------------------------------------

  const PLACEHOLDER = /\{([^{}]+)\}/g;

  // what a row action's arguments become in its form: values to fill, which of them go under the
  // fold (those that come from a {column} of this row), and the form's title (the row's first column)
  function plan(action, row, columns, isSecret) {
    const values = {};
    const hidden = new Set();
    Object.entries(action.args || {}).forEach(([dest, template]) => {
      if (typeof template !== "string") { values[dest] = template; return; }
      const names = [...template.matchAll(PLACEHOLDER)].map((match) => match[1]);
      if (!names.length) { values[dest] = template; return; }
      if (isSecret(dest) || SECRET_NAME.test(dest)) return; // a secret is never filled from a row
      const lacking = names.some((name) => { const found = K.dig(row, name); return (found === null || found === undefined) && !(name === "node" && K.nodeId()); });
      if (lacking) return; // the row does not have it: the field stays visible and empty
      values[dest] = K.fillRow(template, row, false);
      hidden.add(dest);
    });
    const first = columns && columns[0] && columns[0].key ? K.dig(row, columns[0].key) : undefined;
    const label = first === null || first === undefined || first === "" ? action.label : tf("{action}: {row}", { action: action.label, row: first });
    return { values, hidden, title: label };
  }

  // does this argument sit under the form's fold? Hidden by the panel, filled from the row, or the
  // --json switch (as_json), which people rarely want unless the panel says hidden = false
  function folded(dest, spec, filled) {
    const own = spec || {};
    return Boolean(filled) || own.hidden === true || (dest === "as_json" && own.hidden !== false);
  }

  // the words for a form field: its argument name ("note_text" -> "Note text"), in the module's words, then the
  // console's; the flag stays in "Same in a terminal" only
  function fieldWords(entry, dest) {
    if (dest === "as_json") return K.tm(entry, "JSON output"); // the --json switch
    const plain = String(dest).replace(/^-+/, "").replace(/[_-]+/g, " ").trim();
    return K.tm(entry, plain.charAt(0).toUpperCase() + plain.slice(1));
  }

  // the longest password the server takes (kernel/passwords.py MAX_LENGTH, pinned by a test)
  const PASSWORD_MAX = 1024;

  // the form's own fold: the fields that were filled from the row or are not for most people
  // *filled* is how many of *nodes* the row filled; the note says only what is true of them all
  function formFold(nodes, filled) {
    if (!nodes.length) return null;
    const note = filled === 0 ? "Arguments most people leave alone."
      : filled >= nodes.length ? "Filled in from the row."
        : "Filled in from the row, or arguments most people leave alone.";
    return el("details", { class: "technical" }, [el("summary", { plain: tf("Technical details ({count})", { count: nodes.length }) }),
      el("p", { class: "muted", text: note }), ...nodes]);
  }

  // a prose value: paragraphs on blank lines, clipped at six lines (CSS) with a "more"/"less" button that
  // shows only while the text really is longer than that; a native button, so the keyboard reaches it
  function proseBox(text) {
    const box = el("div", { class: "prose-box" });
    text.split(/\n[ \t]*\n/).filter((part) => part.trim()).forEach((part) => box.append(el("p", { plain: part.trim() })));
    const more = el("button", { type: "button", class: "plain small", "aria-expanded": "false", plain: t("more") });
    const wrap = el("div", { class: "prose" }, [box]);
    let open = false;
    const sync = () => {
      const long = open || box.scrollHeight > box.clientHeight + 1;
      if (long && !more.isConnected) wrap.append(more); else if (!long && more.isConnected) more.remove();
    };
    more.addEventListener("click", (event) => {
      event.stopPropagation(); // reading more is not picking the row
      open = !open;
      box.classList.toggle("open", open);
      more.setAttribute("aria-expanded", String(open));
      more.textContent = t(open ? "less" : "more");
      sync();
    });
    if (window.ResizeObserver) new ResizeObserver(sync).observe(box); else setTimeout(sync, 0);
    return wrap;
  }

  // the value of a column of a known kind drawn as the table cell draws it; null when the kind says nothing
  // (the inspector and the detail views use it, so a date is a date in all three places)
  function kindNode(value, kind) {
    if (value === null || value === undefined) return null;
    const plain = { time: K.fmtTime, bytes: K.fmtBytes, duration: K.fmtDuration }[kind];
    if (plain) return document.createTextNode(plain(value));
    if (kind === "code" && String(value).trim()) return String(value).includes("\n") ? el("pre", { class: "block", plain: String(value) }) : el("code", { plain: String(value) });
    const text = kind === "prose" ? K.fmt(value) : "";
    return text.trim() ? proseBox(text) : null;
  }

  K.proseBox = proseBox;
  K.kindNode = kindNode;
  K.labelOf = labelOf;
  K.labelsOf = labelsOf;
  K.technical = { split, view, looksHashed, always };
  K.PASSWORD_MAX = PASSWORD_MAX;
  K.rowForm = { plan, formFold, folded, fieldWords };
});
