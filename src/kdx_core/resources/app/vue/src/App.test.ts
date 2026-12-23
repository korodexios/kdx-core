import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import App from "./App.vue";

const answers: Record<string, unknown> = {
  "/api/v1/status": { app: { state: "running", version: "1.0.0", uptime_seconds: 75 }, modules: { total: 2 } },
  "/api/v1/whoami": { name: "owner", role: "admin" },
  "/api/v1/ui/theme": { active: "light", themes: [{ name: "light", source: "builtin" }], tokens: { bg: "#ffffff" } },
  "/api/v1/ui/prefs": { nav: {}, panels: {}, values: {}, defaults: {}, settings: {} },
  "/api/v1/ui/catalog": { commands: [] },
  "/api/v1/ui/i18n": { messages: {} },
  "/api/v1/ui/manifest": {
    version: 1,
    locale: "en",
    issues: [],
    modules: [
      {
        module: "demo",
        title: "Demo",
        icon: "",
        order: 1,
        help: "Demo rows.",
        cards: [{ id: "count", label: "Rows", source: "/api/v1/demo", path: "items.length", opens: "rows" }],
        panels: [
          {
            id: "rows",
            type: "table",
            title: "Rows",
            help: "",
            refresh: 0,
            source: "/api/v1/demo",
            path: "items",
            columns: [{ key: "name", label: "Name" }],
            terminal: "demo rows --json",
          },
        ],
      },
    ],
  },
  "/api/v1/demo": { items: [{ name: "alpha" }, { name: "beta" }] },
};

beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      const key = String(url).split("?")[0];
      return new Response(JSON.stringify(answers[key] ?? {}), {
        status: key in answers ? 200 : 404,
        headers: { "Content-Type": "application/json" },
      });
    }),
  );
});

afterEach(() => vi.unstubAllGlobals());

test("draws the frame: Home first, a module area with its screen, the status bar", async () => {
  window.location.hash = "";
  const wrapper = mount(App);
  for (let i = 0; i < 4; i += 1) await flushPromises();
  const areas = wrapper.findAll("[data-area]").map((node) => node.attributes("data-area"));
  expect(areas).toEqual(["home", "demo", "settings"]);
  expect(wrapper.get('[data-area="home"]').attributes("aria-current")).toBe("page");
  expect(wrapper.get('[data-testid="state"]').text()).toContain("running");
  expect(wrapper.get(".statusbar").text()).toContain("owner · admin");
  expect(wrapper.get(".statusbar").text()).toContain("1 min");
  // the module's Home card shows its value and opens its panel
  await flushPromises();
  expect(wrapper.get('[data-card="demo.count"]').text()).toContain("2");
  await wrapper.get('[data-card="demo.count"]').trigger("click");
  for (let i = 0; i < 3; i += 1) await flushPromises();
  expect(wrapper.text()).toContain("demo rows --json");
  await wrapper.get('[data-area="home"]').trigger("click");
  await flushPromises();
  await wrapper.get('[data-area="demo"]').trigger("click");
  for (let i = 0; i < 3; i += 1) await flushPromises();
  // one screen in the area: no second menu that would hold a single line
  expect(wrapper.find("aside.side").exists()).toBe(false);
  expect(wrapper.get("main h1").text()).toBe("Rows");
  expect(wrapper.text()).toContain("alpha");
  expect(wrapper.text()).toContain("beta");
  expect(window.location.hash).toBe("#/demo/rows");
});

test("the person's names and hidden areas from the shared preferences apply", async () => {
  answers["/api/v1/ui/prefs"] = {
    nav: { demo: { label: "Mine" }, home: { hidden: true }, settings: { hidden: true } },
    panels: {}, values: {}, defaults: {}, settings: {}, layout: { ribbon: "icons" },
  };
  window.location.hash = "";
  const wrapper = mount(App);
  for (let i = 0; i < 4; i += 1) await flushPromises();
  // Settings can never be hidden: it is the way back
  expect(wrapper.findAll("[data-area]").map((node) => node.text())).toEqual(["MMine", "SSettings"]);
  expect(wrapper.get(".ribbon").classes()).not.toContain("labels");
  answers["/api/v1/ui/prefs"] = { nav: {}, panels: {}, values: {}, defaults: {}, settings: {} };
});

