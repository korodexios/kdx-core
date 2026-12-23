import { afterEach, beforeEach, expect, test, vi } from "vitest";

// auth.ts keeps its state in the module: every test loads a fresh copy.
async function load() {
  vi.resetModules();
  const auth = await import("./auth");
  const api = await import("./api");
  return { auth, api };
}

type Reply = { status: number; body?: unknown };
let calls: { url: string; headers: Record<string, string>; method: string }[] = [];

function serve(route: (url: string, headers: Record<string, string>) => Reply) {
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit = {}) => {
      const headers = (init.headers ?? {}) as Record<string, string>;
      calls.push({ url: String(url), headers, method: init.method ?? "GET" });
      const reply = route(String(url), headers);
      return new Response(JSON.stringify(reply.body ?? {}), { status: reply.status });
    }),
  );
}

const policy = (cookie: boolean) => ({ status: 200, body: { token_store: "always", ttl_seconds: 0, cookie } });

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  history.replaceState(null, "", "/app/");
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  document.body.replaceChildren();
});

test("no token: no header at all, not an empty one", async () => {
  serve((url) => (url.endsWith("token-policy") ? policy(false) : { status: 200, body: { ok: true } }));
  const { auth, api } = await load();
  expect(await auth.initAuth()).toBe("none");
  await api.api("/api/v1/status");
  const last = calls[calls.length - 1];
  expect(last.headers).not.toHaveProperty(auth.TOKEN_HEADER);
});

test("a stale kept token is dropped after a 401 and the cookie answers the retry", async () => {
  localStorage.setItem("kdx-console-token", JSON.stringify({ token: "old", exp: 0 }));
  serve((url, headers) => {
    if (url.endsWith("token-policy")) return policy(true);
    if (url.endsWith("/api/v1/status")) {
      return headers["X-Kdx-Token"] ? { status: 401, body: { error: "bad token" } } : { status: 200, body: { app: { state: "running" } } };
    }
    return { status: 200 };
  });
  const { auth, api } = await load();
  expect(await auth.initAuth()).toBe("token");
  const reply = await api.api<{ app: { state: string } }>("/api/v1/status");
  expect(reply.app.state).toBe("running");
  const status = calls.filter((call) => call.url.endsWith("/api/v1/status"));
  expect(status.map((call) => call.headers["X-Kdx-Token"] ?? "")).toEqual(["old", ""]);
  expect(localStorage.getItem("kdx-console-token")).toBeNull();
  expect(auth.mode()).toBe("cookie");
  await api.api("/api/v1/status");
  expect(calls[calls.length - 1].headers).not.toHaveProperty("X-Kdx-Token"); // never sent again
});

test("a refused request without a header is not retried", async () => {
  serve((url) => (url.endsWith("token-policy") ? policy(false) : { status: 401, body: { error: "no" } }));
  const { auth, api } = await load();
  await auth.initAuth();
  await expect(api.api("/api/v1/status")).rejects.toMatchObject({ status: 401 });
  expect(calls.filter((call) => call.url.endsWith("/api/v1/status"))).toHaveLength(1);
});

test("the one-time code of a sign-in link is traded for the session and leaves the address", async () => {
  localStorage.setItem("kdx-console-token", JSON.stringify({ token: "old", exp: 0 }));
  history.replaceState(null, "", "/app/#login=one-time");
  serve((url) => (url.endsWith("token-policy") ? policy(true) : { status: 200, body: { authenticated: true } }));
  const { auth } = await load();
  expect(await auth.initAuth()).toBe("cookie");
  expect(calls.find((call) => call.url === auth.LOGIN_URL)?.method).toBe("POST");
  expect(window.location.hash).toBe("");
  expect(localStorage.getItem("kdx-console-token")).toBeNull();
});

test("a spent sign-in link signs nobody in and still leaves the address", async () => {
  history.replaceState(null, "", "/app/#login=spent");
  serve((url) => (url.endsWith("token-policy") ? policy(true) : { status: 401, body: { error: "spent" } }));
  const { auth } = await load();
  expect(await auth.initAuth()).toBe("none");
  expect(window.location.hash).toBe("");
});

test("#token= is read once and removed from the address", async () => {
  history.replaceState(null, "", "/app/?x=1#token=abc&tab=queue");
  serve((url) => (url.endsWith("token-policy") ? policy(false) : { status: 200 }));
  const { auth } = await load();
  expect(await auth.initAuth()).toBe("token");
  expect(window.location.hash).toBe("#tab=queue");
  expect(window.location.search).toBe("?x=1");
  expect(auth.authHeaders()).toEqual({ "X-Kdx-Token": "abc" });
});

