import { expect, test } from "vitest";

import { firstOpen, outline, pathTo, shownPages } from "./pages";
import type { PanelSpec } from "./types";

const panel = { id: "book", type: "pages", title: "Book", help: "", refresh: 0, item: { key: "id", title: "title", parent: "parent" } } as PanelSpec;
const rows = [
  { id: "start", title: "Start" }, { id: "pumps", title: "Pumps" }, { id: "seal", title: "Seal", parent: "pumps" },
  { id: "end", title: "End" }, { id: "ring", title: "Ring", parent: "seal" },
];

test("pages follow the page they are under, whatever order they came in", () => {
  const pages = outline(panel, rows);
  expect(pages.map((page) => [page.key, page.depth])).toEqual([["start", 0], ["pumps", 0], ["seal", 1], ["ring", 2], ["end", 0]]);
  expect(pathTo(pages, "ring").map((page) => page.key)).toEqual(["pumps", "seal"]);
  expect(firstOpen(pages)).toEqual(["pumps", "seal"]);
});

test("a closed branch hides everything under it", () => {
  const pages = outline(panel, rows);
  expect(shownPages(pages, new Set(["seal"])).map((page) => page.key)).toEqual(["start", "pumps", "end"]);
  expect(shownPages(pages, new Set(["pumps"])).map((page) => page.key)).toEqual(["start", "pumps", "seal", "end"]);
});

test("a page under nobody or under itself is still there", () => {
  const odd = [{ id: "a", title: "A", parent: "b" }, { id: "b", title: "B", parent: "a" }, { id: "c", title: "C", parent: "gone" }];
  expect(outline(panel, odd).map((page) => page.key).sort()).toEqual(["a", "b", "c"]);
});
