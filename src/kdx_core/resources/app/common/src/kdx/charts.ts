// Small charts in a table cell and the order a click on a header gives, by the rules of the built-in
// shell: a "bar" is as long as its number says beside the others of the column, "dots" are single runs
// on one scale. The order lasts as long as the page; rows without a value stay last.
import { dig } from "./api";
import type { ColumnSpec } from "./types";

export interface HeaderSort {
  key: string;
  down: boolean;
}

export const numbersOf = (value: unknown): number[] =>
  (Array.isArray(value) ? value : [value]).filter((n) => n !== null && n !== undefined && n !== "" && typeof n !== "boolean" && Number.isFinite(Number(n))).map(Number);

export const middleOf = (list: number[]): number | undefined => [...list].sort((a, b) => a - b)[Math.floor(list.length / 2)];

/** A chart column with the scale of all its rows, so its cells can be compared. */
export function scaled(columns: ColumnSpec[], rows: unknown[]): ColumnSpec[] {
  return columns.map((column) => {
    if (column.kind !== "bar" && column.kind !== "dots") return column;
    const all = rows.flatMap((row) => numbersOf(dig(row, column.key)));
    return all.length ? { ...column, scale: [Math.min(...all), Math.max(...all)] } : column;
  });
}

const short = (n: number) => String(Math.round(n * 1000) / 1000);

export interface Chart {
  number: string;
  bar?: number; // percent
  dots?: number[]; // percent
  low: string;
  high: string;
  runs: number;
}

/** What a chart cell draws; undefined when the value holds no number. */
export function chartOf(column: ColumnSpec, value: unknown): Chart | undefined {
  const list = numbersOf(value);
  if (!list.length || !column.scale) return undefined;
  const [low, high] = column.scale;
  const about = { low: short(Math.min(...list)), high: short(Math.max(...list)), runs: list.length };
  if (column.kind === "bar") return { ...about, number: String(value), bar: high > 0 ? Math.max(0, (list[0]! / high) * 100) : 0 };
  return { ...about, number: short(middleOf(list)!), dots: list.slice(-60).map((n) => (high > low ? ((n - low) / (high - low)) * 100 : 50)) };
}

/** The order after a click on the header of *key*: up, down, then as declared. */
export const nextSort = (by: HeaderSort | null, key: string): HeaderSort | null => (by?.key !== key ? { key, down: false } : by.down ? null : { key, down: true });

export function sortedBy(rows: unknown[], by: HeaderSort | null): unknown[] {
  if (!by) return rows;
  const value = (row: unknown) => {
    const found = dig(row, by.key);
    return Array.isArray(found) ? middleOf(numbersOf(found)) : found;
  };
  const empty = (v: unknown) => v === null || v === undefined || v === "";
  const compare = (a: unknown, b: unknown) =>
    Number.isFinite(Number(a)) && Number.isFinite(Number(b)) ? Number(a) - Number(b) : String(a).localeCompare(String(b), undefined, { numeric: true, sensitivity: "base" });
  return rows
    .map((row, at) => ({ row, at, v: value(row) }))
    .sort((a, b) => Number(empty(a.v)) - Number(empty(b.v)) || (empty(a.v) ? 0 : compare(a.v, b.v) * (by.down ? -1 : 1)) || a.at - b.at)
    .map((item) => item.row);
}
