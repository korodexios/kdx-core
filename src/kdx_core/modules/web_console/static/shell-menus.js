// Which menus the page has. The project picks the frame (core.ui.frame, in the manifest as
// "frame"): "two" menus, areas and the items of the area; "one" menu, the items as chips above
// the content; "tabs", the areas in a row above it; "none", one screen for a wall display.
// The second menu hides by itself while it would hold one item and comes back with the second;
// a person keeps it always (layout.side_list, kdx ui layout set --side-list always), else
// core.ui.side_list decides. A tree and a long list stay a list in every frame: chips would hide
// more than they show. On a phone the areas are a row above the content whatever the frame.
"use strict";

(window.kdxShellParts = window.kdxShellParts || []).push((K) => {
  const { el, state, $ } = K;
  const CHIPS_AT_MOST = 10;

  const project = () => (state.manifest && state.manifest.frame) || {};
  // a wall display has no menu at all; the same project on a phone still needs a way around
  const kind = () => {
    const wanted = project().kind || "two";
    return wanted === "none" && K.narrow() ? "one" : wanted;
  };
  const kept = () => (K.layout().side_list || project().side_list) === "always";

  // how the items of an area are offered: "list" (the second menu), "chips" or "" (nothing to choose)
  function offered(area, always) {
    if (kind() === "none") return "";
    const count = K.panelsOf(area).length;
    if (always || ((area.entry && area.entry.sections) || []).length) return "list";
    if (count < 2) return "";
    return kind() === "two" || count > CHIPS_AT_MOST ? "list" : "chips";
  }

  function shape() {
    const area = state.manifest && K.currentArea();
    return !area || K.hidden().includes("side") ? "" : offered(area, kept());
  }

  function drawChips(area) {
    const chips = K.panelsOf(area).map((panel) => {
      const name = panel.title || panel.id;
      const button = el("button", {
        type: "button", class: "chip-item", "data-panel": panel.id, title: panel.help || null,
        "aria-current": state.active === `${area.id}:${panel.id}` ? "page" : null, onclick: () => K.openPanel(area, panel),
      }, [el("span", { [panel.plainTitle ? "plain" : "text"]: name })]);
      const counts = K.status.panelCounts(panel);
      const bubbles = K.status.sideBubbles(counts);
      if (bubbles) { button.append(bubbles); button.setAttribute("aria-label", K.status.describe(name, counts)); }
      return button;
    });
    K.keepFocus($("chips"), () => $("chips").replaceChildren(...chips));
  }

  let shownArea = "";
  function apply() {
    const now = shape();
    const app = $("app");
    app.dataset.frame = kind();
    const row = kind() === "tabs" || (K.narrow() && kind() !== "none");
    app.classList.toggle("areas-row", row);
    $("side").hidden = $("split-side").hidden = $("btn-list").hidden = now !== "list";
    $("chips").hidden = now !== "chips";
    if (now === "chips") drawChips(K.currentArea());
    // a row of areas may be longer than the window: the chosen one comes into view, once
    if (row && shownArea !== state.area) {
      const current = $("ribbon").querySelector('[aria-current="true"]');
      if (current) { current.scrollIntoView({ block: "nearest", inline: "nearest" }); shownArea = state.area; }
    }
  }

  // the "Side list" box of the View menu and Ctrl+B: what is on screen goes, what is not comes
  function toggle() {
    if (kind() === "none") return;
    const off = K.hidden();
    if (shape()) {
      // kept only by choice: letting go of it is enough, the next area with a choice shows it again
      if (shape() === "list" && !offered(K.currentArea(), false)) K.saveLayout({ side_list: "auto" });
      else { K.setHidden([...off, "side"]); return; }
    } else {
      if (off.includes("side")) K.setHidden(off.filter((pane) => pane !== "side"));
      if (!shape()) K.saveLayout({ side_list: "always" });
    }
    K.applyLayout();
  }

  // ---- a module that brought a second screen shows it without a reload ------------------------

  const REFRESH_MS = 60000;
  let asked = Date.now();
  let busy = false;
  async function refresh() {
    if (busy || !state.manifest || document.hidden || !$("token-gate").hidden || Date.now() - asked < REFRESH_MS) return;
    busy = true;
    asked = Date.now();
    try {
      const fresh = await K.api(`/api/v1/ui/manifest?locale=${encodeURIComponent(state.manifest.locale || "")}`);
      if (JSON.stringify(fresh) !== JSON.stringify(state.manifest)) {
        state.manifest = fresh;
        K.renderRibbon();
        K.renderSide();
        K.applyLayout();
      }
    } catch (error) { /* the state pill says it when the daemon is away */ } finally { busy = false; }
  }
  K.onStatus.push(refresh);

  window.matchMedia("(max-width: 699px)").addEventListener("change", () => { if (state.manifest) K.applyLayout(); });

  // the corner button of a frame without menus: search leads to every screen and setting
  $("btn-corner").append(K.icon("list", 20));
  $("btn-corner").addEventListener("click", () => K.openPalette());

  K.menus = { apply, toggle, shape, kind, kept };
});
