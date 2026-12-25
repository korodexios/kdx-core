// What a page of the project needs from the daemon, without a build:
//
//     <script type="module">
//       import { connect, api, file, run, markdown } from "/api/v1/ui/client.js";
//       const me = await connect();               // {name, role}, or null: nobody is signed in
//       const { items } = await api("/api/v1/desk/notes");
//       const said = await run("desk decide", ["n1", "yes"]);   // {ok, output}
//       const { blob, name } = await file("/api/v1/desk/report");   // a picture, a PDF to save
//       document.querySelector("main").replaceChildren(markdown("# Hello"));
//     </script>
//
// Framed by the console (an "embed" panel) the page asks for the session with the embed handshake
// (kernel/ui_embed.py); on its own it uses the session cookie, and signIn() makes one. A token the
// daemon refused once is dropped and never sent again, so a valid cookie answers instead.
import "./markdown.js";

const JSON_TYPE = { "Content-Type": "application/json" };
const POLL_MS = 500;
const HOST_MS = 2000; // a page framed by something else gets no answer
let token = "";

export class ApiError extends Error {
  constructor(status, message, wait = 0) {
    super(message);
    this.status = status;
    this.wait = wait; // seconds, after too many tries
  }
}

async function request(path, { method = "GET", body, signal } = {}) {
  if (!/^\/(?![/\\])/.test(path)) throw new TypeError("a path of this daemon, such as /api/v1/status");
  const send = () => fetch(path, {
    method, signal, cache: "no-store", credentials: "same-origin",
    headers: { ...(token ? { "X-Kdx-Token": token } : {}), ...(body === undefined ? {} : JSON_TYPE) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const answer = await send();
  if (answer.status !== 401 || !token) return answer;
  token = "";
  return send();
}

/** One JSON route of the daemon; throws an ApiError with the daemon's own words. */
export async function api(path, init) {
  const answer = await request(path, init);
  const payload = await answer.json().catch(() => ({}));
  if (!answer.ok) throw refusal(answer, payload);
  return payload;
}

const refusal = (answer, payload) =>
  new ApiError(answer.status, payload.error || `HTTP ${answer.status}`, Number(answer.headers.get("Retry-After")) || 0);

// filename*=UTF-8''p%C3%A1n.pdf wins over filename="pan.pdf"; without either the path names the file
function fileName(said, path) {
  const [, coded] = /filename\*\s*=\s*UTF-8''([^;]+)/i.exec(said) || [];
  const [, quoted, bare] = /filename\s*=\s*(?:"((?:[^"\\]|\\.)*)"|([^;]+))/i.exec(said) || [];
  let name = quoted !== undefined ? quoted.replace(/\\(.)/g, "$1") : (bare || "").trim();
  try {
    name = decodeURIComponent(coded || "") || name || decodeURIComponent(path.split(/[?#]/)[0].split("/").pop());
  } catch { /* a broken escape: keep what there is */ }
  return name.split(/[\\/]/).pop() || "file";
}

/** A file of the daemon behind the sign-in: {blob, name}; throws an ApiError like api(). */
export async function file(path) {
  const answer = await request(path);
  if (!answer.ok) throw refusal(answer, await answer.json().catch(() => ({})));
  return { blob: await answer.blob(), name: fileName(answer.headers.get("Content-Disposition") || "", path) };
}

// the console that frames this page hands its session over; asked once, answered by it alone
function askHost() {
  if (window.parent === window) return Promise.resolve();
  return new Promise((resolve) => {
    const done = () => { clearTimeout(timer); window.removeEventListener("message", hear); resolve(); };
    const hear = (event) => {
      if (event.source !== window.parent || event.origin !== location.origin) return;
      if (!event.data || event.data.type !== "kdx-embed-token") return;
      token = String(event.data.token || "");
      done();
    };
    const timer = setTimeout(done, HOST_MS);
    window.addEventListener("message", hear);
    window.parent.postMessage({ type: "kdx-embed-ready" }, location.origin);
  });
}

/** Who is signed in ({name, role}), or null. */
export async function whoami() {
  try {
    const me = await api("/api/v1/whoami");
    return me.name ? me : null;
  } catch (error) {
    if (error.status === 401) return null;
    throw error;
  }
}

/** Call once when the page starts: takes the session of the console around it, or the cookie. */
export async function connect() {
  await askHost();
  return whoami();
}

/** Sign in with a name and a password; the browser keeps the session as a cookie no script reads. */
export async function signIn(name, password, remember = false) {
  await api("/api/v1/ui/password-login", { method: "POST", body: { name, password, remember } });
  token = "";
  return whoami();
}

export async function signOut() {
  await api("/api/v1/ui/session", { method: "DELETE" });
  token = "";
}

const sleep = (ms) => new Promise((resolve) => { setTimeout(resolve, ms); });

/**
 * Run a command as a job and wait for it: {ok, output, outcome}. *args* is what a terminal would take;
 * *secrets* ({password: "..."}) go in the body by name, never among the arguments. A refusal is
 * the command's answer too, so it is returned, not thrown. *outcome* names a result code the
 * command declares ("WAITS"); it is empty after a plain success.
 */
export async function run(command, args = [], { secrets = {}, onOutput = () => {} } = {}) {
  try {
    const started = await api("/api/v1/rpc", { method: "POST", body: { command, args: { ...secrets, argv: args }, background: true } });
    if (!started.ok || !started.job) return { ok: false, output: started.error || "refused" };
    for (;;) {
      const job = await api(`/api/v1/jobs?id=${encodeURIComponent(started.job.id)}`);
      if (job.state !== "running" && job.state !== "cancelling") return { ok: job.state === "done", outcome: job.outcome || "", output: `${job.output || ""}${job.error || ""}` };
      onOutput(job.output || "");
      await sleep(POLL_MS);
    }
  } catch (error) {
    return { ok: false, output: error.message };
  }
}

// ---- the project's own statistics of use (kdx insights) -------------------------------------
const seen = { queue: [], timer: 0, off: false };

async function sendSeen() {
  seen.timer = 0;
  const events = seen.queue.splice(0, 100);
  if (seen.off || !events.length) return;
  try {
    const answer = await request("/api/v1/insights/page", { method: "POST", body: { events } });
    const said = await answer.json().catch(() => ({}));
    seen.off = answer.status === 404 || said.on === false; // the statistics are off: ask no more
  } catch { /* a lost report is not worth a word */ }
}

/**
 * Count one event that *module* declares in [events.NAME] of its kdx_module.toml. *words* are
 * properties with a listed word, never what a person wrote. It never throws and never waits.
 */
export function count(module, event, { seconds, ended, words } = {}) {
  if (seen.off || seen.queue.length >= 100) return;
  seen.queue.push({ kind: "events", module, name: event, seconds, ended, words });
  if (!seen.timer) seen.timer = setTimeout(sendSeen, 2000);
}

/** Run *work* and count how long it took and whether it failed; its result or error is yours. */
export async function timed(module, event, work, words = {}) {
  const start = performance.now();
  let ended = "failed";
  try {
    const result = await work();
    ended = "done";
    return result;
  } finally {
    count(module, event, { seconds: Math.round(performance.now() - start) / 1000, ended, words });
  }
}

/** Markdown as DOM nodes: never HTML of the text, nothing loaded from outside, only http(s) links and *links* of the answer. */
export const markdown = (text, title = "", links = null) => globalThis.kdxMarkdown.draw(text, title, links);
