// The sign-in page: the first account, name and password, and the other ways in (a one-time
// link, a token). GET /api/v1/ui/sign-in says what to offer; nothing here needs a token. A
// password or a setup code goes only into a JSON body: never into the address or storage.
//
//   setup_needed       the first-account form (the code field only when setup_needs_code)
//   password method    the sign-in form, "Remember me" on by default
//   !secure && !local  a yellow note: how to turn encryption on (kdx tls init, kdx run --tls)
//   link / token       inside "Other ways to sign in"
//
// Signing in dispatches "kdx-signed-in"; shell.js boots on it. The terminal side: kdx ui link,
// kdx ui setup-code, kdx users passwd NAME.
"use strict";

(window.kdxShellParts = window.kdxShellParts || []).push((K) => {
  const { t, tf, $ } = K;
  const INFO_URL = "/api/v1/ui/sign-in";
  const LOGIN_URL = "/api/v1/ui/password-login";
  const SETUP_URL = "/api/v1/ui/setup";
  const NAME = /^[a-z0-9][a-z0-9._-]{0,31}$/;
  const MIN_PASSWORD = 8;
  const LINK_COMMAND = "kdx ui link";
  const PASSWD_COMMAND = "kdx users passwd";
  const OFFER_ALL = { methods: ["password", "link", "token"], setup_needed: false, setup_needs_code: false, secure: true, local: true, public_url: "" };
  let info = OFFER_ALL;

  // ---- talking to the daemon ------------------------------------------------------------------

  // POST a JSON body; answers {status, payload, wait}; a network failure answers status 0
  async function post(path, body, headers) {
    try {
      const response = await fetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json", ...(headers || {}) },
        body: JSON.stringify(body),
        cache: "no-store",
      });
      let payload = {};
      try { payload = await response.json(); } catch (e) { payload = {}; }
      const wait = Number(payload.retry_after || response.headers.get("Retry-After") || 0);
      return { status: response.status, payload, wait };
    } catch (e) {
      return { status: 0, payload: {}, wait: 0 };
    }
  }

  async function loadInfo() {
    try {
      const response = await fetch(INFO_URL, { cache: "no-store" });
      if (response.ok) return { ...OFFER_ALL, ...(await response.json()) };
    } catch (e) { /* an older or unreachable daemon: offer every way, the answers will tell */ }
    return OFFER_ALL;
  }

  // the daemon's words are lower case without a full stop; a person reads a sentence
  function sentence(text) {
    const words = String(text || "").trim();
    if (!words) return "";
    const first = words.charAt(0).toUpperCase() + words.slice(1);
    return /[.!?]$/.test(first) ? first : `${first}.`;
  }

  // what went wrong, in the page's language when the catalogue knows the daemon's words
  function explain(answer) {
    if (answer.status === 0) return t("The daemon does not answer. Check that it runs, then try again.");
    const { error, hint } = answer.payload;
    const main = error ? sentence(t(error)) : tf("The daemon answered with error {status}.", { status: answer.status });
    if (!hint) return main;
    // a hint is a setting's name or a sentence that may name a command
    return `${main} ${/^core\.[\w.]+/.test(hint) ? tf("Setting to check: {key}", { key: hint }) : sentence(t(hint))}`;
  }

  // ---- the parts of the page ------------------------------------------------------------------

  function say(box, text) {
    box.textContent = text;
    box.hidden = !text;
    if (text) box.focus();
  }

  function busy(button, on) {
    if (!button.dataset.label) button.dataset.label = button.dataset.en || button.textContent;
    button.disabled = on;
    button.textContent = on ? t("One moment…") : t(button.dataset.label);
  }

  // after too many wrong tries the button counts down the wait and comes back by itself
  function hold(button, seconds) {
    if (!button.dataset.label) button.dataset.label = button.dataset.en || button.textContent;
    let left = Math.max(1, Math.ceil(seconds));
    button.disabled = true;
    const tick = () => {
      if (left <= 0) { clearInterval(button.holdTimer); busy(button, false); return; }
      button.textContent = tf("Wait {seconds} s", { seconds: left });
      left -= 1;
    };
    clearInterval(button.holdTimer);
    tick();
    button.holdTimer = setInterval(tick, 1000);
  }

  function tooMany(answer) { return tf("Too many wrong tries. Try again in {seconds} seconds.", { seconds: Math.max(1, Math.ceil(answer.wait)) }); }

  function signedIn() { window.dispatchEvent(new Event("kdx-signed-in")); }

  function showPasswords(box, ids) {
    box.addEventListener("change", () => ids.forEach((id) => { $(id).type = box.checked ? "text" : "password"; }));
  }

  function resetPasswords(box, ids) {
    box.checked = false;
    ids.forEach((id) => { $(id).value = ""; $(id).type = "password"; });
  }

  // the "no password yet" line names the person's own name once it is a valid one
  function passwdLine() {
    const name = $("signin-name").value.trim().toLowerCase();
    $("signin-passwd").textContent = `${PASSWD_COMMAND} ${NAME.test(name) ? name : t("YOUR_NAME")}`;
  }

  function draw(message) {
    const methods = info.methods || [];
    const plain = !info.secure && !info.local;
    const strict = Boolean(info.strict_refuses_http);
    const password = methods.includes("password") && !strict;
    const setup = password && Boolean(info.setup_needed);
    $("gate-host").textContent = location.host;
    $("gate-insecure").hidden = !plain && !strict;
    $("gate-strict").hidden = !strict;
    $("gate-insecure-risk").hidden = strict;
    const secureUrl = /^https:\/\//.test(info.public_url || "") ? info.public_url : "";
    $("gate-secure").hidden = !secureUrl;
    if (secureUrl) $("gate-secure-link").href = secureUrl;
    $("gate-closed").hidden = true;
    $("setup-form").hidden = !setup;
    $("setup-code-field").hidden = !info.setup_needs_code;
    $("setup-done").hidden = true;
    $("signin-form").hidden = !password || setup;
    $("gate-link").hidden = !methods.includes("link");
    $("gate-token").hidden = !methods.includes("token");
    $("gate-other").hidden = $("gate-link").hidden && $("gate-token").hidden;
    $("gate-other").open = !password; // no password form: show the other ways at once
    ["setup-error", "signin-error"].forEach((id) => { $(id).hidden = true; });
    const status = $("gate-status");
    status.textContent = message ? sentence(t(message)) : "";
    status.hidden = !message;
    passwdLine();
    const first = setup ? "setup-name" : password ? ($("signin-name").value ? "signin-password" : "signin-name") : "token-input";
    if (!$(first).closest("[hidden]")) $(first).focus();
  }

  async function show(message, words) {
    const [found] = await Promise.all([loadInfo(), words]);
    info = found;
    const link = KdxToken.linkResult ? KdxToken.linkResult() : "";
    draw(link === "refused" ? tf("This sign-in link is used up or expired. For a new one, run {command}.", { command: LINK_COMMAND }) : message);
  }

  // ---- signed in, but the console is closed to this role ------------------------------------------

  // `me` is GET /api/v1/whoami: console false, and home is core.ui.home (a path of this daemon)
  async function closed(me, words) {
    await words;
    $("gate-host").textContent = location.host;
    ["gate-insecure", "setup-form", "setup-done", "signin-form", "gate-other", "gate-status"].forEach((id) => { $(id).hidden = true; });
    $("gate-closed-who").textContent = me.name
      ? tf("You are signed in as {name} ({role}).", { name: me.name, role: t(me.role) })
      : t("You are not signed in.");
    $("gate-closed-home").parentElement.hidden = !me.home;
    if (me.home) $("gate-closed-home").setAttribute("href", me.home);
    $("gate-closed").hidden = false;
    $("gate-closed-title").focus();
  }

  // ---- the first account ------------------------------------------------------------------------

  function setupProblem(name, password, again, code) {
    if (!name || !password) return t("Type a name and a password.");
    if (!NAME.test(name)) return t("The name may use small letters a-z, digits and . _ - (at most 32), starting with a letter or digit.");
    if (password.length < MIN_PASSWORD) return tf("The password needs at least {count} characters.", { count: MIN_PASSWORD });
    if (password !== again) return t("The two passwords are not the same.");
    if (info.setup_needs_code && !/^\d{6}$/.test(code)) return t("Type the 6-digit setup code.");
    return "";
  }

  async function createAccount(event) {
    event.preventDefault();
    const button = $("setup-form").querySelector("button[type=submit]");
    if (button.disabled) return;
    const name = $("setup-name").value.trim().toLowerCase();
    const password = $("setup-password").value;
    const code = $("setup-code").value.replace(/\s+/g, "");
    const problem = setupProblem(name, password, $("setup-again").value, code);
    if (problem) { say($("setup-error"), problem); return; }
    const body = { name, password };
    if (info.setup_needs_code) body.code = code; // a missing code counts as a wrong one
    busy(button, true);
    const answer = await post(SETUP_URL, body);
    busy(button, false);
    if (answer.status === 201) {
      resetPasswords($("setup-show"), ["setup-password", "setup-again"]);
      $("setup-code").value = "";
      $("setup-form").hidden = true;
      $("setup-token").value = answer.payload.token || "";
      $("setup-copied").textContent = "";
      $("setup-done").hidden = false;
      $("gate-other").hidden = true; // signed in already: nothing else to choose
      $("setup-done-title").focus();
      return;
    }
    if (answer.status === 409) { $("signin-name").value = name; show(t("The first account already exists. Sign in with it."), null); return; }
    if (answer.status === 403) $("setup-code").value = "";
    if (answer.status === 429) hold(button, answer.wait);
    say($("setup-error"), answer.status === 429 ? tooMany(answer) : explain(answer));
  }

  // the token is shown once; copying works without the clipboard API too (plain http)
  async function copyToken() {
    const field = $("setup-token");
    field.select();
    let copied = false;
    try { await navigator.clipboard.writeText(field.value); copied = true; } catch (e) {
      try { copied = document.execCommand("copy"); } catch (ignored) { copied = false; }
    }
    $("setup-copied").textContent = copied ? t("Copied.") : t("Selected: copy it with Ctrl+C or a long press.");
  }

  function leaveSetup() {
    $("setup-token").value = "";
    $("setup-done").hidden = true;
    signedIn();
  }

  // ---- name and password --------------------------------------------------------------------------

  async function signIn(event) {
    event.preventDefault();
    const button = $("signin-form").querySelector("button[type=submit]");
    if (button.disabled) return;
    const name = $("signin-name").value.trim().toLowerCase();
    const password = $("signin-password").value;
    if (!name || !password) { say($("signin-error"), t("Type your name and password.")); return; }
    busy(button, true);
    const answer = await post(LOGIN_URL, { name, password, remember: $("signin-remember").checked });
    busy(button, false);
    if (answer.status === 200) {
      resetPasswords($("signin-show"), ["signin-password"]);
      $("signin-error").hidden = true;
      signedIn();
      return;
    }
    if (answer.status === 401) $("signin-password").value = "";
    if (answer.status === 429) hold(button, answer.wait);
    say($("signin-error"), answer.status === 429 ? tooMany(answer) : explain(answer));
  }

  // ---- change your own password (Settings > Account, shell-settings.js) ---------------------------

  // answers {problem: "", status} when changed, else the words that say why not; the button
  // waits after 429; status 401 means the current password was wrong
  async function changePassword(old, fresh, again, button) {
    const refuse = (problem) => ({ problem, status: 0 });
    if (!old || !fresh) return refuse(t("Type your current and your new password."));
    if (fresh.length < MIN_PASSWORD) return refuse(tf("The password needs at least {count} characters.", { count: MIN_PASSWORD }));
    if (fresh !== again) return refuse(t("The two new passwords are not the same."));
    busy(button, true);
    const headers = K.state.token ? { "X-Kdx-Token": K.state.token } : {};
    const answer = await post("/api/v1/ui/password", { old, new: fresh }, headers);
    busy(button, false);
    if (answer.status === 200) return { problem: "", status: 200 };
    if (answer.status === 429) hold(button, answer.wait);
    return { problem: answer.status === 429 ? tooMany(answer) : explain(answer), status: answer.status };
  }

  // ---- wiring -----------------------------------------------------------------------------------

  $("gate-logo").append(K.icon("logo", 22));
  $("setup-form").addEventListener("submit", createAccount);
  $("signin-form").addEventListener("submit", signIn);
  $("signin-name").addEventListener("input", passwdLine);
  $("setup-copy").addEventListener("click", copyToken);
  $("setup-token").addEventListener("focus", () => $("setup-token").select());
  $("setup-continue").addEventListener("click", leaveSetup);
  showPasswords($("setup-show"), ["setup-password", "setup-again"]);
  showPasswords($("signin-show"), ["signin-password"]);
  // a spent link opened in this tab: say so on the sign-in page, or in a toast when signed in
  window.addEventListener("kdx-link-refused", () => {
    KdxToken.linkResult();
    const words = tf("This sign-in link is used up or expired. For a new one, run {command}.", { command: LINK_COMMAND });
    if ($("token-gate").hidden) K.toast(words, true); else draw(words);
  });

  $("gate-closed-out").addEventListener("click", () => KdxToken.forget().catch(() => {}).then(() => { K.state.token = ""; K.showGate(t("Signed out."), true); }));

  K.signIn = { show, closed, changePassword, say };
});
