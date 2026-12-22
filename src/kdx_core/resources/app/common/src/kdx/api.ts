// The control-plane client every app tier shares: one request path, so the auth rules in
// auth.ts hold for JSON calls, the event stream and media alike.
import { authHeaders, hasToken, refuse } from "./auth";
import { emptyPrefs } from "./types";
import type { CommandSpec, Manifest, Me, Prefs, Status } from "./types";

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export interface CallInit {
  method?: string;
  body?: unknown;
  signal?: AbortSignal;
}

/**
 * Send one request to the daemon. A 401 to a request that carried the token header drops that
 * token and tries once more without it, so a valid session cookie answers instead of the stale
 * token shadowing it.
 */
export async function request(path: string, init: CallInit = {}): Promise<Response> {
  const hasBody = init.body !== undefined;
  const send = () =>
    fetch(path, {
      method: init.method ?? "GET",
      headers: { ...authHeaders(), ...(hasBody ? { "Content-Type": "application/json" } : {}) },
      body: hasBody ? JSON.stringify(init.body) : undefined,
      cache: "no-store",
      credentials: "same-origin",
      signal: init.signal,
    });
  const carried = hasToken();
  const response = await send();
  if (response.status !== 401 || !carried) return response;
  refuse();
  return send();
}

export async function api<T>(path: string, init: CallInit = {}): Promise<T> {
  const response = await request(path, init);
  const payload = (await response.json().catch(() => ({}))) as T & { error?: string };
  if (!response.ok) {
    throw new ApiError(response.status, payload.error ?? `HTTP ${response.status}`);
  }
  return payload;
}

const withLocale = (path: string, locale: string) =>
  locale ? `${path}?locale=${encodeURIComponent(locale)}` : path;

export const status = () => api<Status>("/api/v1/status");

export const whoami = () => api<Me>("/api/v1/whoami");

export type Access = "open" | "closed" | "signed-out";

/**
 * Who asks, and what the daemon shows them here. "closed": signed in, but the console's data (the
 * manifest, the daemon's state) is for a higher role or on a port of its own, so a page asks only
 * its own modules' routes. A kept token the daemon no longer knows gives way to the cookie.
 */
export async function access(): Promise<{ me: Me; is: Access }> {
  let me = await whoami();
  if (!me.name && hasToken()) {
    refuse();
    me = await whoami();
  }
  if (me.console !== false) return { me, is: "open" }; // a 401 later still asks to sign in
  return { me, is: me.name ? "closed" : "signed-out" };
}

export const manifest = (locale = "") => api<Manifest>(withLocale("/api/v1/ui/manifest", locale));

export const prefs = async (): Promise<Prefs> => ({ ...emptyPrefs(), ...(await api<Prefs>("/api/v1/ui/prefs")) });

export const savePrefs = async (changes: Record<string, unknown>): Promise<Prefs> => ({
  ...emptyPrefs(),
  ...(await api<Prefs>("/api/v1/ui/prefs", { method: "PATCH", body: changes })),
});

export const catalog = async (): Promise<CommandSpec[]> =>
  (await api<{ commands?: CommandSpec[] }>("/api/v1/ui/catalog")).commands ?? [];

/** The daemon's words in *locale* (empty: it decides); the page says its language to a reader. */
export const messages = async (locale = ""): Promise<Record<string, string>> => {
  const answer = await api<{ locale?: string; messages?: Record<string, string> }>(withLocale("/api/v1/ui/i18n", locale));
  document.documentElement.lang = answer.locale || "en";
  return answer.messages ?? {};
};

/** The languages the daemon has catalogues for (codes like "en", "sk"). */
export const locales = async (): Promise<string[]> =>
  (await api<{ locales?: string[] }>("/api/v1/ui/i18n")).locales ?? ["en"];

/** Read a dotted path ("tasks", "report.rows") out of a JSON answer. */
export function dig(value: unknown, path: string): unknown {
  if (!path) return value;
  return path.split(".").reduce<unknown>((node, key) => {
    return node !== null && typeof node === "object"
      ? (node as Record<string, unknown>)[key]
      : undefined;
  }, value);
}
