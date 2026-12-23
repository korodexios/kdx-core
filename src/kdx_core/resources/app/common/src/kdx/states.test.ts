import { expect, test } from "vitest";

import { rowState, say, sortRows, timeOf, valueState, viewChange, viewOf, withStatus } from "./states";
import type { PanelSpec, StatusSpec } from "./types";

const status: StatusSpec = { column: "report.state", map: { New: "waiting", broken: "error" }, since: "at" };
const row = (state: unknown, at?: unknown) => ({ report: { state }, at });
const table = (over: Partial<PanelSpec> = {}): PanelSpec =>
  ({ id: "queue", type: "table", title: "Queue", help: "", refresh: 0, status, ...over });

test("a value's state: the declared word first, then the usual words, then none", () => {
  expect(valueState("NEW", status.map)).toBe("waiting");
  expect(valueState("ok", { ok: "done" })).toBe("done");
  expect(valueState("Queued")).toBe("waiting");
  expect(valueState(true)).toBe("ok");
  expect([valueState(null), valueState(undefined), valueState("teal"), valueState("constructor")]).toEqual(["", "", "", ""]);
  expect(rowState(status, row("broken"))).toBe("error");
  expect(rowState(status, { report: null })).toBe("");
});

test("the status column's chip reads the same words as the row", () => {
  const columns = [{ key: "name", label: "Name" }, { key: "report.state", label: "State", states: { fine: "ok" as const } }];
  expect(withStatus(columns, status)[1].states).toEqual({ fine: "ok", New: "waiting", broken: "error" });
  expect(withStatus(columns, undefined)).toBe(columns);
});

test("what waits first: by severity, ties and unknown words keep their order", () => {
  const rows = [row("done", 1), row("teal", 2), row("new", 3), row("broken", 4), row("new", 5)];
  expect(sortRows(rows, status, "waiting_first").map((item) => item.at)).toEqual([4, 3, 5, 1, 2]);
  expect(sortRows(rows, status, "original")).toEqual(rows);
  expect(rows.map((item) => item.at)).toEqual([1, 2, 3, 4, 5]); // the rows themselves stay
});

test("longest waiting: finished rows and unreadable times come last, as they were", () => {
  const rows = [row("ok", 1), row("new", 300), row("new", "2026"), row("new", "1970-01-01T00:01:00Z")];
  expect(sortRows(rows, status, "oldest_first").map((item) => item.at)).toEqual(["1970-01-01T00:01:00Z", 300, 1, "2026"]);
  expect(timeOf(1.7e12)).toBe(1.7e12);
  expect(timeOf(1.7e9)).toBe(1.7e12);
});

test("the person's view of a table: kept per panel, the default is stored as nothing", () => {
  const layout = { views: { "shop/queue": { highlight: true, sort: "oldest_first" }, "shop/odd": "x" } };
  expect(viewOf(layout, "shop", table())).toEqual({ highlight: true, sort: "oldest_first" });
  // a table without the time column cannot sort by it
  expect(viewOf(layout, "shop", table({ status: { column: "state" } }))).toEqual({ highlight: true, sort: "original" });
  expect(viewOf(layout, "shop", table({ id: "odd" }))).toEqual({ highlight: false, sort: "original" });
  expect(viewOf({}, "shop", table())).toEqual({ highlight: false, sort: "original" });
  expect(viewChange("shop", table(), { highlight: true, sort: "original" }))
    .toEqual({ layout: { views: { "shop/queue": { highlight: true, sort: "original" } } } });
  expect(viewChange("shop", table(), { highlight: false, sort: "original" })).toEqual({ layout: { views: { "shop/queue": null } } });
});

test("a sentence takes its values as text, never as a pattern", () => {
  expect(say("{title}: {list}", { title: "A $& {list}", list: 3 })).toBe("A $& {list}: 3");
  expect(say("{other}", {})).toBe("{other}");
});
