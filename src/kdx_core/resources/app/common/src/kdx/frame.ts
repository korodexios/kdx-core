// The frame every app tier draws, without a framework: which areas the ribbon shows (Home,
// one per module, Settings) after the person's own names, order and hiding, the deep link
// (#/<area>/<panel>), the theme and look from /api/v1/ui/theme and /api/v1/ui/prefs, and small
// formatters. The built-in shell (kdx ui) reads the same preferences, so a choice made in one
// front end shows in the other.
import { ApiError, api, dig } from "./api";
import { applyStates } from "./statelook";
import type { CardSpec, Frame, ModuleSpec, Overlay, PanelSpec, Prefs, State } from "./types";

export const HOME = "home";
export const SETTINGS = "settings";

export interface Area {
  id: string;
  title: string;
  icon: string;
  position: "top" | "bottom";
  builtin: boolean;
  panels: PanelSpec[];
  help?: string;
  cards?: CardSpec[];
  /** A route that answers a count per state: the area's bubble on the ribbon. */
  counts?: string;
}

/** A panel the app draws itself (Home, Appearance, Menu); `type` names the component. */
export const builtinPanel = (id: string, type: string, title: string): PanelSpec =>
  ({ id, type, title, help: "", refresh: 0 }) as unknown as PanelSpec;

/**
 * The console shows this app in a panel of its own (the web_app module's embed). The app draws
 * the same manifest, so it leaves that panel out: a page never frames itself.
 */
function withoutThisPage(modules: ModuleSpec[]): ModuleSpec[] {
  const here = window.location.pathname;
  const isHere = (panel: PanelSpec) => panel.type === "embed" && panel.src === here;
  return modules
    .filter((entry) => entry.panels.length === 0 || !entry.panels.every(isHere))
    .map((entry) => ({ ...entry, panels: entry.panels.filter((panel) => !isHere(panel)) }));
}

/** Home's screens: the panel the project named first (core.ui.console_home), then the overview. */
function homePanels(modules: ModuleSpec[], t: (text: string) => string, named = ""): PanelSpec[] {
  const [from, id] = named.split("/");
  const own = modules.find((entry) => entry.module === from)?.panels.find((panel) => panel.id === id);
  const overview = builtinPanel(own?.id === "overview" ? "summary" : "overview", "home", own?.title === t("Overview") ? t("Summary") : t("Overview"));
  return own ? [{ ...own, from }, overview] : [overview];
}

/** The areas as declared: Home first, the modules in manifest order, Settings last. */
export function declaredAreas(modules: ModuleSpec[], t: (text: string) => string, home?: string): Area[] {
  const list: Area[] = [
    { id: HOME, title: t("Home"), icon: "home", position: "top", builtin: true, panels: homePanels(modules, t, home) },
  ];
  withoutThisPage(modules)
    .sort((a, b) => a.order - b.order || a.module.localeCompare(b.module))
    .forEach((entry) =>
      list.push({
        id: entry.module, title: entry.title, icon: entry.icon || "module", position: entry.position ?? "top",
        builtin: false, panels: entry.panels, help: entry.help, cards: entry.cards, counts: entry.counts,
      }),
    );
  // the bottom of the ribbon: modules placed there, then Settings
  list.sort((a, b) => Number(a.position === "bottom") - Number(b.position === "bottom"));
  list.push({
    id: SETTINGS, title: t("Settings"), icon: "settings", position: "bottom", builtin: true,
    panels: [builtinPanel("appearance", "appearance", t("Appearance")), builtinPanel("menu", "menu", t("Menu"))],
  });
  return list;
}

function overlay<T extends { id: string; title: string }>(items: T[], own: (item: T) => Overlay, locked: (item: T) => boolean): T[] {
  return items
    .map((item, index) => ({ item, mine: own(item), index }))
    .filter(({ item, mine }) => !mine.hidden || locked(item))
    .sort((a, b) => (a.mine.order ?? 1000 + a.index) - (b.mine.order ?? 1000 + b.index))
    .map(({ item, mine }) => ({ ...item, title: mine.label || item.title }));
}

