import { useEffect, useRef, useState } from "react";
import type { ComponentType } from "react";

import {
  answersFor, api, argsFrom, argvFrom, drawMarkdown, field, filledFrom, filtered, formatted, itemInAddress, keyOf, openedByStep,
  runCommand, STATE_WORDS, stateOf, textOf, writeItem,
} from "./kdx";
import type { PanelSpec, ReaderAction, ReaderText, Row } from "./kdx";
import type { PanelProps } from "./overrides";
import { useApp, useT } from "./state";

const ROOM = 700; // the same breakpoint as reader.css
const PAGE = 200;
const FILTER_FROM = 6;

interface ReaderProps extends PanelProps {
  /** The rows of the panel's source, undefined until they arrive. */
  data: unknown;
  error?: string;
  /** Read the source again. */
  reload: () => void;
  Form: ComponentType<PanelProps>;
}

function Text({ found }: { found: ReaderText }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => box.current?.replaceChildren(found.kind === "markdown" ? drawMarkdown(found.text) : found.text), [found]);
  return <div ref={box} className={found.kind === "markdown" ? "md" : "md md-plain"} />;
}

// A list beside the whole text (kernel/ui_reader.py): the open item is part of the address, the
// answers stay in the bar under the text, and what happened is said there in words.
export function Reader({ module, panel, data, error, reload, Form }: ReaderProps) {
  const t = useT();
  const { commands } = useApp();
  const root = useRef<HTMLDivElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const [filter, setFilter] = useState("");
  const [limit, setLimit] = useState(PAGE);
  const [key, setKey] = useState(() => itemInAddress(module, panel.id));
  const [view, setView] = useState<"list" | "item">(key ? "item" : "list");
  const [found, setFound] = useState<{ key: string; text?: ReaderText; error?: string }>({ key: "" });
  const [attempt, setAttempt] = useState(0);
  const [asking, setAsking] = useState<ReaderAction | null>(null);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<{ ok: boolean; words: string; output: string } | null>(null);
  const place = useRef(0);
  const focusNext = useRef(false);

  const rows = (Array.isArray(data) ? (data as Row[]) : []).filter((item) => keyOf(panel, item));
  const matching = filtered(panel, rows, filter);
  const at = rows.findIndex((item) => keyOf(panel, item) === key);
  const row = at >= 0 ? rows[at] : undefined;
  if (at >= 0) place.current = at;
  const next = rows[Math.min(place.current, rows.length - 1)];
  const answers = row ? answersFor(panel, row) : { others: [], danger: [] };
  const text = found.key === key ? found.text : undefined;
  const problem = found.key === key ? found.error : undefined;
  const commandOf = (action: ReaderAction) => commands.find((item) => item.path === action.command);
  const narrow = () => (root.current?.clientWidth ?? ROOM + 1) <= ROOM;
  const words = (item: Row, name: "title" | "note" | "by" | "at") => {
    const value = field(panel, item, name);
    return value === null || value === undefined ? "" : formatted(value, name === "at" ? "time" : undefined) ?? String(value);
  };
  const about = (item: Row) => [words(item, "by"), words(item, "at")].filter(Boolean).join(" · ");
  const state = (item: Row) => {
    const name = stateOf(panel, item);
    return name ? <span className={`reader-state state-${name}`}>● {t(STATE_WORDS[name])}</span> : null;
  };

  const open = (wanted: string, push = false, focus = false) => {
    if (busy) return;
    setView("item");
    writeItem(module, panel.id, wanted, push);
    focusNext.current = focus && narrow();
    if (wanted === key) return;
    setKey(wanted);
    setAsking(null);
    setSaid(null);
  };

  // the text of the open item, again whenever the list was read again
  const source = row && panel.detail ? filledFrom(panel.detail.source, row, true) : "";
  useEffect(() => {
    if (!source) return;
    let alive = true;
    api<unknown>(source)
      .then((payload) => {
        const now = textOf(panel, payload);
        if (alive) setFound((old) => (old.key === key && JSON.stringify(old.text) === JSON.stringify(now) ? old : { key, text: now }));
      })
      .catch((reason: Error) => {
        if (alive) setFound((old) => (old.key === key && old.text ? old : { key, error: reason.message }));
      });
    return () => {
      alive = false;
    };
  }, [source, data, attempt]); // the panel is the declaration: it does not change while it is open

  // with room for both the first item is open at once
  useEffect(() => {
    if (!key && rows.length && !narrow()) open(keyOf(panel, rows[0]));
  }, [data]);

  useEffect(() => {
    root.current?.querySelector('[aria-current="true"]')?.scrollIntoView?.({ block: "nearest" });
    if (focusNext.current) heading.current?.focus();
    focusNext.current = false;
  }, [key, view]);

  useEffect(() => {
    const follow = () => {
      const wanted = itemInAddress(module, panel.id);
      if (wanted) open(wanted, false, true);
      else setView("list");
    };
    const keys = (event: KeyboardEvent) => {
      const by = event.key === "j" ? 1 : event.key === "k" ? -1 : 0;
      if (!by || event.ctrlKey || event.metaKey || event.altKey || asking) return;
      if ((event.target as Element).closest?.("input, textarea, select")) return;
      const now = matching.findIndex((item) => keyOf(panel, item) === key);
      const wanted = matching[now < 0 ? 0 : Math.max(0, Math.min(matching.length - 1, now + by))];
      if (wanted) open(keyOf(panel, wanted));
    };
    window.addEventListener("popstate", follow);
    window.addEventListener("keydown", keys);
    return () => {
      window.removeEventListener("popstate", follow);
      window.removeEventListener("keydown", keys);
    };
  });

  const toList = () => {
    if (openedByStep()) return window.history.back();
    setView("list");
    writeItem(module, panel.id, "", false);
  };

  const answer = async (action: ReaderAction) => {
    const command = commandOf(action);
    if (!command || !row || busy) return;
    setBusy(true);
    setAsking(null);
    const result = await runCommand(command.path, argvFrom(command, argsFrom(action, row)));
    const last = result.output.split("\n").map((line) => line.trim()).filter(Boolean).slice(-3).join(" ");
    setSaid({ ok: result.ok, words: result.ok ? action.done || t("Done") : `${t("Not done.")} ${last}`, output: result.output });
    setBusy(false);
    reload(); // the item may have changed, or left the list
  };
  const ask = (action: ReaderAction) => {
    setSaid(null);
    if (action.form || action.confirm || action.danger) setAsking(action);
    else void answer(action);
  };
  const button = (action: ReaderAction, look: string) => (
    <button key={action.id} type="button" className={`rd-btn ${look}`} disabled={!commandOf(action)} onClick={() => ask(action)}>
      {action.label}
    </button>
  );
  const formOf = (action: ReaderAction, item: Row): PanelSpec => ({
    id: `${panel.id}-${action.id}`, type: "form", title: action.label, help: "", refresh: 0,
    command: action.command, args: argsFrom(action, item), fields: action.fields,
  });

  const loading = data === undefined && !error;
  return (
    <div ref={root} className="reader">
      <div className="reader-body" data-view={view}>
        <div className="reader-side">
          {error ? <p className="error reader-empty" role="alert">{error}</p> : null}
          {filter || rows.length >= FILTER_FROM ? (
            <div className="reader-find">
              <input type="search" placeholder={t("Filter the list")} aria-label={t("Filter the list")} value={filter}
                onChange={(event) => setFilter(event.target.value)} />
              {filter ? <small role="status">{matching.length} / {rows.length}</small> : null}
            </div>
          ) : null}
          <ul className="reader-list">
            {matching.slice(0, limit).map((item) => {
              const own = keyOf(panel, item);
              return (
                <li key={own}>
                  <button type="button" className="reader-row" aria-current={own === key ? "true" : undefined} onClick={() => open(own, true, true)}>
                    <b>{words(item, "title") || own}</b>
                    {about(item) ? <small>{about(item)}</small> : null}
                    {words(item, "note") ? <small className="reader-note">{words(item, "note")}</small> : null}
                    {state(item)}
                  </button>
                </li>
              );
            })}
            {matching.length > limit ? (
              <li><button type="button" className="reader-row" onClick={() => setLimit(limit + PAGE)}>{t("Show more")}</button></li>
            ) : null}
            {!matching.length && !error ? (
              <li><p className="reader-empty">{loading ? t("Loading…") : filter ? t("Nothing in the list matches.") : panel.empty || t("Nothing to show.")}</p></li>
            ) : null}
          </ul>
        </div>
        <div className="reader-main">
          <div className="reader-scroll" key={key}>
            <article className="reader-page">
              <button type="button" className="rd-btn reader-back" onClick={toList}>‹ {t("Back to the list")}</button>
              {row ? (
                <>
                  <h2 ref={heading} tabIndex={-1}>{words(row, "title") || key}</h2>
                  <p className="reader-about">{about(row) ? <span>{about(row)}</span> : null}{state(row)}</p>
                  {problem ? (
                    <p className="error" role="alert">
                      {problem} <button type="button" className="rd-btn" onClick={() => setAttempt(attempt + 1)}>{t("Try again")}</button>
                    </p>
                  ) : text ? (
                    <>
                      {text.warning ? <p className="reader-warning"><b>{t("Warning")}.</b> {text.warning}</p> : null}
                      {text.text.trim() ? null : <p className="muted">{t("Nothing to show.")}</p>}
                      <Text found={text} />
                    </>
                  ) : (
                    <p className="muted">{t("Loading…")}</p>
                  )}
                </>
              ) : loading || said ? null : (
                <p className="muted">
                  {key ? t("This item is no longer in the list.") : rows.length ? t("Pick something in the list.") : ""}
                </p>
              )}
            </article>
          </div>
          {said || busy || (row && panel.actions?.length) ? (
            <div className="reader-bar" role="group" aria-label={t("Your answer")}>
              {asking?.form && row ? <Form key={asking.id} module={module} panel={formOf(asking, row)} /> : null}
              <div className="reader-answers">
                {asking && row ? (
                  <>
                    {asking.form ? null : <p className="reader-said" role="status">{asking.ask || `${asking.label}?`}</p>}
                    <button type="button" className="rd-btn" onClick={() => { setAsking(null); reload(); }}>
                      {asking.form ? t("Close") : t("Not now")}
                    </button>
                    {asking.form ? null : (
                      <button type="button" className={`rd-btn ${asking.danger ? "rd-no" : "rd-go"}`} onClick={() => void answer(asking)}>{asking.label}</button>
                    )}
                  </>
                ) : busy ? (
                  <p className="reader-said" role="status" aria-busy="true">{t("running")}</p>
                ) : (
                  <>
                    {answers.danger.map((action) => button(action, "rd-no rd-apart"))}
                    {said ? <p className={`reader-said${said.ok ? "" : " failed"}`} role="status">{said.words}</p> : null}
                    {answers.others.map((action) => button(action, ""))}
                    {answers.main ? button(answers.main, "rd-go") : said && !row && next ? (
                      <button type="button" className="rd-btn rd-go" onClick={() => open(keyOf(panel, next), false, true)}>{t("Next")}</button>
                    ) : null}
                  </>
                )}
              </div>
              {said && !asking ? (
                <details className="reader-output"><summary>{t("What the command said")}</summary><pre>{said.output}</pre></details>
              ) : null}
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
