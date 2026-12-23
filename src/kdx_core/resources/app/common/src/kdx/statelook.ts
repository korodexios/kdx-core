// The colour and icon of each state. A person may choose the colours, which states show as
// bubbles, and a number or a dot (settings.states, 'kdx ui look --state-color'). The daemon checks
// a colour when it is saved; one that is too faint on the theme shown now gives way to the theme's.
import { prefs } from "./api";
import type { StateChoice } from "./counts";
import { contrast } from "./frame";
import { STATE_ORDER } from "./types";
import type { State } from "./types";

/** The drawing of each state (24 x 24, strokes): a colour never stands alone. */
export const STATE_ICONS: Record<State, string> = {
  error: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 8v5M12 16.5h.01",
  waiting: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2",
  warning: "M12 4l9 16H3zM12 10v4M12 17h.01",
  running: "M8 5l11 7-11 7z",
  ok: "M5 12.5l4.5 4.5L19 7.5",
  done: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM8.5 12.5l2.5 2.5 4.5-5",
};

const INKS = ["#17161c", "#ffffff"]; // the two text colours a bubble can have
let faint: State[] = [];

/** States whose saved colour does not stand out on the theme shown now: the theme's colour shows. */
export const faintStates = (): State[] => faint;

/** The colour a state has now as #rrggbb, whoever set it; "" when the page cannot say. */
export function stateColour(state: State): string {
  const probe = document.createElement("span");
  probe.style.cssText = `display:none;background-color:var(--state-${state})`;
  document.body.append(probe);
  const rgb = /rgba?\((\d+),\s*(\d+),\s*(\d+)/.exec(getComputedStyle(probe).backgroundColor);
  probe.remove();
  return rgb ? `#${rgb.slice(1, 4).map((n) => Number(n).toString(16).padStart(2, "0")).join("")}` : "";
}

/** Put the person's colours over the theme's; a bubble's text takes the ink that reads better. */
export function applyStates(choice: StateChoice = {}): void {
  const root = document.documentElement;
  const panel = getComputedStyle(root).getPropertyValue("--kdx-panel").trim();
  const known = /^#[0-9a-f]{6}$/i.test(panel);
  const colours = choice.colors ?? {};
  faint = STATE_ORDER.filter((state) => known && colours[state] && contrast(colours[state], panel) < 3);
  for (const state of STATE_ORDER) {
    const own = faint.includes(state) ? undefined : colours[state];
    if (own) root.style.setProperty(`--state-${state}`, own);
    else root.style.removeProperty(`--state-${state}`);
    const now = stateColour(state);
    if (now) root.style.setProperty(`--bubble-ink-${state}`, contrast(now, INKS[0]) >= contrast(now, INKS[1]) ? INKS[0] : INKS[1]);
  }
}

function changed<T extends object>(before: T, next: T, stored: T): T {
  const result = { ...stored };
  for (const key of new Set([...Object.keys(before), ...Object.keys(next)]) as Set<keyof T>) {
    if (JSON.stringify(before[key]) === JSON.stringify(next[key])) continue;
    if (next[key] === undefined) delete result[key];
    else result[key] = next[key];
  }
  return result;
}

/** The change to save: only what this page changed, over what the daemon has now. */
export async function stateLookChange(before: StateChoice, next: StateChoice): Promise<Record<string, unknown>> {
  const stored = (await prefs()).settings.states ?? {};
  const clean = changed(before, next, stored);
  clean.colors = changed(before.colors ?? {}, next.colors ?? {}, stored.colors ?? {});
  if (!Object.keys(clean.colors).length) delete clean.colors;
  return { settings: { states: Object.keys(clean).length ? clean : null } };
}