/** The areas the ribbon shows: the person's names, order and hiding over the declared list. */
export function visibleAreas(declared: Area[], prefs: Prefs): Area[] {
  return overlay(declared, (area) => prefs.nav[area.id] ?? {}, (area) => area.id === SETTINGS).map((area) => ({
    ...area,
    panels: overlay(area.panels, (panel) => prefs.panels[`${area.id}.${panel.id}`] ?? {}, () => false),
  }));
}

/** What the page draws beside the areas: the second menu ("list"), "chips" above the content, or "". */
export interface Menus {
  kind: Frame["kind"];
  items: "list" | "chips" | "";
}

const CHIPS_AT_MOST = 10; // a longer list stays a list: chips would hide more than they show

/**
 * How many menus the page has, by the rules of the built-in shell (core.ui.frame). The second
 * menu hides while it would hold one item; the person (layout.side_list), else the project
 * (core.ui.side_list), may keep it. On a phone a project without menus gets the row of areas.
 */
export function menusOf(area: Area | undefined, layout: Partial<Prefs["layout"]>, frame: Frame | undefined, phone = false): Menus {
  const wanted = frame?.kind ?? "two";
  const kind = wanted === "none" && phone ? "one" : wanted;
  if (kind === "none" || !area) return { kind, items: "" };
  if ((layout.side_list ?? frame?.side_list) === "always") return { kind, items: "list" };
  const count = area.panels.length;
  if (count < 2) return { kind, items: "" };
  return { kind, items: kind === "two" || count > CHIPS_AT_MOST ? "list" : "chips" };
}

/** Where the app opens: the deep link, else settings.start_area ("last" = where it was left). */
export function startArea(areas: Area[], prefs: Prefs, hash: string): { area: string; panel: string } {
  const route = readRoute(hash);
  if (route && areas.some((area) => area.id === route.area)) return route;
  const wanted = prefs.settings.start_area || HOME;
  const id = wanted === "last" ? prefs.layout.area ?? HOME : wanted;
  return { area: areas.some((area) => area.id === id) ? id : areas[0]?.id ?? HOME, panel: "" };
}

export function readRoute(hash: string): { area: string; panel: string } | null {
  if (!hash.startsWith("#/")) return null;
  try {
    const [area = "", panel = ""] = hash.slice(2).split("/").map((part) => decodeURIComponent(part));
    return area ? { area, panel } : null;
  } catch {
    return null; // a cut or mistyped address opens the start page
  }
}

export const routeOf = (area: string, panel: string): string =>
  `#/${encodeURIComponent(area)}${panel ? `/${encodeURIComponent(panel)}` : ""}`;

/** Write the deep link: a new step for a screen the person opened (Back returns to the one before),
 * the same step for what the app does by itself, such as the screen it starts with. */
export function writeRoute(area: string, panel: string, step = true): void {
  const route = routeOf(area, panel);
  // a reader keeps its open item behind the route
  if (window.location.hash === route || (panel && window.location.hash.startsWith(`${route}/`))) return;
  const url = window.location.pathname + window.location.search + route;
  if (step) window.history.pushState(null, "", url);
  else window.history.replaceState(null, "", url);
}

// ---- theme and look ------------------------------------------------------------------------

interface ThemeAnswer {
  active: string;
  themes: { name: string; source: string }[];
  tokens?: Record<string, string>;
  system?: { light: string; dark: string };
  problems?: string[];
}

/** Load the person's theme and put its --kdx-* tokens on the page; return the theme list. */
export async function loadTheme(): Promise<ThemeAnswer> {
  const listed = await api<ThemeAnswer>("/api/v1/ui/theme");
  let tokens = listed.tokens ?? {};
  if (listed.system) {
    const dark = window.matchMedia?.("(prefers-color-scheme: dark)").matches;
    tokens = (await api<ThemeAnswer>(`/api/v1/ui/theme?name=${encodeURIComponent(dark ? listed.system.dark : listed.system.light)}`)).tokens ?? {};
  }
  Object.entries(tokens).forEach(([name, value]) => document.documentElement.style.setProperty(`--kdx-${name}`, value));
  return listed;
}

/** WCAG 2 contrast ratio of two #rrggbb colours (1 to 21), as 'kdx ui theme check' counts it. */
export function contrast(first: string, second: string): number {
  const lum = (hex: string) =>
    [1, 3, 5]
      .map((at) => parseInt(hex.slice(at, at + 2), 16) / 255)
      .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
      .reduce((sum, c, i) => sum + [0.2126, 0.7152, 0.0722][i] * c, 0);
  const [high, low] = [lum(first), lum(second)].sort((a, b) => b - a);
  return (high + 0.05) / (low + 0.05);
}