test("below the console's role the app asks for no console data and says so", async () => {
  answers["/api/v1/whoami"] = { name: "vera", role: "viewer", console: false, home: "/app/" };
  window.location.hash = "";
  const wrapper = mount(App);
  for (let i = 0; i < 4; i += 1) await flushPromises();
  expect(wrapper.text()).toContain("There is nothing here for you yet.");
  expect(wrapper.text()).not.toContain("offline");
  const asked = vi.mocked(fetch).mock.calls.map(([url]) => String(url).split("?")[0]);
  expect(asked).not.toContain("/api/v1/ui/manifest");
  expect(asked).not.toContain("/api/v1/status");
  await wrapper.get('[data-area="settings"]').trigger("click");
  await flushPromises();
  expect(wrapper.text()).not.toContain("There is nothing here for you yet.");
});

test("on a port without the console a person who is not signed in gets the sign-in form", async () => {
  answers["/api/v1/whoami"] = { name: null, role: null, console: false, home: "/app/" };
  const wrapper = mount(App);
  for (let i = 0; i < 4; i += 1) await flushPromises();
  expect(wrapper.find('input[aria-label="Password"]').exists()).toBe(true);
  answers["/api/v1/whoami"] = { name: "owner", role: "admin" };
});

test("a refused session shows the sign-in form instead of an error", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify({ error: "token rejected" }), { status: 401 })),
  );
  const wrapper = mount(App);
  await flushPromises();
  expect(wrapper.find('input[aria-label="Token"]').exists()).toBe(true);
});

// A fetch that answers the sign-in routes and refuses the rest; every body it received is kept.
function lockedDaemon(info: Record<string, unknown>, loginStatus = 200) {
  const sent: { url: string; body: string; credentials?: string }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit = {}) => {
      sent.push({ url: String(url), body: String(init.body ?? ""), credentials: init.credentials });
      if (String(url).endsWith("/ui/sign-in")) return new Response(JSON.stringify(info), { status: 200 });
      if (String(url).endsWith("/ui/password-login")) {
        const body = loginStatus === 200 ? {} : { error: "wrong name or password" };
        return new Response(JSON.stringify(body), { status: loginStatus });
      }
      if (String(url).endsWith("/ui/setup")) return new Response(JSON.stringify({ token: "tok" }), { status: 201 });
      return new Response(JSON.stringify({ error: "token rejected" }), { status: 401 });
    }),
  );
  return sent;
}

const offer = { methods: ["password", "link", "token"], setup_needed: false, setup_needs_code: false, secure: true, local: true, public_url: "", strict_refuses_http: false };

test("the sign-in form takes a name and a password and shows the server's text on a refusal", async () => {
  const sent = lockedDaemon(offer, 401);
  const wrapper = mount(App);
  for (let i = 0; i < 3; i += 1) await flushPromises();
  await wrapper.get('input[aria-label="Your name"]').setValue("ann");
  await wrapper.get('input[aria-label="Password"]').setValue("<b>pw</b>-secret");
  await wrapper.get("form.password").trigger("submit");
  await flushPromises();
  const login = sent.find((item) => item.url.endsWith("/ui/password-login"));
  expect(JSON.parse(login?.body ?? "{}")).toEqual({ name: "ann", password: "<b>pw</b>-secret", remember: true });
  expect(login?.url).not.toContain("secret");
  expect(wrapper.get('[role="alert"]').text()).toBe("wrong name or password");
  expect(wrapper.find('[role="alert"] b').exists()).toBe(false);
});

test("with no account yet the first-account form asks for the code only when told to", async () => {
  const sent = lockedDaemon({ ...offer, setup_needed: true, setup_needs_code: true });
  const wrapper = mount(App);
  for (let i = 0; i < 3; i += 1) await flushPromises();
  expect(wrapper.find("form.password").exists()).toBe(false);
  await wrapper.get('input[aria-label="Your name"]').setValue("ann");
  await wrapper.get('input[aria-label="Password"]').setValue("long-enough-pw");
  await wrapper.get('input[aria-label="Password again"]').setValue("long-enough-pw");
  await wrapper.get('input[aria-label="Setup code"]').setValue("123456");
  await wrapper.get("form.setup").trigger("submit");
  await flushPromises();
  const setup = sent.find((item) => item.url.endsWith("/ui/setup"));
  expect(JSON.parse(setup?.body ?? "{}")).toEqual({ name: "ann", password: "long-enough-pw", code: "123456" });
});
