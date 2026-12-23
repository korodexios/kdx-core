// The address of the page (#/<area>/<panel>) and the browser's Back button. A screen a person
// opened is a new step, so Back returns to the one before it; what the console does by itself (the
// start, following an address, Back itself) only corrects the address. One click may pass through
// two screens (an area, then its first panel): they are written together, as one step.
"use strict";

(window.kdxShellParts = window.kdxShellParts || []).push((K) => {
  let quiet = false;
  let wanted = null; // {route, step}: what this turn of the page ends on

  function flush() {
    const { route, step } = wanted;
    wanted = null;
    if (location.hash === route) return;
    history[step ? "pushState" : "replaceState"](null, "", location.pathname + location.search + route);
  }

  function write(route) {
    if (!wanted) queueMicrotask(flush);
    wanted = { route, step: !quiet };
  }

  function quietly(run) {
    const before = quiet;
    quiet = true;
    try { run(); } finally { quiet = before; }
  }

  K.address = { write, quietly };
});
