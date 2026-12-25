// Help for people who never read a manual: the Help area (what every area is for, the same
// thing in a terminal, keyboard shortcuts) and a short first-run tour that points at the parts
// of the window. The tour runs once; finishing or skipping it stores settings.tour = "done" on
// the daemon (kdx ui prefs reset settings shows it again). Texts are written as text, never HTML.
"use strict";

(window.kdxShellParts = window.kdxShellParts || []).push((K) => {
  const { el, t, tf, state } = K;

  // what each built-in area is for; a module's area says it in its manifest (help or title)
  const ABOUT = {
    home: "A summary of the daemon: what runs, what needs attention. Start here.",
    commands: "Every command the modules offer, as a form. Each form shows the same line for a terminal.",
    activity: "What happens right now and lately: the log, live events, commands that ran, and who did what.",
    system: "The daemon itself: reload or stop it, its modules, health checks, scheduled tasks and configuration.",
    settings: "Make the window yours: theme, language, layout.",
    help: "This page: what each area is for, the terminal commands, keyboard shortcuts and the tour.",
  };

  // the same screen in a terminal; module panels show their own line in their forms
  const TERMINAL = [
    ["Home", "kdx status"], ["Commands", "kdx <module command> --help"], ["Logs", "kdx logs -n 200 (-f to follow)"],
    ["Events", "kdx events"], ["Jobs", "kdx jobs"], ["Audit", "kdx audit"], ["Daemon", "kdx status / kdx reload / kdx stop"],
    ["Modules", "kdx modules list"], ["Diagnostics", "kdx doctor"], ["Config", "kdx config show / kdx config set KEY VALUE"],
    ["Theme and layout", "kdx ui theme list|set, kdx ui layout show|set"], ["Language", "kdx locale set CODE"],
    ["Everything you changed here", "kdx ui prefs show|reset"],
  ];

  K.builtinAreas = ((before) => () => [...before(), {
    id: "help", title: t("Help"), icon: "help", position: "bottom", builtin: true, last: true,
    panels: [
      { id: "start", type: "help-start", title: t("Getting started") },
      { id: "terminal", type: "help-terminal", title: t("Same in a terminal") },
      { id: "keys", type: "help-keys", title: t("Keyboard shortcuts") },
    ],
  }])(K.builtinAreas || (() => []));

  function renderStart(content) {
    const rows = K.areas().map((area) => {
      const about = ABOUT[area.id] ? t(ABOUT[area.id])
        : (area.entry && area.entry.help) || tf("Panels of the {name} module.", { name: area.entry ? area.entry.module : area.id });
      const button = el("button", { type: "button", class: "area-row", onclick: () => K.go(area.id) });
      button.append(K.icon(area.icon, 20), el("strong", { plain: area.title }), el("span", { class: "muted", plain: about }));
      return button;
    });
    content.replaceChildren(
      el("p", { text: "The strip on the left lists the areas. Pick one, then pick a screen in the list next to it. Every screen also works from a terminal." }),
      el("div", { class: "area-list" }, rows),
      el("div", { class: "row" }, [el("button", { type: "button", text: "Show the tour again", onclick: startTour })]), ...K.insights.helpLine());
  }

  function renderTerminal(content) {
    content.replaceChildren(
      el("p", { text: "Nothing here needs the browser. The same things from a terminal:" }),
      K.pairList(TERMINAL.map(([screen, line]) => [t(screen), line])));
  }

  function renderKeys(content) {
    content.replaceChildren(K.pairList(K.shortcuts().map(([keys, what]) => [keys, t(what)])));
  }

  K.renderers = Object.assign(K.renderers || {}, { "help-start": renderStart, "help-terminal": renderTerminal, "help-keys": renderKeys });

  // ---- the first-run tour ------------------------------------------------------------------

  const STEPS = [
    { target: "#ribbon", text: "These are the areas. Home first, then your modules, then the tools: Commands, Activity, System, Settings and Help." },
    { target: "#side", text: "This list shows what is inside the chosen area. Pick a line to open it in the middle." },
    { target: "#btn-palette", text: "Search finds any screen or action. Press Ctrl+K anywhere." },
    { target: '[data-area="settings"]', text: "Settings change the look, the language and the layout. Everything is remembered on the daemon." },
    { target: '[data-area="help"]', text: "Help explains each area and shows the same commands for a terminal. That is all; enjoy." },
  ];
  const tour = { index: 0, box: null, lit: null };

  const visible = (node) => node && node.offsetParent !== null && node.getClientRects().length > 0;

  function endTour(remember) {
    if (tour.lit) tour.lit.classList.remove("tour-lit");
    if (tour.box) tour.box.remove();
    tour.box = null; tour.lit = null;
    if (remember) K.savePrefs({ settings: { tour: "done" } }).catch(() => {});
  }

  function showStep() {
    const steps = STEPS.filter((step) => visible(document.querySelector(step.target)));
    if (!steps.length) { endTour(false); return; }
    tour.index = Math.max(0, Math.min(steps.length - 1, tour.index));
    const step = steps[tour.index];
    const target = document.querySelector(step.target);
    if (tour.lit) tour.lit.classList.remove("tour-lit");
    tour.lit = target;
    target.classList.add("tour-lit");
    const last = tour.index === steps.length - 1;
    const next = el("button", { type: "button", text: last ? "Done" : "Next", onclick: () => { if (last) endTour(true); else { tour.index += 1; showStep(); } } });
    const box = el("div", { class: "tour", role: "dialog", "aria-modal": "false", "aria-label": "Tour" }, [
      el("p", { text: step.text }),
      el("div", { class: "row" }, [
        el("span", { class: "muted", plain: `${tour.index + 1} / ${steps.length}` }), el("span", { class: "grow" }),
        el("button", { type: "button", class: "plain", "data-tour-skip": "", text: "Skip", onclick: () => endTour(true) }),
        ...(tour.index ? [el("button", { type: "button", class: "plain", text: "Back", onclick: () => { tour.index -= 1; showStep(); } })] : []),
        next,
      ]),
    ]);
    if (tour.box) tour.box.remove();
    tour.box = box;
    document.body.append(box);
    place(box, target.getBoundingClientRect());
    next.focus();
  }

  // beside the target when there is room, otherwise under it; always inside the window
  function place(box, rect) {
    const width = Math.min(320, window.innerWidth - 16);
    box.style.width = `${width}px`;
    let left = rect.right + 12;
    let top = rect.top + 8;
    if (left + width > window.innerWidth - 8) { left = Math.max(8, Math.min(rect.left, window.innerWidth - width - 8)); top = rect.bottom + 8; }
    const height = box.offsetHeight || 120;
    // never over the heading that names the cards ("Your modules"); on a phone always below it
    const heading = document.querySelector("[data-tour-clear]");
    if (visible(heading)) {
      const at = heading.getBoundingClientRect();
      const phone = window.innerWidth < 700;
      const crossing = top < at.bottom && top + height > at.top && left < at.right && left + width > at.left;
      if (crossing || (phone && top < at.bottom + 8)) top = at.bottom + 8;
    }
    top = Math.max(8, Math.min(top, window.innerHeight - height - 8));
    box.style.left = `${left}px`;
    box.style.top = `${top}px`;
  }

  function startTour() { tour.index = 0; showStep(); }

  document.addEventListener("keydown", (event) => { if (event.key === "Escape" && tour.box) endTour(true); });
  window.addEventListener("resize", () => { if (tour.box) showStep(); });
  // what a screen loads moves its heading: the bubble keeps clear of it
  new MutationObserver(() => { if (tour.box && tour.lit) place(tour.box, tour.lit.getBoundingClientRect()); })
    .observe(document.querySelector("#surface"), { childList: true, subtree: true });
  K.startTour = startTour;
  K.afterBoot.push(() => { if (((state.prefs || {}).settings || {}).tour !== "done") setTimeout(startTour, 300); });
});