test("with cookie sessions a typed token becomes the cookie and nothing readable stays", async () => {
  serve((url) => (url.endsWith("token-policy") ? policy(true) : { status: 200 }));
  const { auth } = await load();
  await auth.initAuth();
  expect(await auth.signIn("secret")).toBe("cookie");
  const post = calls.find((call) => call.method === "POST");
  expect(post?.url).toBe(auth.SESSION_URL);
  expect(post?.headers["X-Kdx-Token"]).toBe("secret");
  expect(localStorage.getItem("kdx-console-token")).toBeNull();
  expect(auth.authHeaders()).toEqual({});
});

function frame(): HTMLIFrameElement {
  const element = document.createElement("iframe");
  document.body.append(element);
  return element;
}

test("framed: one ask outstanding, wrong senders ignored, cookie answer understood", async () => {
  serve(() => ({ status: 200 }));
  const { auth } = await load();
  const host = frame().contentWindow as Window;
  const stranger = frame().contentWindow as Window;
  vi.spyOn(window, "parent", "get").mockReturnValue(host);
  const asked = vi.spyOn(host, "postMessage");
  const first = auth.askHost(1000);
  const second = auth.askHost(1000);
  expect(second).toBe(first);
  expect(asked).toHaveBeenCalledTimes(1);
  expect(asked).toHaveBeenCalledWith({ type: auth.EMBED_READY }, window.location.origin);
  const answer = { type: auth.EMBED_TOKEN, version: 1, token: "", cookie: true };
  window.dispatchEvent(new MessageEvent("message", { data: answer, origin: window.location.origin, source: stranger }));
  window.dispatchEvent(new MessageEvent("message", { data: answer, origin: "http://evil.test", source: host }));
  window.dispatchEvent(new MessageEvent("message", { data: answer, origin: window.location.origin, source: host }));
  expect(await first).toEqual({ token: "", cookie: true });
  expect(auth.acceptAnswer({ token: "", cookie: true })).toBe("cookie");
});

test("framed: an empty answer without cookie means signed out; a refused token is not taken again", async () => {
  serve((_url, headers) => (headers["X-Kdx-Token"] ? { status: 401 } : { status: 200 }));
  const { auth, api } = await load();
  const host = frame().contentWindow as Window;
  vi.spyOn(window, "parent", "get").mockReturnValue(host);
  const reply = (token: string, cookie: boolean) =>
    window.dispatchEvent(new MessageEvent("message", {
      data: { type: auth.EMBED_TOKEN, token, cookie }, origin: window.location.origin, source: host,
    }));
  let pending = auth.askHost(1000);
  reply("", false);
  expect(auth.acceptAnswer((await pending)!)).toBe("none");
  pending = auth.askHost(1000);
  reply("bad", false);
  auth.acceptAnswer((await pending)!);
  await api.request("/api/v1/status"); // 401 with the header: "bad" is refused
  pending = auth.askHost(1000);
  reply("bad", false);
  expect(await pending).toEqual({ token: "", cookie: false });
});

test("the host answers only its own frame, with protocol v1", async () => {
  serve((url) => (url.endsWith("token-policy") ? policy(false) : { status: 200 }));
  history.replaceState(null, "", "/app/#token=t1");
  const { auth } = await load();
  await auth.initAuth();
  const own = frame();
  const other = frame();
  const sent = vi.spyOn(own.contentWindow as Window, "postMessage");
  const stop = auth.serveEmbed(own);
  const ask = { type: auth.EMBED_READY };
  window.dispatchEvent(new MessageEvent("message", { data: ask, origin: window.location.origin, source: other.contentWindow }));
  expect(sent).not.toHaveBeenCalled();
  window.dispatchEvent(new MessageEvent("message", { data: ask, origin: window.location.origin, source: own.contentWindow }));
  expect(sent).toHaveBeenCalledWith(
    { type: auth.EMBED_TOKEN, version: 1, token: "t1", cookie: false },
    window.location.origin,
  );
  stop();
});

// ---- the password sign-in ---------------------------------------------------------------------

type Sent = { url: string; method: string; body: string; credentials?: string; headers: Record<string, string> };

