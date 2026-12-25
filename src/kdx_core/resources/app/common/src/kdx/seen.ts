// Counting for the project's own statistics of use (kdx insights). Only what a module declares in
// [events.NAME] of its kdx_module.toml is kept; while the statistics are off the daemon says so once
// and nothing more is sent from this page.
import { request } from "./api";

export type Ending = "done" | "refused" | "failed" | "cancelled" | "left";
export interface Seen {
  seconds?: number;
  ended?: Ending;
  /** Properties with a listed word, such as { format: "pdf" }; never what a person wrote. */
  words?: Record<string, string>;
}

const PATH = "/api/v1/insights/page";
const WAIT_MS = 2000;
const MAX = 100;
let queue: Record<string, unknown>[] = [];
let timer: ReturnType<typeof setTimeout> | undefined;
let off = false;

async function send(): Promise<void> {
  timer = undefined;
  const events = queue.splice(0, MAX);
  if (off || !events.length) return;
  try {
    const answer = await request(PATH, { method: "POST", body: { events } });
    const said = (await answer.json().catch(() => ({}))) as { on?: boolean };
    off = answer.status === 404 || said.on === false;
  } catch {
    // a lost report is not worth a word: the person is doing something else
  }
}

/** Count one declared event of *module*; it never throws and never waits. */
export function count(module: string, event: string, seen: Seen = {}): void {
  if (off || queue.length >= MAX) return;
  queue.push({ kind: "events", module, name: event, ...seen });
  timer ??= setTimeout(() => void send(), WAIT_MS);
}

/** Run *work* and count how long it took and whether it failed; its result or error is yours. */
export async function timed<T>(module: string, event: string, work: () => T | Promise<T>, words: Record<string, string> = {}): Promise<T> {
  const start = performance.now();
  const seconds = () => Math.round(performance.now() - start) / 1000;
  try {
    const result = await work();
    count(module, event, { seconds: seconds(), ended: "done", words });
    return result;
  } catch (error) {
    count(module, event, { seconds: seconds(), ended: "failed", words });
    throw error;
  }
}

/** For tests: forget what waits, and that the daemon said no. */
export function forgetSeen(): void {
  clearTimeout(timer);
  timer = undefined;
  queue = [];
  off = false;
}
