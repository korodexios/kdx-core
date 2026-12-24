// The overview screen without a framework: the answer of a panel of type "overview"
// (kdx_core.kernel.ui_overview), how long its bars are, and what Home says needs a person.
import { formatted } from "./format";
import type { Area, CardValue } from "./frame";
import type { State, Status } from "./types";

export interface OverviewPart {
  label: string;
  value: number;
  state?: State;
}

export interface OverviewBar {
  label: string;
  total: number;
  kind: "number" | "bytes" | "duration";
  parts: OverviewPart[];
  note?: string;
}

export interface OverviewData {
  sentence: string;
  state: State;
  at?: number;
  bars: OverviewBar[];
  events: { text: string; at?: number; state?: State }[];
}

/** The words of the states: a colour never stands alone. */
export const STATE_WORDS: Record<State, string> = {
  error: "Error", waiting: "Waiting", warning: "Warning", running: "Running", ok: "OK", done: "Done",
};

export const amount = (value: number, kind: OverviewBar["kind"]): string =>
  formatted(value, kind === "number" ? undefined : kind) ?? String(value);

export const used = (bar: OverviewBar): number => bar.parts.reduce((sum, part) => sum + part.value, 0);

/** "8 GB of 24 GB"; the size alone when its parts fill it, or it has none. */
export const barText = (bar: OverviewBar, t: (text: string) => string): string =>
  used(bar) === bar.total ? amount(bar.total, bar.kind)
    : t("{used} of {total}").replace("{used}", amount(used(bar), bar.kind)).replace("{total}", amount(bar.total, bar.kind));

/** How long a bar is, in percent of the longest of its kind: 24 GB is twice as long as 12. */
export function barWidth(bar: OverviewBar, bars: OverviewBar[]): number {
  const longest = Math.max(0, ...bars.filter((other) => other.kind === bar.kind).map((other) => other.total));
  return longest ? Math.max(2, (bar.total / longest) * 100) : 100;
}

export const partWidth = (part: OverviewPart, bar: OverviewBar): number =>
  (part.value / Math.max(bar.total, used(bar), 1e-9)) * 100;

/** Something that waits for a person, and the screen that shows it. */
export interface Need {
  word: State;
  text: string;
  area: string;
  panel: string;
}

const URGENT: State[] = ["error", "waiting", "warning"];

export const urgent = (state: State | undefined): boolean => state !== undefined && URGENT.includes(state);

/** What needs a person, worst first: modules that failed, cards in an urgent state or without an answer. */
export function needsYou(status: Status | null, areas: Area[], values: Record<string, CardValue>, t: (text: string) => string): Need[] {
  const failed: Need[] = (status?.modules.modules ?? [])
    .filter((item) => item.state === "failed")
    .map((item) => ({ word: "error", text: `${item.name}: ${item.error || item.state}`, area: item.name, panel: "" }));
  const cards = areas.flatMap((area) =>
    (area.cards ?? []).flatMap((card): Need[] => {
      const value = values[`${area.id}.${card.id}`];
      const where = { area: area.id, panel: card.opens ?? "" };
      if (value?.unread) return [{ word: "warning", text: `${area.title} · ${card.label}: ${t("could not be read")}`, ...where }];
      if (!value?.state || !urgent(value.state)) return [];
      return [{ word: value.state, text: `${area.title} · ${card.label}: ${value.text}`, ...where }];
    }),
  );
  return [...failed, ...cards].sort((a, b) => URGENT.indexOf(a.word) - URGENT.indexOf(b.word));
}
