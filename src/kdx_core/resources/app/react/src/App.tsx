import { Fragment, useEffect, useState } from "react";
import type { FormEvent, KeyboardEvent } from "react";

import {
  access,
  ApiError,
  applyLook,
  areaCounts,
  declaredAreas,
  describeCounts,
  headed,
  keepConsole,
  loadTheme,
  manifest as loadManifest,
  menusOf,
  readRoute,
  signOut,
  SignInError,
  createFirstAccount,
  signIn,
  signInInfo,
  signInWithPassword,
  startArea,
  status as loadStatus,
  upTime,
  visibleAreas,
  writeRoute,
} from "./kdx";
import type { Area, Counts, Manifest, Me, SignInInfo, Status } from "./kdx";
import { Bubbles, useCounts } from "./counts";
import { Panel } from "./panels";
import { AppProvider, useApp, useT } from "./state";

// Shown when the daemon refuses us. A password or a token is typed here and goes only into a
// request body: never into code, the address or storage.
const MIN_PASSWORD = 8;

function SignIn({ onDone }: { onDone: () => void }) {
  const t = useT();
  const [info, setInfo] = useState<SignInInfo | null>(null);
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [code, setCode] = useState("");
  const [remember, setRemember] = useState(true);
  const [token, setToken] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    void signInInfo().then(setInfo);
  }, []);

  const methods = info?.methods ?? ["password", "link", "token"];
  const passwordOn = methods.includes("password") && !info?.strict_refuses_http;
  const setup = passwordOn && info?.setup_needed === true;
  const plain = info !== null && !info.secure && !info.local;

  const describe = (failure: unknown): string => {
    if (!(failure instanceof SignInError)) return (failure as Error).message;
    const text = t(failure.message);
    return failure.status === 429 && failure.wait > 0 ? `${text} (${Math.ceil(failure.wait)} s)` : text;
  };

  const attempt = async (work: () => Promise<void>) => {
    setError("");
    setBusy(true);
    try {
      await work();
      setPassword("");
      setAgain("");
      setCode("");
      onDone();
    } catch (failure) {
      setError(describe(failure));
    } finally {
      setBusy(false);
    }
  };

  const logIn = (event: FormEvent) => {
    event.preventDefault();
    void attempt(() => signInWithPassword(name.trim(), password, remember));
  };

  const createAccount = (event: FormEvent) => {
    event.preventDefault();
    if (password.length < MIN_PASSWORD) return setError(t("The password must be at least 8 characters long."));
    if (password !== again) return setError(t("The two passwords are not the same."));
    void attempt(async () => {
      const who = name.trim().toLowerCase();
      const { token: first } = await createFirstAccount(who, password, info?.setup_needs_code ? code.trim() : undefined);
      // a remembered session from the new password; where the daemon takes no passwords (core.ui.sign_in) the new account's token signs in
      await signInWithPassword(who, password, true).catch(() => signIn(first));
    });
  };

  const withToken = (event: FormEvent) => {
    event.preventDefault();
    void attempt(async () => {
      await signIn(token);
      setToken("");
    });
  };

  return (
    <div className="signin-page">
    <div className="card signin">
      <p className="signin-brand"><span className="signin-mark" aria-hidden="true">{"@TITLE@".charAt(0).toUpperCase()}</span>@TITLE@</p>
      <h2>{setup ? t("Welcome") : t("Sign in")}</h2>
      {plain && (
        <p className="muted" role="note">
          {t("This connection is not encrypted")}. {t("Others on the network could read your password.")}
        </p>
      )}
      {setup ? (
        <form className="setup" onSubmit={createAccount}>
          <p className="muted">{t("Create the first account. It is the admin: it can add other people later.")}</p>
          <input type="text" aria-label={t("Your name")} placeholder={t("Your name")} autoComplete="username" value={name} onChange={(event) => setName(event.target.value)} />
          <input type="password" aria-label={t("Password")} placeholder={t("Password")} autoComplete="new-password" value={password} onChange={(event) => setPassword(event.target.value)} />
          <input type="password" aria-label={t("Password again")} placeholder={t("Password again")} autoComplete="new-password" value={again} onChange={(event) => setAgain(event.target.value)} />
          {info?.setup_needs_code && (
            <input type="text" inputMode="numeric" aria-label={t("Setup code")} placeholder={t("Setup code")} autoComplete="off" value={code} onChange={(event) => setCode(event.target.value)} />
          )}
          <button type="submit" className="primary" disabled={busy}>
            {t("Create the account")}
          </button>
        </form>
      ) : (
        passwordOn && (
          <form className="password" onSubmit={logIn}>
            <input type="text" aria-label={t("Your name")} placeholder={t("Your name")} autoComplete="username" value={name} onChange={(event) => setName(event.target.value)} />
            <input type="password" aria-label={t("Password")} placeholder={t("Password")} autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} />
            <label>
              <input type="checkbox" checked={remember} onChange={(event) => setRemember(event.target.checked)} /> {t("Remember me")}
            </label>
            <button type="submit" className="primary" disabled={busy}>
              {t("Sign in")}
            </button>
          </form>
        )
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <details open={!passwordOn}>
        <summary>{t("Other ways to sign in")}</summary>
        {methods.includes("link") && <p className="muted">{t("A one-time link")}: <code>kdx ui link</code></p>}
        {methods.includes("token") && (
          <form className="token" onSubmit={withToken}>
            <p className="muted">{t("Paste the token from 'kdx ui --no-browser' or var/chassis.ipc.")}</p>
            <input type="password" aria-label={t("Token")} placeholder={t("Token")} autoComplete="off" value={token} onChange={(event) => setToken(event.target.value)} />
            <button type="submit" disabled={busy}>
              {t("Sign in")}
            </button>
          </form>
        )}
      </details>
    </div>
    </div>
  );
}

