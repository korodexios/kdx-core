// Rows by state, by the rules of the built-in shell: the state of a value, the order "what waits
// first" and "longest waiting", and the person's choice for one table (prefs layout.views, the
// same as 'kdx ui layout set --panel AREA/PANEL --highlight on --sort waiting_first').
import { dig } from "./api";
import { STATE_ORDER } from "./types";
import type { ColumnSpec, PanelSpec, Prefs, State, StatusSpec } from "./types";

// the usual words for each state, read when no map names a value
const USUAL: Record<State, string[]> = {
  error: ["bad", "error", "failed", "failure", "dead", "down", "refused", "denied", "false", "no"],
  waiting: ["waiting", "queued", "pending"],
  warning: ["warn", "warning", "degraded", "stale", "retrying", "slow"],
  running: ["running", "busy", "starting", "stopping"],
  ok: ["ok", "ready", "success", "succeeded", "passed", "active", "enabled", "up", "true", "yes"],
  done: ["done", "finished", "cancelled"],
};

/** The state of a value: the declared map, then the usual words; case does not matter. "": none. */
export function valueState(value: unknown, map: Record<string, State> = {}): State | "" {
  if (value === null || value === undefined) return "";
  const word = String(value).toLowerCase();
  const own = Object.entries(map).find(([key]) => key.toLowerCase() === word)?.[1];
  return STATE_ORDER.find((state) => (own ? state === own : USUAL[state].includes(word))) ?? "";
}

export const rowState = (status: StatusSpec, row: unknown): State | "" => valueState(dig(row, status.column), status.map);

/** The columns as drawn: the chip of the status column reads the panel's own words too. */
export function withStatus(columns: ColumnSpec[], status: StatusSpec | undefined): ColumnSpec[] {
  if (!status) return columns;
  return columns.map((column) => (column.key === status.column ? { ...column, states: { ...column.states, ...status.map } } : column));
}

/** Milliseconds, or NaN. A number is epoch seconds (milliseconds above 1e12); bare digits in a text are no time. */
export function timeOf(value: unknown): number {
  if (typeof value === "number") return value > 1e12 ? value : value * 1000;
  return typeof value === "string" && !/^\s*\d+\s*$/.test(value) ? Date.parse(value) : NaN;
}

export type SortBy = "original" | "waiting_first" | "oldest_first";

/** The orders a table offers, with the words of the View menu. */
export const sortsOf = (status: StatusSpec): [SortBy, string][] => [
  ["original", "Original order"],
  ["waiting_first", "What waits first"],
  ...(status.since ? [["oldest_first", "Longest waiting"] as [SortBy, string]] : []),
];

/** The rows in the order *sort*, as a new list; ties keep their order. */
export function sortRows<T>(rows: T[], status: StatusSpec, sort: SortBy): T[] {
  if (sort === "waiting_first") {
    const rank = (row: T) => {
      const state = rowState(status, row);
      return state ? STATE_ORDER.indexOf(state) : STATE_ORDER.length;
    };
    return [...rows].sort((a, b) => rank(a) - rank(b));
  }
  if (sort !== "oldest_first" || !status.since) return [...rows];
  const since = status.since;
  const aged = rows.map((row) => ({ row, at: ["ok", "done"].includes(rowState(status, row)) ? NaN : timeOf(dig(row, since)) }));
  const open = aged.filter((item) => !Number.isNaN(item.at)).sort((a, b) => a.at - b.at);
  return [...open, ...aged.filter((item) => Number.isNaN(item.at))].map((item) => item.row);
}

export interface RowView {
  highlight: boolean;
  sort: SortBy;
}

/** What this person chose for the table; until they ask, the rows stay as the module sent them. */
export function viewOf(layout: Prefs["layout"], area: string, panel: PanelSpec): RowView {
  const own = (layout.views as Record<string, Partial<RowView>> | undefined)?.[`${area}/${panel.id}`];
  const offered = panel.status ? sortsOf(panel.status).map(([sort]) => sort) : [];
  return { highlight: own?.highlight === true, sort: offered.find((sort) => sort === own?.sort) ?? "original" };
}

/** The change to save: only this table is sent, and the default is stored as nothing. */
export function viewChange(area: string, panel: PanelSpec, view: RowView): Record<string, unknown> {
  const plain = !view.highlight && view.sort === "original";
  return { layout: { views: { [`${area}/${panel.id}`]: plain ? null : view } } };
}

/** Fill {name} in a translated sentence. */
export const say = (text: string, values: Record<string, unknown>): string =>
  text.replace(/\{(\w+)\}/g, (whole, name: string) => (name in values ? String(values[name]) : whole));
