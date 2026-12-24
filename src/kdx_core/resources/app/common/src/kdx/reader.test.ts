import { afterEach, expect, test } from "vitest";

import { answersFor, argsFrom, doneWords, filledFrom, filtered, itemInAddress, keyOf, reasonIn, stateOf, textOf, writeItem } from "./reader";
import type { PanelSpec, ReaderAction } from "./types";

const action = (id: string, more: Partial<ReaderAction> = {}): ReaderAction => ({
  id, label: id, command: "desk decide", args: { id: "{id}", answer: id }, confirm: false, danger: false, ...more,
});
const panel: PanelSpec = {
  id: "review", type: "reader", title: "Review", help: "", refresh: 0, source: "/api/v1/desk/notes", path: "items",
  item: { key: "id", title: "title", note: "note", by: "by", at: "at", state: "phase", states: { open: "waiting" } },
  detail: { source: "/api/v1/desk/note?id={id}", path: "", kind: "markdown" },
  actions: [action("drop", { danger: true }), action("yes"), action("later", { when: { phase: ["open"] } })],
};
const rows = [
  { id: "a/1", title: "Čerpadlo", by: "mira", phase: "open" },
  { id: 2, title: "Fuse", note: "after the change", phase: "done" },
];

afterEach(() => window.history.replaceState(null, "", "/"));

test("the filter ignores case and accents and reads the note and the author too", () => {
  expect(filtered(panel, rows, " CERPAD")).toEqual([rows[0]]);
  expect(filtered(panel, rows, "change")).toEqual([rows[1]]);
  expect(filtered(panel, rows, "")).toHaveLength(2);
});

test("a row has a key, a state in the six words, and fills routes and arguments", () => {
  expect([keyOf(panel, rows[1]), stateOf(panel, rows[0]), stateOf(panel, rows[1]), stateOf(panel, { phase: "odd" })]).toEqual(["2", "waiting", "done", ""]);
  expect(filledFrom("/note?id={id}", rows[0], true)).toBe("/note?id=a%2F1");
  expect(argsFrom(action("yes"), rows[0])).toEqual({ id: "a/1", answer: "yes" });
});

test("one answer is the main one, a dangerous one stands apart, `when` leaves some out", () => {
  const open = answersFor(panel, rows[0]);
  expect([open.main?.id, open.others.map((a) => a.id), open.danger.map((a) => a.id)]).toEqual(["yes", ["later"], ["drop"]]);
  expect(answersFor(panel, rows[1]).others).toEqual([]);
});

test("the text comes as a word or with its kind and a warning", () => {
  expect(textOf(panel, "# Hi")).toEqual({ text: "# Hi", kind: "markdown", warning: "", title: "", links: null });
  expect(textOf(panel, { text: "Hi", kind: "text", warning: "Old.", title: "" })).toEqual({ text: "Hi", kind: "text", warning: "Old.", title: "", links: null });
  expect(textOf(panel, { text: null, kind: "html" })).toEqual({ text: "", kind: "text", warning: "", title: "", links: null });
});

test("the open item is part of the address", () => {
  writeItem("desk", "review", "a/1", true);
  expect(window.location.hash).toBe("#/desk/review/a%2F1");
  expect(itemInAddress("desk", "review")).toBe("a/1");
  expect(itemInAddress("desk", "rev")).toBe("");
  writeItem("desk", "review", "", false);
  expect(window.location.hash).toBe("#/desk/review");
});

test("an answer says the sentence of its result, and names a result without one", () => {
  const byResult = action("yes", { done: { SUCCESS: "Approved.", WAITS: "It waits for a second person." } });
  expect(doneWords(byResult, "", "Done")).toBe("Approved.");
  expect(doneWords(byResult, "WAITS", "Done")).toBe("It waits for a second person.");
  expect(doneWords(byResult, "NO_WORK", "Done")).toBe("Done (NO_WORK)");
  expect(doneWords(action("yes", { done: "Saved." }), "WAITS", "Done")).toBe("Saved.");
  expect(doneWords(action("yes"), undefined, "Done")).toBe("Done");
});

test("a refusal says its reason, not the details below it", () => {
  expect(reasonIn("checking\n[!] the note changed\n  id 7\n  hash ab\n  at 10:00\n")).toBe("the note changed");
  expect(reasonIn("one\ntwo\nthree\nfour")).toBe("two three four");
});
