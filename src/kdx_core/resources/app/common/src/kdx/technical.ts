// Hashes, ETags, revisions and ids sit in a closed "Technical details" fold, by the rules of the
// built-in shell: a name that matches the core's patterns (the manifest's technical_fields) or the
// panel's own `technical` list, or a value that looks like a hash. What the panel lists in `show`,
// or an admin chose to show to everyone (core.ui.show_fields), always stays in view.
import { api } from "./api";
import type { Manifest } from "./types";

const SHOW_KEY = "core.ui.show_fields";
const ROLES = ["viewer", "contributor", "operator", "admin"];
const PART = /^[A-Za-z0-9_.-]{1,64}$/;

// what every panel may ask about the console it is drawn in: one manifest, one person
const facts = { patterns: [] as string[], show: [] as string[], role: undefined as string | undefined };

/** Remember what the manifest and the sign-in said; the app calls it before it draws a screen. */
export function keepConsole(manifest: Manifest, role: string | undefined): void {
  facts.patterns = manifest.technical_fields?.patterns ?? [];
  facts.show = manifest.technical_fields?.show ?? [];
  facts.role = role;
}

/** May this person do what needs *role*? The daemon checks again; this only greys a button out. */
export const consoleAllows = (role: string): boolean =>
  facts.role === undefined || ROLES.indexOf(facts.role) >= ROLES.indexOf(role);

/** Where the fields are drawn, and what that panel says about them. */
export interface FieldPlace {
  area: string;
  panel: string;
  technical?: string[];
  show?: string[];
}

export type Pairs = [string, unknown][];

// a name pattern with * and ?; case does not matter
const matches = (patterns: string[] | undefined, name: string): boolean =>
  (patterns ?? []).some((pattern) =>
    new RegExp(`^${pattern.replace(/[.+^${}()|[\]\\]/g, "\\$&").replace(/\*/g, ".*").replace(/\?/g, ".")}$`, "i").test(name));

const entryOf = (place: FieldPlace, name: string): string => `${place.area}/${place.panel}:${name}`;

/** 32 or more hex or base64 characters with no word in them; an ETag is read without its quotes. */
export function looksHashed(value: unknown): boolean {
  if (typeof value !== "string") return false;
  const text = value.replace(/^W\//, "").replace(/^"(.*)"$/, "$1");
  if (/^[0-9a-f]{32,}$/i.test(text)) return true;
  if (!/^[A-Za-z0-9+/_.=-]{32,}$/.test(text) || !/\d/.test(text) || !/[a-z]/.test(text) || !/[A-Z]/.test(text)) return false;
  return !text.split(/[-_/.]+/).some((piece) => /^[A-Za-z]{4,}$/.test(piece));
}

/** The fields in view and the folded ones; *all* keeps everything in view (settings.technical). */
export function splitTechnical(place: FieldPlace, pairs: Pairs, all = false): { shown: Pairs; folded: Pairs } {
  const folds = ([name, value]: [string, unknown]) =>
    !all && !matches(place.show, name) && !facts.show.includes(entryOf(place, name)) &&
    (matches(place.technical, name) || matches(facts.patterns, name) || looksHashed(value));
  return { shown: pairs.filter((pair) => !folds(pair)), folded: pairs.filter(folds) };
}

/** Only an admin, and only for a field the setting can name. */
export const mayShowToEveryone = (place: FieldPlace, name: string): boolean =>
  facts.role === "admin" && [place.area, place.panel, name].every((part) => PART.test(part));

/** Keep a field in view for everyone. The list is read fresh, so two admins do not undo each other. */
export async function showToEveryone(place: FieldPlace, name: string): Promise<void> {
  const answer = await api<{ keys?: { key: string; value: unknown }[] }>(`/api/v1/ui/config/schema?group=${SHOW_KEY}`);
  const saved = answer.keys?.find((item) => item.key === SHOW_KEY)?.value;
  const list = Array.isArray(saved) ? (saved as string[]) : facts.show;
  const next = [...new Set([...list, entryOf(place, name)])];
  await api("/api/v1/ui/config/edit", { method: "POST", body: { set: { [SHOW_KEY]: next } } });
  facts.show = next;
}
