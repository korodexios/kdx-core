// The structure of the panel type "pages" (kernel/ui_pages.py): pages under pages in reading order, which
// branches are open, the path above a page and the pages before and after it. Drawing and reading are the
// reader's (shell-reader.js). The templates do the same in src/kdx/pages.ts.
"use strict";

(window.kdxShellParts = window.kdxShellParts || []).push((K) => {
  const { el, t, tf } = K;
  const ALL_OPEN = 60; // a small handbook starts with every branch open
  const DEEPEST = 6; // steps of indentation

  // rows in reading order, each page followed by those under it; a parent that is not there, or a
  // circle, puts the page at the top instead of losing it
  function outline(rows, keyOf, parentOf) {
    const known = new Set(rows.map(keyOf));
    const under = new Map();
    rows.forEach((row) => {
      const parent = parentOf(row);
      const at = known.has(parent) && parent !== keyOf(row) ? parent : "";
      if (!under.has(at)) under.set(at, []);
      under.get(at).push(row);
    });
    const pages = [];
    const seen = new Set();
    const walk = (first) => {
      const waiting = [{ row: first, depth: 0, parent: "" }];
      while (waiting.length) {
        const { row, depth, parent } = waiting.pop();
        const key = keyOf(row);
        if (seen.has(key)) continue;
        seen.add(key);
        const below = under.get(key) || [];
        pages.push({ row, key, depth, parent, branch: below.length > 0 });
        below.slice().reverse().forEach((item) => waiting.push({ row: item, depth: depth + 1, parent: key }));
      }
    };
    (under.get("") || []).forEach(walk);
    rows.forEach((row) => { if (!seen.has(keyOf(row))) walk(row); });
    return pages;
  }

  function above(reader, key) {
    const path = [];
    for (let page = reader.outline.get(key); page && page.parent; page = reader.outline.get(page.parent)) path.unshift(reader.outline.get(page.parent));
    return path;
  }

  // the list was read: *reader.rows* becomes the reading order
  function settle(reader, keyOf, parentOf) {
    const pages = outline(reader.rows, keyOf, parentOf);
    if (!reader.branches) reader.branches = new Set(pages.length <= ALL_OPEN ? pages.filter((page) => page.branch).map((page) => page.key) : []);
    reader.outline = new Map(pages.map((page) => [page.key, page]));
    reader.rows = pages.map((page) => page.row);
  }

  // opens the branches above *key*; true when the list has to be drawn again
  function reveal(reader, key) {
    const closed = above(reader, key).filter((page) => !reader.branches.has(page.key));
    closed.forEach((page) => reader.branches.add(page.key));
    return closed.length > 0;
  }

  function visible(reader, keyOf) {
    const hidden = new Set();
    return reader.rows.filter((row) => {
      const page = reader.outline.get(keyOf(row));
      const out = page.parent && (hidden.has(page.parent) || !reader.branches.has(page.parent));
      if (out) hidden.add(page.key);
      return !out;
    });
  }

  // the arrow before a page with pages under it; a page without gets the same room
  function branchNode(reader, key, title, redraw) {
    const page = reader.outline.get(key);
    if (!page.branch) return el("span", { class: "reader-branch" });
    const open = reader.branches.has(key);
    return el("button", { type: "button", class: "reader-branch", id: K.nodeId("branch", key), "aria-expanded": String(open), "aria-label": tf("Pages under {title}", { title }), plain: open ? "▾" : "▸",
      onclick: () => { if (open) reader.branches.delete(key); else reader.branches.add(key); redraw(); } });
  }

  const indent = (reader, key) => Math.min(DEEPEST, reader.outline.get(key).depth);

  function pathNode(reader, key, titleOf, open) {
    const path = above(reader, key);
    if (!path.length) return null;
    return el("nav", { class: "reader-path", "aria-label": t("Where this page is") }, path.flatMap((page) => [
      el("button", { type: "button", class: "reader-link", plain: titleOf(page.row), onclick: () => open(page.key) }), el("span", { "aria-hidden": "true", plain: "/" })]));
  }

  function neighbours(reader, key) {
    const at = [...reader.outline.keys()].indexOf(key);
    return at < 0 ? [] : [reader.rows[at - 1], reader.rows[at + 1]];
  }

  function stepsNode(reader, key, titleOf, keyOf, open) {
    const [before, after] = neighbours(reader, key);
    if (!before && !after) return null;
    const go = (row, words, look) => (row ? [el("button", { type: "button", class: `rd-btn ${look}`, onclick: () => open(keyOf(row)) }, [el("small", { plain: words }), el("span", { plain: titleOf(row) })])] : [el("span")]);
    return el("nav", { class: "reader-steps", "aria-label": t("Before and after this page") }, [...go(before, `‹ ${t("Previous")}`, "rd-before"), ...go(after, `${t("Next")} ›`, "rd-after")]);
  }

  K.pages = { outline, settle, reveal, visible, branchNode, indent, pathNode, stepsNode, neighbours, above };
});