// The same frame as the built-in shell: areas on the left (Home, one per module, Settings),
// the area's screens beside them, the chosen screen in the middle, a status bar below. The
// person's names, order, hiding, start area and look come from /api/v1/ui/prefs, so what they
// set in 'kdx ui' or 'kdx ui menu|look' shows here too.
const STATUS_MS = 15000;
const phone = window.matchMedia?.("(max-width: 699px)");
const narrow = () => phone?.matches ?? false;

function Shell({ onSignedIn }: { onSignedIn: () => void }) {
  const t = useT();
  const { prefs, save, ready, learn } = useApp();
  const [status, setStatus] = useState<Status | null>(null);
  const [me, setMe] = useState<Me | null>(null);
  const [manifest, setManifest] = useState<Manifest | null>(null);
  const [error, setError] = useState("");
  const [locked, setLocked] = useState(false);
  const [offline, setOffline] = useState(false);
  // signed in, but the console's data (the manifest, the daemon's state) is not for this person or
  // not on this port: draw what your own modules answer instead
  const [closed, setClosed] = useState(false);
  const [asked, setAsked] = useState(false);
  const [where, setWhere] = useState({ area: "", panel: "" });
  const [sideOpen, setSideOpen] = useState(false);
  const [onPhone, setOnPhone] = useState(narrow);
  const locale = prefs.settings.locale ?? "";

  useEffect(() => {
    const onWidth = () => setOnPhone(narrow());
    phone?.addEventListener("change", onWidth);
    return () => phone?.removeEventListener("change", onWidth);
  }, []);

  const fail = (reason: Error) => {
    if (reason instanceof ApiError && reason.status === 401) setLocked(true);
    else if (reason instanceof ApiError && reason.status === 403) setClosed(true);
    else setError(reason.message);
  };

  useEffect(() => {
    access()
      .then((found) => {
        setMe(found.me);
        setClosed(found.is === "closed");
        setLocked(found.is === "signed-out");
      })
      .catch(() => undefined) // no answer at all: the status says that the daemon is offline
      .finally(() => setAsked(true));
  }, []);

  const reads = asked && !closed && !locked;

  useEffect(() => {
    if (!reads) return;
    const refresh = () =>
      loadStatus()
        .then((value) => {
          setStatus(value);
          setOffline(false);
        })
        .catch((reason) => {
          if (reason instanceof ApiError && reason.status === 401) setLocked(true);
          else setOffline(!(reason instanceof ApiError && reason.status === 403));
        });
    refresh();
    const timer = window.setInterval(refresh, STATUS_MS);
    return () => window.clearInterval(timer);
  }, [reads]);

  useEffect(() => {
    if (!reads) return;
    loadManifest(locale).then((found) => {
      keepConsole(found, me?.role);
      learn(found);
      setManifest(found);
    }).catch(fail);
  }, [locale, reads]);

  useEffect(() => {
    applyLook(prefs.settings);
    loadTheme().then(() => applyLook(prefs.settings)).catch(() => undefined);
  }, [prefs.settings]);

  const areas: Area[] = visibleAreas(declaredAreas(manifest?.modules ?? [], t, manifest?.console_home), prefs);
  const area = areas.find((item) => item.id === where.area) ?? areas[0];
  const counts = useCounts(areas, reads);
  const waits = (title: string, own: Counts) => describeCounts(title, own, prefs.settings.states ?? {}, t);
  const panel = area?.panels.find((item) => item.id === where.panel) ?? area?.panels[0];

  // one menu or two, a row of areas, or none: the project says it (core.ui.frame)
  const menus = menusOf(area, prefs.layout, manifest?.frame, onPhone);

  // step: a screen the person opened is one step for Back; the start and the address are not
  const go = (areaId: string, panelId = "", step = true) => {
    const target = areas.find((item) => item.id === areaId) ?? areas[0];
    if (!target) return;
    const changed = target.id !== where.area;
    setWhere({ area: target.id, panel: panelId });
    writeRoute(target.id, (target.panels.find((item) => item.id === panelId) ?? target.panels[0])?.id ?? "", step);
    // on a phone the list opens only when there is a choice to make
    setSideOpen(changed && !panelId && narrow() && target.panels.length > 1);
    if (changed) void save({ layout: { area: target.id } }).catch(() => undefined);
  };

  // open where the person wants once both the manifest and their choices are in
  useEffect(() => {
    if (!manifest || !ready || where.area) return;
    const start = startArea(areas, prefs, window.location.hash);
    go(start.area, start.panel, false);
  }, [manifest, ready]); // once: later moves come from clicks and the address

  useEffect(() => {
    const onHash = () => {
      const route = readRoute(window.location.hash);
      if (route) go(route.area, route.panel, false);
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  });

  // a fresh page: nothing the last person saw stays in it
  const leave = () => void signOut().finally(() => window.location.reload());

  if (locked) return <SignIn onDone={onSignedIn} />;

  // up and down walk the areas strip
  const ribbonKeys = (event: KeyboardEvent<HTMLElement>) => {
    const items = [...event.currentTarget.querySelectorAll<HTMLElement>(".ribbon-item")];
    const step = ({ ArrowDown: 1, ArrowUp: -1 } as Record<string, number>)[event.key];
    const index = items.indexOf(document.activeElement as HTMLElement);
    if (!step || index < 0) return;
    event.preventDefault();
    items[(index + step + items.length) % items.length].focus();
  };
  const initial = (title: string) => title.trim().charAt(0).toUpperCase() || "?";

  return (
    <div className="shell" data-frame={menus.kind}>
      <header className="topbar">
        {menus.items === "list" ? (
          <button type="button" className="narrow-only" aria-label={t("Show the side list")} onClick={() => setSideOpen(!sideOpen)}>≡</button>
        ) : null}
        <button type="button" className="brand" title={t("Go to Home")} onClick={() => go(areas[0]?.id ?? "home")}>@TITLE@</button>
        <span className="crumbs">{area?.title}{panel && area && area.panels.length > 1 ? ` / ${panel.title}` : ""}</span>
        <span className="grow" />
        {status || offline ? (
          <span className={`pill${offline ? " error" : ""}`} data-testid="state">
            {offline ? t("offline") : t(status?.app.state ?? "")}
          </span>
        ) : null}
        {me?.name ? (
          <button type="button" data-testid="sign-out" onClick={leave}>
            {t("Sign out")}
          </button>
        ) : null}
      </header>
      {offline ? (
        <p className="error" role="alert">
          {t("The daemon does not answer. The page tries again every 15 seconds; in a terminal, kdx status tells whether it runs.")}
        </p>
      ) : null}
      {error ? <p className="error">{error}</p> : null}
      <div className="body">
        <nav className={`ribbon${prefs.layout.ribbon !== "icons" ? " labels" : ""}`} aria-label={t("Areas")} onKeyDown={ribbonKeys}>
          {areas.map((item, index) => (
            <Fragment key={item.id}>
              {item.position === "bottom" && areas[index - 1]?.position !== "bottom" ? <span className="spacer" /> : null}
              <button type="button" className="ribbon-item" data-area={item.id} title={item.title} aria-label={waits(item.title, areaCounts(item, counts))}
                aria-current={item.id === area?.id ? "page" : undefined} onClick={() => go(item.id)}>
                <span className="icon" aria-hidden="true">{initial(item.title)}</span>
                <span className="label">{item.title}</span>
                <Bubbles counts={areaCounts(item, counts)} sum />
              </button>
            </Fragment>
          ))}
        </nav>
        {area && menus.items === "list" ? (
          <aside className={`side${sideOpen ? "" : " closed"}`} aria-label={t("Side list")}>
            <h2>{area.title}</h2>
            {headed(area.panels).map((group) => (
              <Fragment key={group.heading}>
                {group.heading ? <h3 className="side-heading">{group.heading}</h3> : null}
                {group.panels.map((item) => (
                  <button key={item.id} type="button" className="side-item" data-panel={item.id}
                    title={item.help || undefined} aria-label={waits(item.title, counts[item.counts ?? ""] ?? {})} aria-current={item.id === panel?.id ? "page" : undefined}
                    onClick={() => {
                      go(area.id, item.id);
                      setSideOpen(false);
                    }}>
                    <span className="label">{item.title}</span>
                    <Bubbles counts={counts[item.counts ?? ""] ?? {}} />
                  </button>
                ))}
              </Fragment>
            ))}
            {area.panels.length ? null : <p className="muted">{t("This area declares nothing to list.")}</p>}
          </aside>
        ) : null}
        <main onClick={() => setSideOpen(false)}>
          {area && menus.items === "chips" ? (
            <nav className="chips" aria-label={t("Screens of this area")}>
              {area.panels.map((item) => (
                <button key={item.id} type="button" className="chip-item" data-panel={item.id} title={item.help || undefined}
                  aria-label={waits(item.title, counts[item.counts ?? ""] ?? {})}
                  aria-current={item.id === panel?.id ? "page" : undefined} onClick={() => go(area.id, item.id)}>
                  {item.title}
                  <Bubbles counts={counts[item.counts ?? ""] ?? {}} />
                </button>
              ))}
            </nav>
          ) : null}
          {closed && area?.id === "home" ? (
            <p className="muted">{t("There is nothing here for you yet.")}</p>
          ) : area && panel ? (
            <>
              <h1>{panel.title}</h1>
              <Panel key={`${area.id}.${panel.id}`} module={panel.from ?? area.id} panel={panel} solo frame={{ status, areas, go }} />
            </>
          ) : manifest ? (
            <p className="muted">{t("No module declares a [ui] table yet. Add one to a kdx_module.toml.")}</p>
          ) : null}
          {manifest?.issues.map((issue) => (
            <p key={`${issue.module}.${issue.panel ?? ""}.${issue.message}`} className="error">
              {issue.module}
              {issue.panel ? `.${issue.panel}` : ""}: {issue.message}
            </p>
          ))}
        </main>
      </div>
      <footer className="statusbar">
        <span>{offline ? t("Daemon offline") : status ? `${t("Daemon")} ${t(status.app.state)}` : ""}</span>
        {status?.app.uptime_seconds !== undefined ? <span>{t("up")} {upTime(status.app.uptime_seconds)}</span> : null}
        {status?.app.version ? <span>v{status.app.version}</span> : null}
        <span className="grow" />
        <span>{me ? `${me.name} · ${me.role}` : ""}</span>
      </footer>
    </div>
  );
}

export function App() {
  // a new key after signing in mounts everything again, so every panel loads with the session
  const [session, setSession] = useState(0);
  return (
    <AppProvider key={session}>
      <Shell onSignedIn={() => setSession((n) => n + 1)} />
    </AppProvider>
  );
}
