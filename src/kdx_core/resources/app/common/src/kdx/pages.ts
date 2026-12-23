// The structure of the panel type "pages" (kernel/ui_pages.py), by the rules of the built-in shell: pages
// under pages in reading order, which branches show, the path above a page. The rest is the reader's.
import { dig } from "./api";
import { keyOf } from "./reader";
import type { Row } from "./reader";
import type { PanelSpec } from "./types";

export interface Page {
  row: Row;
  key: string;
  depth: number;
  parent: string;
  branch: boolean; // there are pages under it
}

const ALL_OPEN = 60; // a small handbook starts with every branch open

/** Rows in reading order, each page followed by those under it. A parent that is not there, or a circle,
 * puts the page at the top instead of losing it. */
export function outline(panel: PanelSpec, rows: Row[]): Page[] {
  const known = new Set(rows.map((row) => keyOf(panel, row)));
  const under = new Map<string, Row[]>();
  for (const row of rows) {
    const parent = String(dig(row, panel.item?.parent ?? "parent") ?? "");
    const at = known.has(parent) && parent !== keyOf(panel, row) ? parent : "";
    under.set(at, [...(under.get(at) ?? []), row]);
  }
  const pages: Page[] = [];
  const seen = new Set<string>();
  const walk = (first: Row) => {
    const waiting = [{ row: first, depth: 0, parent: "" }];
    for (let next = waiting.pop(); next; next = waiting.pop()) {
      const { row, depth, parent } = next;
      const key = keyOf(panel, row);
      if (seen.has(key)) continue;
      seen.add(key);
      const below = under.get(key) ?? [];
      pages.push({ row, key, depth, parent, branch: below.length > 0 });
      waiting.push(...[...below].reverse().map((item) => ({ row: item, depth: depth + 1, parent: key })));
    }
  };
  (under.get("") ?? []).forEach(walk);
  for (const row of rows) if (!seen.has(keyOf(panel, row))) walk(row);
  return pages;
}

/** The pages above *key*, the top one first. */
export function pathTo(pages: Page[], key: string): Page[] {
  const path: Page[] = [];
  const find = (wanted: string) => pages.find((page) => page.key === wanted);
  for (let page = find(key); page?.parent; page = find(page.parent)) path.unshift(find(page.parent)!);
  return path;
}

/** The branches open at first: all of a small handbook, else only the way to the open page. */
export const firstOpen = (pages: Page[]): string[] => (pages.length <= ALL_OPEN ? pages.filter((page) => page.branch).map((page) => page.key) : []);

/** The pages the list shows: those whose branches are open. */
export function shownPages(pages: Page[], open: ReadonlySet<string>): Page[] {
  const hidden = new Set<string>();
  return pages.filter((page) => {
    const out = Boolean(page.parent) && (hidden.has(page.parent) || !open.has(page.parent));
    if (out) hidden.add(page.key);
    return !out;
  });
}