/** The person's accent colour, density and text size over the theme (kdx ui look). */
export function applyLook(settings: Prefs["settings"]): void {
  const root = document.documentElement;
  if (/^#[0-9a-f]{6}$/i.test(settings.accent ?? "")) {
    root.style.setProperty("--kdx-accent", settings.accent as string);
    root.style.setProperty("--kdx-on-accent", contrast(settings.accent as string, "#ffffff") >= 4.5 ? "#ffffff" : "#17161c");
  }
  root.classList.toggle("density-compact", settings.density === "compact");
  root.classList.toggle("font-small", settings.font_size === "small");
  root.classList.toggle("font-large", settings.font_size === "large");
  applyStates(settings.states);
}

// ---- small formatters ----------------------------------------------------------------------

export function upTime(seconds: number | undefined): string {
  if (typeof seconds !== "number") return "";
  const s = Math.floor(seconds);
  if (s < 60) return `${s} s`;
  if (s < 3600) return `${Math.floor(s / 60)} min`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min`;
  return `${Math.floor(s / 86400)} d ${Math.floor((s % 86400) / 3600)} h`;
}

/** Move one area up or down in the visible order and return the whole nav order to save. */
export function moveArea(areas: Area[], index: number, step: number): Record<string, Overlay> | null {
  const target = index + step;
  if (target < 0 || target >= areas.length) return null;
  const order = areas.map((area) => area.id);
  [order[index], order[target]] = [order[target], order[index]];
  return Object.fromEntries(order.map((id, at) => [id, { order: at }]));
}

/** A side list in groups: panels with the same heading (a module's 'heading') together. */
export function headed(panels: PanelSpec[]): { heading: string; panels: PanelSpec[] }[] {
  const groups: { heading: string; panels: PanelSpec[] }[] = [];
  panels.forEach((panel) => {
    const heading = panel.heading ?? "";
    const last = groups[groups.length - 1];
    if (last && last.heading === heading) last.panels.push(panel);
    else groups.push({ heading, panels: [panel] });
  });
  return groups;
}

export function fmtBytes(value: unknown): string {
  let size = Number(value);
  if (!Number.isFinite(size)) return "-";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let unit = 0;
  while (size >= 1024 && unit < units.length - 1) {
    size /= 1024;
    unit += 1;
  }
  return `${unit ? size.toFixed(1) : size} ${units[unit]}`;
}

export interface CardValue {
  text: string;
  state?: State;
  /** Nothing in it (0, empty or no value): Home folds it away. */
  zero?: boolean;
  /** Its route failed (a refusal by role is not a failure): Home must not say all is well. */
  unread?: boolean;
}

const HOLDS: Record<string, (value: number, limit: number) => boolean> = {
  ">=": (value, limit) => value >= limit, "<=": (value, limit) => value <= limit,
  ">": (value, limit) => value > limit, "<": (value, limit) => value < limit,
};

function cardState(card: CardSpec, value: unknown): State | undefined {
  const exact = card.states?.[String(value)];
  if (exact || value === null || value === undefined || String(value).trim() === "" || !Number.isFinite(Number(value))) return exact;
  return card.ranges?.find(([sign, limit]) => HOLDS[sign]?.(Number(value), Number(limit)))?.[2];
}

/** What a card shows when its route gives no value. */
export const unreadCard = (reason: unknown): CardValue => ({ text: "-", unread: !(reason instanceof ApiError && reason.status === 403) });

/** Read one Home card's value and the state its declaration gives that value. */
export async function cardValue(card: CardSpec): Promise<CardValue> {
  const value = dig(await api<unknown>(card.source), card.path);
  const text =
    value === null || value === undefined ? "-"
      : card.kind === "bytes" ? fmtBytes(value)
        : card.kind === "duration" ? upTime(Number(value)) || "-"
          : card.kind === "time" ? new Date(Number(value) * 1000).toLocaleString()
            : typeof value === "object" ? JSON.stringify(value) : String(value);
  return { text, state: cardState(card, value), zero: value === 0 || value === "" || value === null || value === undefined };
}
