import { expect, test } from "vitest";

import { chartOf, nextSort, scaled, sortedBy } from "./charts";
import type { ColumnSpec } from "./types";

const rows = [{ n: "pump", s: 40, r: [3.1, 3.4, 2.9, 5.2] }, { n: "valve", s: null, r: [] }, { n: "gear", s: 100, r: [1, 1.2, 1.1] }];
const names = (list: unknown[]) => list.map((row) => (row as { n: string }).n);

test("a header sorts up, down and back, and a row without a value stays last", () => {
  const up = nextSort(null, "s");
  const down = nextSort(up, "s");
  expect(names(sortedBy(rows, up))).toEqual(["pump", "gear", "valve"]);
  expect(names(sortedBy(rows, down))).toEqual(["gear", "pump", "valve"]);
  expect(nextSort(down, "s")).toBeNull();
  expect(nextSort(down, "n")).toEqual({ key: "n", down: false });
  expect(names(sortedBy(rows, { key: "r", down: false }))).toEqual(["gear", "pump", "valve"]);
});

test("a chart reads the scale of its whole column", () => {
  const [bar, dots] = scaled([{ key: "s", label: "S", kind: "bar" }, { key: "r", label: "R", kind: "dots" }], rows) as [ColumnSpec, ColumnSpec];
  expect(chartOf(bar, 40)?.bar).toBe(40);
  expect(chartOf(bar, null)).toBeUndefined();
  expect(chartOf(dots, [1, 5.2])?.dots).toEqual([0, 100]);
  expect(chartOf(dots, rows[0]!.r)).toMatchObject({ number: "3.4", low: "2.9", high: "5.2", runs: 4 });
});