function serveJson(route: (sent: Sent) => Reply & { headers?: Record<string, string> }) {
  const sent: Sent[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit = {}) => {
      const item: Sent = {
        url: String(url),
        method: init.method ?? "GET",
        body: String(init.body ?? ""),
        credentials: init.credentials,
        headers: (init.headers ?? {}) as Record<string, string>,
      };
      sent.push(item);
      const reply = route(item);
      return new Response(JSON.stringify(reply.body ?? {}), { status: reply.status, headers: reply.headers });
    }),
  );
  return sent;
}

test("signInInfo reads the public route and falls back to offering everything", async () => {
  const { auth } = await load();
  serveJson(() => ({
    status: 200,
    body: { methods: ["link"], setup_needed: true, setup_needs_code: true, secure: false, local: true, public_url: "", strict_refuses_http: false },
  }));
  expect(await auth.signInInfo()).toMatchObject({ methods: ["link"], setup_needed: true, setup_needs_code: true });
  serveJson(() => ({ status: 500 }));
  const offer = await auth.signInInfo();
  expect(offer.methods).toEqual(["password", "link", "token"]);
  expect(offer.setup_needed).toBe(false);
});

test("signInWithPassword sends a JSON body with the cookie on, nothing in the address or storage", async () => {
  const sent = serveJson(() => ({ status: 200, body: { ok: true } }));
  const { auth } = await load();
  await auth.signInWithPassword("ann", "s3cret-pass", true);
  const post = sent[0];
  expect(post.url).toBe("/api/v1/ui/password-login");
  expect(post.method).toBe("POST");
  expect(JSON.parse(post.body)).toEqual({ name: "ann", password: "s3cret-pass", remember: true });
  expect(post.credentials).toBe("same-origin");
  expect(post.url).not.toContain("s3cret");
  expect(JSON.stringify({ ...localStorage })).not.toContain("s3cret");
  expect(JSON.stringify({ ...sessionStorage })).not.toContain("s3cret");
  expect(auth.mode()).toBe("cookie");
});

test("a wrong password rejects with the server's own words; a 429 carries the wait", async () => {
  const { auth } = await load();
  serveJson(() => ({ status: 401, body: { error: "wrong name or password" } }));
  await expect(auth.signInWithPassword("ann", "x", false)).rejects.toMatchObject({
    status: 401,
    message: "wrong name or password",
  });
  expect(auth.mode()).toBe("none");
  serveJson(() => ({ status: 429, body: { error: "too many wrong tries", retry_after: 12 } }));
  await expect(auth.signInWithPassword("ann", "x", false)).rejects.toMatchObject({ status: 429, wait: 12 });
});

test("createFirstAccount sends the code only when given and returns the token", async () => {
  const { auth } = await load();
  let sent = serveJson(() => ({ status: 201, body: { user: "ann", role: "admin", token: "tok" } }));
  expect(await auth.createFirstAccount("ann", "long-enough-pw")).toEqual({ token: "tok" });
  expect(JSON.parse(sent[0].body)).toEqual({ name: "ann", password: "long-enough-pw" });
  expect(sent[0].url).toBe("/api/v1/ui/setup");
  sent = serveJson(() => ({ status: 201, body: { token: "t2" } }));
  await auth.createFirstAccount("ann", "long-enough-pw", "123456");
  expect(JSON.parse(sent[0].body)).toEqual({ name: "ann", password: "long-enough-pw", code: "123456" });
  serveJson(() => ({ status: 403, body: { error: "the setup code is wrong or missing" } }));
  await expect(auth.createFirstAccount("ann", "long-enough-pw", "1")).rejects.toMatchObject({ status: 403 });
});

test("changePassword posts old and new with the session and rejects with the server text", async () => {
  history.replaceState(null, "", "/app/#token=t1");
  const sent = serveJson((item) => (item.url.endsWith("token-policy") ? policy(false) : { status: 200 }));
  const { auth } = await load();
  await auth.initAuth();
  await auth.changePassword("old-pass-1", "new-pass-22");
  const post = sent.find((item) => item.url === "/api/v1/ui/password");
  expect(JSON.parse(post?.body ?? "{}")).toEqual({ old: "old-pass-1", new: "new-pass-22" });
  expect(post?.credentials).toBe("same-origin");
  expect(post?.headers["X-Kdx-Token"]).toBe("t1");
  serveJson(() => ({ status: 401, body: { error: "wrong password" } }));
  await expect(auth.changePassword("x", "y")).rejects.toMatchObject({ message: "wrong password" });
});
