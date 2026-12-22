// One place that remembers the console token, shared by the shell and the classic console so
// the two can never disagree. The server sets the ceiling (GET /api/v1/ui/token-policy, no
// token needed: it holds no secret); the person chooses inside it on the token gate.
//
//   store  always | ttl | tab | none   how long the browser may keep the token
//   ttl    seconds a kept token stays valid (0: no expiry)
//   cookie the server keeps it as an HttpOnly cookie (POST /api/v1/ui/session); no script
//          can read it, and this file stores nothing
//
// The header X-Kdx-Token and the CLI behave as before in every mode. A token never goes into
// the address: 'kdx ui' and 'kdx ui link' open "#login=<one-time code>", which this file trades
// for the session cookie (POST /api/v1/ui/login) and drops from the address at once, on load
// and when the link is opened in a tab already showing the console (event "kdx-signed-in").
(function () {
  "use strict";
  const KEY = "kdx-console-token";
  const SESSION_URL = "/api/v1/ui/session";
  const POLICY_URL = "/api/v1/ui/token-policy";
  const LOGIN_URL = "/api/v1/ui/login";
  const CHOICES = [
    { id: "always", label: "until I forget it", seconds: 0 },
    { id: "7d", label: "7 days", seconds: 7 * 86400 },
    { id: "12h", label: "12 hours", seconds: 12 * 3600 },
    { id: "tab", label: "this tab only", seconds: -1 },
    { id: "none", label: "do not remember", seconds: -2 },
  ];
  const ceiling = { always: 0, ttl: 0, tab: -1, none: -2 };
  const state = { policy: { token_store: "always", ttl_seconds: 0, cookie: false }, link: "" };

  function local() { try { return window.localStorage; } catch (e) { return null; } }
  function session() { try { return window.sessionStorage; } catch (e) { return null; } }
  function drop(storage) { try { if (storage) storage.removeItem(KEY); } catch (e) { /* private mode */ } }

  // choices the policy allows, most lasting first
  function options() {
    const { token_store: store, ttl_seconds: cap } = state.policy;
    const top = ceiling[store] === undefined ? 0 : ceiling[store];
    const allowed = CHOICES.filter((choice) => {
      if (top === -2) return choice.id === "none";
      if (top === -1) return choice.seconds < 0;
      if (choice.seconds < 0) return true;
      if (cap > 0) return choice.id !== "always" && choice.seconds < cap;
      return true;
    });
    return cap > 0 && top >= 0 ? [{ id: "ttl", label: humanize(cap), seconds: cap }, ...allowed] : allowed;
  }

  function humanize(seconds) {
    if (seconds % 86400 === 0) return `${seconds / 86400} d`;
    if (seconds % 3600 === 0) return `${seconds / 3600} h`;
    if (seconds % 60 === 0) return `${seconds / 60} min`;
    return `${seconds} s`;
  }

  function defaultChoice() {
    const list = options();
    return list.length ? list[0].id : "none";
  }

  // the stored token, or "" when none is kept, it expired, or the server keeps it (cookie)
  function read() {
    const store = local();
    if (store) {
      try {
        const raw = store.getItem(KEY);
        if (raw) {
          const record = JSON.parse(raw);
          if (record && record.token && (!record.exp || record.exp > Date.now())) return record.token;
          drop(store);
        }
      } catch (e) { drop(store); }
    }
    try { return (session() && session().getItem(KEY)) || ""; } catch (e) { return ""; }
  }

  function clearStored() { drop(local()); drop(session()); }

  async function remember(token, choice) {
    clearStored();
    if (!token) return;
    const list = options();
    const picked = list.find((item) => item.id === choice) || list.find((item) => item.id === defaultChoice());
    const seconds = picked ? picked.seconds : -2;
    if (state.policy.cookie) {
      // the cookie carries the token from now on; nothing readable is kept in the page
      const wanted = seconds > 0 ? seconds : 0;
      const lasting = seconds === 0 || seconds > 0;
      await fetch(SESSION_URL, {
        method: "POST",
        headers: { "X-Kdx-Token": token, "Content-Type": "application/json" },
        body: JSON.stringify({ seconds: wanted, persistent: lasting }),
        cache: "no-store",
      });
      return;
    }
    if (seconds === -2) return;
    try {
      if (seconds === -1) { session().setItem(KEY, token); return; }
      local().setItem(KEY, JSON.stringify({ token, exp: seconds > 0 ? Date.now() + seconds * 1000 : 0 }));
    } catch (e) { /* private mode: the token lives in memory for this page only */ }
  }

  async function forget() {
    clearStored();
    if (state.policy.cookie) {
      try { await fetch(SESSION_URL, { method: "DELETE", cache: "no-store" }); } catch (e) { /* offline */ }
    }
  }

  // true when the browser already holds a valid session cookie
  async function probe() {
    if (!state.policy.cookie) return false;
    try {
      const response = await fetch(SESSION_URL, { cache: "no-store" });
      return response.ok;
    } catch (e) { return false; }
  }

  // a one-time sign-in link: spend the code for the cookie, then forget it was ever there.
  // The answer is kept for the sign-in page: "ok", "refused" (spent or expired), "" (none).
  async function redeemLink() {
    const code = new URLSearchParams(location.hash.slice(1)).get("login");
    if (!code) return "";
    history.replaceState(null, "", location.pathname + location.search);
    try {
      const response = await fetch(LOGIN_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code }),
        cache: "no-store",
      });
      state.link = response.ok ? "ok" : "refused";
    } catch (e) { state.link = ""; /* offline: the gate asks for a token */ }
    return state.link;
  }

  // the answer about the last link, given once
  function linkResult() {
    const result = state.link;
    state.link = "";
    return result;
  }

  const ready = fetch(POLICY_URL, { cache: "no-store" })
    .then((response) => (response.ok ? response.json() : null))
    .then((payload) => { if (payload && payload.token_store) state.policy = payload; })
    .catch(() => {})
    .then(redeemLink);

  // a link opened in a tab that is already open changes only the address, never reloads:
  // redeem it at once (before the shell reads the address as a route) and tell the page
  window.addEventListener("hashchange", () => {
    if (!new URLSearchParams(location.hash.slice(1)).get("login")) return;
    redeemLink().then((result) => {
      if (result) window.dispatchEvent(new Event(result === "ok" ? "kdx-signed-in" : "kdx-link-refused"));
    });
  });

  // why the sign-in page shows, across one reload of this tab: note({at, message}) keeps it and
  // says whether it could, note() gives it - the message once, the time for as long as the tab lives
  const NOTE = "kdx-gate-note";
  function note(next) {
    try {
      if (next) { session().setItem(NOTE, JSON.stringify(next)); return true; }
      const { at = 0, message = "" } = JSON.parse(session().getItem(NOTE)) || {};
      if (message) session().setItem(NOTE, JSON.stringify({ at }));
      return { at, message };
    } catch (e) { return next ? false : { at: 0, message: "" }; } // private mode
  }

  // drop: forget the kept token in this browser only (a stale one after a 401); the session
  // cookie, if any, is left alone
  window.KdxToken = {
    ready, read, remember, forget, probe, options, defaultChoice, linkResult, note, drop: clearStored,
    get policy() { return state.policy; },
  };
})();
