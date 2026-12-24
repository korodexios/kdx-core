// What a "reader" panel needs besides drawing: its rows, the filter, its answers, the address of the
// open item, and Markdown as DOM nodes (markdown.js is the same file the console uses).
import "./markdown.js";
import "./reader.css";

import { dig } from "./api";
import { routeOf } from "./frame";
import type { PanelSpec, ReaderAction, Scalar, State } from "./types";

/** An address in a text -> "area/panel/item" of this app (`links` of document()). */
export type Links = Record<string, string> | null;

export type Row = Record<string, unknown>;

const STATES: readonly State[] = ["error", "waiting", "warning", "running", "ok", "done"];

/** The whole text as DOM nodes, without a first heading that repeats *title*: never HTML, nothing loaded from outside, only http(s) links and those *links* names. */
export const drawMarkdown = (text: string, title = "", links: Links = null): DocumentFragment =>
  (globalThis as unknown as { kdxMarkdown: { draw(text: string, title: string, links: Links): DocumentFragment } }).kdxMarkdown.draw(text, title, links);

const word = (value: unknown): string => (value === null || value === undefined ? "" : String(value));

/** Column *name* ("title", "by" ...) of a row, as the panel's `item` maps it. */
export const field = (panel: PanelSpec, row: Row, name: "key" | "title" | "note" | "by" | "at" | "state"): unknown =>
  dig(row, panel.item?.[name] ?? (name === "key" ? "id" : name));

export const keyOf = (panel: PanelSpec, row: Row): string => word(field(panel, row, "key"));

export function stateOf(panel: PanelSpec, row: Row): State | "" {
  const value = word(field(panel, row, "state"));
  const named = panel.item?.states?.[value] ?? value;
  return STATES.find((state) => state === named) ?? "";
}

const flat = (text: string): string => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

/** The rows whose title, note, author or state hold *text*; case and accents do not matter. */
export function filtered(panel: PanelSpec, rows: Row[], text: string): Row[] {
  const wanted = flat(text.trim());
  if (!wanted) return rows;
  const names = ["title", "note", "by", "state"] as const;
  return rows.filter((row) => flat(names.map((name) => word(field(panel, row, name))).join("\n")).includes(wanted));
}

/** `{column}` in *template* filled from the row; in a route each value is encoded. */
export const filledFrom = (template: string, row: Row, inRoute = false): string =>
  template.replace(/\{([^{}]+)\}/g, (_, name: string) => {
    const value = word(dig(row, name));
    return inRoute ? encodeURIComponent(value) : value;
  });

export const argsFrom = (action: ReaderAction, row: Row): Record<string, Scalar> =>
  Object.fromEntries(
    Object.entries(action.args).map(([name, value]) => [name, typeof value === "string" ? filledFrom(value, row) : value]),
  );

/** The answers this row offers (`when`): the first that is not dangerous is the main one. */
export function answersFor(panel: PanelSpec, row: Row): { main?: ReaderAction; others: ReaderAction[]; danger: ReaderAction[] } {
  const offered = ((panel.actions ?? []) as ReaderAction[]).filter((action) =>
    Object.entries(action.when ?? {}).every(([column, values]) => values.includes(word(dig(row, column)))),
  );
  const [main, ...others] = offered.filter((action) => !action.danger);
  return { main, others, danger: offered.filter((action) => action.danger) };
}

/** What an answer says once it is done: its sentence, or the one for this result (`SUCCESS` for a plain end). */
export function doneWords(action: ReaderAction, outcome: string | undefined, fallback: string): string {
  if (typeof action.done === "string" && action.done) return action.done;
  const own = typeof action.done === "object" ? action.done[outcome || "SUCCESS"] : "";
  return own || (outcome ? `${fallback} (${outcome})` : fallback);
}

/** Why a command was refused: the lines it marked "[!]", else its last words. */
export function reasonIn(output: string): string {
  const lines = output.split("\n").map((line) => line.trim()).filter(Boolean);
  const marked = lines.filter((line) => line.startsWith("[!]")).map((line) => line.slice(3).trim());
  return (marked.length ? marked.slice(0, 2) : lines.slice(-3)).join(" ").slice(0, 400);
}

export interface ReaderText {
  text: string;
  kind: "markdown" | "text";
  warning: string;
  title: string; // of an item opened by its address
  links: Links;
}

/** The answer of the detail route: the text itself, or { text, kind, warning }. */
export function textOf(panel: PanelSpec, payload: unknown): ReaderText {
  const found = dig(payload, panel.detail?.path ?? "");
  const answer = (found !== null && typeof found === "object" ? found : { text: found }) as Partial<ReaderText>;
  const kind = answer.kind ?? panel.detail?.kind;
  return { text: word(answer.text), kind: kind === "markdown" ? kind : "text", warning: word(answer.warning), title: word(answer.title), links: answer.links ?? null };
}

// ---- the address of an item: #/<area>/<panel>/<item> ------------------------------------------

export function itemInAddress(area: string, panel: string): string {
  const base = `${routeOf(area, panel)}/`;
  if (!window.location.hash.startsWith(base)) return "";
  try {
    return decodeURIComponent(window.location.hash.slice(base.length));
  } catch {
    return ""; // a cut or mistyped address
  }
}

/** Put *key* in the address; *push* makes a step the browser's Back returns from. */
export function writeItem(area: string, panel: string, key: string, push: boolean): void {
  const route = routeOf(area, panel) + (key ? `/${encodeURIComponent(key)}` : "");
  if (window.location.hash === route) return;
  const url = window.location.pathname + window.location.search + route;
  if (push) window.history.pushState({ kdxItem: true }, "", url);
  else window.history.replaceState(window.history.state, "", url);
}

/** True when the last step in the browser opened an item, so Back leads to the list. */
export const openedByStep = (): boolean => (window.history.state as { kdxItem?: boolean } | null)?.kdxItem === true;
