// The settings screen: a typed form of the declared configuration keys. What a person changed is listed
// in words under the form, old and new value, with "after a restart" beside a key that needs one, and
// nothing is written before Save. One admin-only POST saves the changes to the local layer.
// A sealed value is never shown, neither the old nor the new one.
"use strict";

(window.kdxShellParts = window.kdxShellParts || []).push((K) => {
  const { el, t, tf, api, call, toast, can } = K;

  function words(item, value) {
    if (item.secret || item.sealed) return "•••";
    if (value === null || value === undefined || value === "") return t("nothing");
    if (typeof value === "boolean") return t(value ? "on" : "off");
    return Array.isArray(value) ? value.join(", ") || t("nothing") : typeof value === "object" ? JSON.stringify(value) : String(value);
  }

  function changeLine(item, value, prefix) {
    const name = item.label || (prefix && item.key.startsWith(prefix) ? item.key.slice(prefix.length) : item.key);
    return el("li", { "data-change": item.key }, [el("code", { plain: name }), " ", el("del", { plain: words(item, item.value) }), " → ", el("ins", { plain: words(item, value) }),
      ...(item.live ? [] : [" ", el("small", { class: "muted", text: "after a restart" })])]);
  }

  // typed form of the declared config keys; one admin-only POST saves them to the local layer
  async function renderSettings(content, panel, area) {
    const query = new URLSearchParams({ locale: (K.state.manifest || {}).locale || "" });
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
        el("span", { class: "chip", text: item.layer }),
        el("span", { class: `chip state-${item.live ? "ok" : "warning"}`, text: item.live ? "applies live" : "needs restart" }),
        ...(item.overridden ? [el("span", { class: "chip state-error", text: "overridden by environment or CLI" })] : []),
        ...(item.secret ? [el("span", { class: `chip state-${item.sealed ? "ok" : "error"}`, text: item.sealed ? "secret: kept encrypted" : "secret: set it in .env" })] : []),
      ]);
      const unset = el("button", { type: "button", class: "plain", text: "Reset", hidden: !String(item.layer).startsWith("local") || !mayEdit, onclick: () => submit({}, [item.key]) });
      return el("div", { class: "field" }, [el("label", { for: id, plain: item.label || name, title: item.key }), input, el("small", { class: "muted", plain: item.description || "" }), badges, unset]);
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
    // the buttons are made once: leaving a field draws the list again, and a button that is replaced
    // between press and release never gets its click
    const count = el("b", {});
    const lines = el("ul", {});
    const bar = el("div", { class: "settings-bar", role: "region", "aria-label": "Changes that are not saved" }, [count, lines, el("div", { class: "row" }, [
      el("button", { type: "button", class: "primary", text: "Save changes", onclick: () => submit(changes(), []).catch((error) => toast(error.message, true)) }),
      el("button", { type: "button", class: "plain", text: "Discard changes", onclick: () => renderSettings(content, panel, area) }),
    ])]);
    const form = el("div", {}, rows.length ? rows : [el("p", { class: "muted", text: "No declared settings." })]);
    const drawBar = () => {
      const set = changes();
      const names = Object.keys(set);
      bar.hidden = !names.length;
      count.textContent = tf("Not saved yet: {n}", { n: names.length });
      lines.replaceChildren(...names.map((key) => changeLine(inputs.get(key).item, set[key], prefix)));
    };
    form.addEventListener("input", drawBar);
    form.addEventListener("change", drawBar);
    drawBar();
    content.replaceChildren(form, ...(mayEdit ? [] : [el("p", { class: "muted", text: "Saving needs the admin role." })]), result, bar);
  }

  K.renderers = Object.assign(K.renderers || {}, { settings: renderSettings });
});
