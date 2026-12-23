// Bubbles: small counters beside a menu item that say what waits there, by the rules of the
// built-in shell. An area and a panel declare counts = "/api/v1/..."; the route answers a number
// per state. "ok" and "done" never get a bubble, so nothing shows when all is done.
import { api } from "./api";
import type { Area } from "./frame";
import { say } from "./states";
import type { Counts, State } from "./types";

/** settings.states: the person's colours and bubbles (kdx ui look, Settings). */
export interface StateChoice {
  colors?: Partial<Record<State, string>>;
  bubbles?: State[];
  bubble_style?: "number" | "dot";
}

export const BUBBLE_STATES: State[] = ["error", "waiting", "warning", "running"];
const MAX_BUBBLES = 3;
const CAP = 99;
const EVERY_MS = 15000;
const ASK_TIMEOUT_MS = 10000;
const MAX_SKIP = 20; // a failing route is asked at least every 20th round

// the number last, so every language builds the words right whatever the plural
const WORDS: Partial<Record<State, string>> = {
  error: "Errors: {n}", waiting: "Waiting for you: {n}", warning: "Warnings: {n}", running: "Running: {n}",
};

/** The counts by route, as the last answers gave them. */
export type AllCounts = Record<string, Counts>;

export interface Bubble {
  state: State;
  /** "" for a dot: the number is in the title. */
  text: string;
  title: string;
}

export const countRoutes = (areas: Area[]): string[] => [
  ...new Set(areas.flatMap((area) => [area.counts, ...area.panels.map((panel) => panel.counts)]).filter((route): route is string => Boolean(route))),
];

/** An area counts what it declares itself, else what its screens add up to. */
export function areaCounts(area: Area, answers: AllCounts): Counts {
  if (area.counts) return answers[area.counts] ?? {};
  const total: Counts = {};
  for (const panel of area.panels) {
    for (const [state, n] of Object.entries(answers[panel.counts ?? ""] ?? {}) as [State, number][]) total[state] = (total[state] ?? 0) + n;
  }
  return total;
}

const shown = (counts: Counts, choice: StateChoice): State[] =>
  BUBBLE_STATES.filter((state) => (counts[state] ?? 0) > 0 && (choice.bubbles ?? BUBBLE_STATES).includes(state));

/** "Errors: 1, Waiting for you: 2"; "" when nothing waits. */
export const countWords = (counts: Counts, choice: StateChoice, t: (text: string) => string): string =>
  shown(counts, choice).map((state) => say(t(WORDS[state] ?? ""), { n: counts[state] })).join(", ");

/** The whole menu item in words, for its aria-label. */
export function describeCounts(title: string, counts: Counts, choice: StateChoice, t: (text: string) => string): string | undefined {
  const list = countWords(counts, choice, t);
  return list ? say(t("{title}: {list}"), { title, list }) : undefined;
}

const numberText = (n: number, choice: StateChoice): string => (choice.bubble_style === "dot" ? "" : n > CAP ? `${CAP}+` : String(n));

/** One bubble per state, the most severe first (the list of screens). */
export const bubblesOf = (counts: Counts, choice: StateChoice, t: (text: string) => string): Bubble[] =>
  shown(counts, choice).slice(0, MAX_BUBBLES).map((state) => ({
    state, text: numberText(counts[state] ?? 0, choice), title: say(t(WORDS[state] ?? ""), { n: counts[state] }),
  }));

/** One bubble for an area: the sum, in the colour of the most severe state. */
export function ribbonBubble(counts: Counts, choice: StateChoice, t: (text: string) => string): Bubble | null {
  const states = shown(counts, choice);
  if (!states.length) return null;
  const sum = states.reduce((total, state) => total + (counts[state] ?? 0), 0);
  return { state: states[0], text: numberText(sum, choice), title: countWords(counts, choice, t) };
}

// a count is a positive number or a text of digits; anything else is no count
function countOf(value: unknown): number {
  const n = typeof value === "number" ? value : typeof value === "string" && /^\d{1,15}$/.test(value) ? Number(value) : NaN;
  return Number.isFinite(n) ? Math.floor(n) : 0;
}

function clean(payload: unknown): Counts {
  const answer = (payload !== null && typeof payload === "object" ? payload : {}) as Record<string, unknown>;
  return Object.fromEntries(BUBBLE_STATES.map((state) => [state, countOf(answer[state])]).filter(([, n]) => Number(n) > 0));
}

const running = new Set<() => void>();

/** Ask for the counts now: a command may have changed them. */
export const askCounts = (): void => running.forEach((ask) => ask());

/**
 * Ask *routes* now and every 15 seconds, and call *changed* when an answer differs. A hidden tab
 * asks nothing; a route that fails (or is silent for 10 s) shows nothing and is asked less often.
 */
export function pollCounts(routes: string[], changed: (answers: AllCounts) => void): { stop: () => void } {
  const known = new Map(routes.map((route) => [route, { counts: {} as Counts, fails: 0, skip: 0 }]));
  let alive = true;
  let busy = false;
  let before = "{}";

  const askOne = async (route: string) => {
    const mine = known.get(route)!;
    if (mine.skip > 0) {
      mine.skip -= 1;
      return;
    }
    try {
      mine.counts = clean(await api<unknown>(route, { signal: AbortSignal.timeout(ASK_TIMEOUT_MS) }));
      mine.fails = 0;
    } catch {
      mine.counts = {};
      mine.fails += 1;
      mine.skip = Math.min(2 ** mine.fails, MAX_SKIP) - 1;
    }
  };
  const ask = async () => {
    if (busy || document.hidden || !routes.length) return; // one round at a time
    busy = true;
    await Promise.all(routes.map(askOne));
    busy = false;
    const answers = Object.fromEntries([...known].map(([route, { counts }]) => [route, counts]));
    const now = JSON.stringify(answers);
    if (!alive || now === before) return;
    before = now;
    changed(answers);
  };
  const now = () => void ask();
  now();
  const timer = window.setInterval(now, EVERY_MS);
  document.addEventListener("visibilitychange", now);
  running.add(now);
  return {
    stop: () => {
      alive = false;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", now);
      running.delete(now);
    },
  };
}
