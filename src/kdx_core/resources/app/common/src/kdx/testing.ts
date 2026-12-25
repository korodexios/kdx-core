// A made-up daemon for the tests of the screens: one module "shop" with counts, a table with
// states, row buttons and technical fields. It keeps what the page saves and runs, by request.
import { vi } from "vitest";

const HASH = "9f86d081884c7d659a2feaa0c55ad015";
const arg = (dest: string, over: object = {}) =>
  ({ dest, flags: [`--${dest}`], positional: false, kind: "str", action: null, nargs: null, choices: [], default: null, required: false, help: "", ...over });
const command = (path: string, args: object[], over: object = {}) =>
  ({ path, help: "", module: "shop", remote: true, danger: false, role: "operator", args, ...over });
const button = (id: string, label: string, path: string, over: object = {}) =>
  ({ id, label, command: path, args: { order: "{id}" }, confirm: false, danger: false, ...over });

export const orders = [
  { id: "o1", customer: "Ann", state: "new", at: 300 },
  { id: "o2", customer: "Bob", state: "sent", at: 200 },
  { id: "o3", customer: "Cid", state: "lost", at: 100 },
];

const table = {
  id: "orders", type: "table", title: "Orders", help: "", refresh: 0, source: "/api/v1/shop/orders", path: "orders",
  counts: "/api/v1/shop/counts",
  columns: [{ key: "customer", label: "Customer" }, { key: "state", label: "State", kind: "chip" }],
  status: { column: "state", since: "at", map: { new: "waiting", sent: "done", lost: "error" } },
  detail: { source: "/api/v1/shop/order?id={id}", path: "order" },
  actions: [
    button("ship", "Ship", "shop ship", { when: { state: ["new"] } }),
    button("drop", "Drop", "shop drop", { danger: true, when: { state: ["lost"] } }),
    button("note", "Add a note", "shop note", { form: true, fields: { text: { kind: "textarea", label: "Your note" } } }),
    button("pin", "Set a PIN", "shop pin", { secret: "pin", when: { state: ["sent"] } }),
  ],
};
const facts = { id: "facts", type: "keyvalue", title: "Facts", help: "", refresh: 0, source: "/api/v1/shop/facts", path: "", show: ["shelf_id"] };

function patch(target: Record<string, unknown>, change: Record<string, unknown>): void {
  for (const [key, value] of Object.entries(change)) {
    if (key === "__proto__" || key === "constructor") continue;
    if (value === null) delete target[key];
    else if (typeof value !== "object" || Array.isArray(value)) target[key] = value;
    else patch((target[key] ??= {}) as Record<string, unknown>, value as Record<string, unknown>);
  }
}

/** Put the daemon behind fetch. `prefs` is what it has saved, `ran` the commands, `refuse` a refusal of the next save. */
export function fakeDaemon(role = "admin") {
  const daemon = {
    prefs: { nav: {}, panels: {}, values: {}, defaults: {}, settings: {}, layout: {} } as Record<string, Record<string, unknown>>,
    ran: [] as { command: string; args: Record<string, unknown> }[],
    edits: [] as unknown[],
    refuse: "",
    counts: { waiting: 1, error: 2, ok: 7 } as Record<string, number>,
  };
  const answers: Record<string, () => unknown> = {
    "/api/v1/status": () => ({ app: { state: "running", version: "1.0.0", uptime_seconds: 75 }, modules: { total: 1 } }),
    "/api/v1/whoami": () => ({ name: "owner", role }),
    "/api/v1/ui/theme": () => ({ active: "light", themes: [{ name: "light", source: "builtin" }], tokens: { panel: "#ffffff" } }),
    "/api/v1/ui/prefs": () => daemon.prefs,
    "/api/v1/ui/i18n": () => ({ messages: {} }),
    "/api/v1/ui/catalog": () => ({
      commands: [
        command("shop ship", [arg("order")]),
        command("shop drop", [arg("order")]),
        command("shop note", [arg("order", { required: true }), arg("text", { required: true })]),
        command("shop pin", [arg("order"), arg("pin", { secret: true })]),
      ],
    }),
    "/api/v1/ui/manifest": () => ({
      version: 1, locale: "en", issues: [], technical_fields: { patterns: ["*_id", "etag"], show: [] },
      modules: [{ module: "shop", title: "Shop", icon: "", order: 1, panels: [table, facts] }],
    }),
    "/api/v1/shop/orders": () => ({ orders }),
    "/api/v1/shop/order": () => ({ order: { customer: "Ann", note: "By the door", etag: "e1", sum: HASH } }),
    "/api/v1/shop/facts": () => ({ rack: "B", batch_id: 7, shelf_id: 3 }),
    "/api/v1/shop/counts": () => daemon.counts,
    "/api/v1/ui/config/schema": () => ({ keys: [{ key: "core.ui.show_fields", value: [] }] }),
    "/api/v1/jobs": () => ({ state: "done", output: "it went well" }),
  };
  const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    const path = String(url).split("?")[0];
    const body = init.body ? JSON.parse(String(init.body)) : {};
    if (init.method === "PATCH") {
      if (daemon.refuse) return reply({ error: daemon.refuse }, 400);
      daemon.prefs = structuredClone(daemon.prefs);
      patch(daemon.prefs, body);
      // a kept state look is replaced as a whole, as the daemon does it
      if (body.settings?.states) daemon.prefs.settings.states = body.settings.states;
      return reply(daemon.prefs);
    }
    if (path === "/api/v1/rpc") {
      daemon.ran.push({ command: body.command, args: body.args });
      return reply({ ok: true, job: { id: "j1" } });
    }
    if (path === "/api/v1/ui/config/edit") {
      daemon.edits.push(body);
      return reply({ ok: true });
    }
    return path in answers ? reply(answers[path]()) : reply({ error: "not found" }, 404);
  }));
  return daemon;
}
