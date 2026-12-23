import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { App } from "./App";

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
  const { container } = render(<App />);
  expect(await screen.findByTestId("state")).toHaveTextContent("running");
  await screen.findByText("owner · admin");
  const areas = () => [...container.querySelectorAll("[data-area]")].map((node) => node.getAttribute("data-area"));
  expect(areas()).toEqual(["home", "demo", "settings"]);
  expect(container.querySelector('[data-area="home"]')).toHaveAttribute("aria-current", "page");
  expect(container.querySelector(".statusbar")).toHaveTextContent("1 min");
  // the module's Home card shows its value and opens its panel
  await waitFor(() => expect(container.querySelector('[data-card="demo.count"]')).toHaveTextContent("2"));
  fireEvent.click(container.querySelector('[data-card="demo.count"]') as HTMLElement);
  expect(await screen.findByText("demo rows --json")).toBeInTheDocument();
  fireEvent.click(container.querySelector('[data-area="home"]') as HTMLElement);
  fireEvent.click(container.querySelector('[data-area="demo"]') as HTMLElement);
  expect(await screen.findByText("alpha")).toBeInTheDocument();
  expect(screen.getByText("beta")).toBeInTheDocument();
  // one screen in the area: no second menu that would hold a single line
  expect(container.querySelector("aside.side")).toBeNull();
  expect(container.querySelector("main h1")).toHaveTextContent("Rows");
  expect(window.location.hash).toBe("#/demo/rows");
});

test("the person's names and hidden areas from the shared preferences apply", async () => {
  answers["/api/v1/ui/prefs"] = {
    nav: { demo: { label: "Mine" }, home: { hidden: true }, settings: { hidden: true } },
    panels: {}, values: {}, defaults: {}, settings: {}, layout: { ribbon: "icons" },
  };
  window.location.hash = "";
  const { container } = render(<App />);
  // Settings can never be hidden: it is the way back
  expect(await screen.findByTitle("Mine")).toBeInTheDocument();
  expect([...container.querySelectorAll("[data-area]")].map((node) => node.textContent)).toEqual(["MMine", "SSettings"]);
  expect(container.querySelector(".ribbon")).not.toHaveClass("labels");
  answers["/api/v1/ui/prefs"] = { nav: {}, panels: {}, values: {}, defaults: {}, settings: {} };
});

test("below the console's role the app asks for no console data and says so", async () => {
  answers["/api/v1/whoami"] = { name: "vera", role: "viewer", console: false, home: "/app/" };
  window.location.hash = "";
  const { container } = render(<App />);
  await screen.findByText("There is nothing here for you yet.");
  expect(container.textContent).not.toContain("offline");
  const asked = vi.mocked(fetch).mock.calls.map(([url]) => String(url).split("?")[0]);
  expect(asked).not.toContain("/api/v1/ui/manifest");
  expect(asked).not.toContain("/api/v1/status");
  fireEvent.click(container.querySelector('[data-area="settings"]') as HTMLElement);
  await waitFor(() => expect(screen.queryByText("There is nothing here for you yet.")).toBeNull());
});

test("on a port without the console a person who is not signed in gets the sign-in form", async () => {
  answers["/api/v1/whoami"] = { name: null, role: null, console: false, home: "/app/" };
  render(<App />);
  await screen.findByLabelText("Password");
  answers["/api/v1/whoami"] = { name: "owner", role: "admin" };
});

test("a refused session shows the sign-in form instead of an error", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify({ error: "token rejected" }), { status: 401 })),
  );
  render(<App />);
  expect(await screen.findByLabelText("Token")).toBeInTheDocument();
});

// A fetch that answers the sign-in routes and refuses the rest; every body it received is kept.
function lockedDaemon(info: Record<string, unknown>, loginStatus = 200) {
  const sent: { url: string; body: string }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit = {}) => {
      sent.push({ url: String(url), body: String(init.body ?? "") });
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
  const { container } = render(<App />);
  fireEvent.change(await screen.findByLabelText("Your name"), { target: { value: "ann" } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "<b>pw</b>-secret" } });
  fireEvent.submit(container.querySelector("form.password") as HTMLFormElement);
  const alert = await screen.findByRole("alert");
  const login = sent.find((item) => item.url.endsWith("/ui/password-login"));
  expect(JSON.parse(login?.body ?? "{}")).toEqual({ name: "ann", password: "<b>pw</b>-secret", remember: true });
  expect(login?.url).not.toContain("secret");
  expect(alert.textContent).toBe("wrong name or password");
  expect(alert.querySelector("b")).toBeNull();
});

test("with no account yet the first-account form asks for the code only when told to", async () => {
  const sent = lockedDaemon({ ...offer, setup_needed: true, setup_needs_code: true });
  const { container } = render(<App />);
  fireEvent.change(await screen.findByLabelText("Setup code"), { target: { value: "123456" } });
  expect(container.querySelector("form.password")).toBeNull();
  fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "ann" } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "long-enough-pw" } });
  fireEvent.change(screen.getByLabelText("Password again"), { target: { value: "long-enough-pw" } });
  fireEvent.submit(container.querySelector("form.setup") as HTMLFormElement);
  await waitFor(() => expect(sent.some((item) => item.url.endsWith("/ui/setup"))).toBe(true));
  const setup = sent.find((item) => item.url.endsWith("/ui/setup"));
  expect(JSON.parse(setup?.body ?? "{}")).toEqual({ name: "ann", password: "long-enough-pw", code: "123456" });
});
