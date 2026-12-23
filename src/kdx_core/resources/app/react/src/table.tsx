import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

import {
  api, appliesTo, argvFrom, askCounts, consoleAllows, dig, fillRow, nextSort, rowArgs, rowPlan, rowState, rowTitle, runCommand, say,
  scaled, sortedBy, sortRows, sortsOf, STATE_WORDS, viewChange, viewOf, withStatus,
} from "./kdx";
import type { ButtonSpec, ColumnSpec, Pairs, PanelSpec, RowView, HeaderSort, StatusSpec } from "./kdx";
import { Cell, Output, StateIcon } from "./cells";
import { FormPanel } from "./form";
import type { PanelProps } from "./overrides";
import { useApp, useT } from "./state";
import { FieldList } from "./technical";

// Colour and order of the rows: the person's own choice, kept with their other preferences.
function ViewMenu({ module, panel, status, view }: PanelProps & { status: StatusSpec; view: RowView }) {
  const t = useT();
  const { save } = useApp();
  const [problem, setProblem] = useState("");
  const change = (part: Partial<RowView>) =>
    save(viewChange(module, panel, { ...view, ...part }))
      .then(() => setProblem(""))
      .catch((reason: Error) => setProblem(reason.message));
  return (
    <details className="view-menu">
      <summary aria-label={t("View: colour and order of the rows")}>{t("View")}</summary>
      <div className="view-pop">
        <label><input type="checkbox" checked={view.highlight} onChange={(e) => void change({ highlight: e.target.checked })} /> {t("Colour rows by state")}</label>
        <fieldset>
          <legend>{t("Sort rows")}</legend>
          {sortsOf(status).map(([sort, words]) => (
            <label key={sort}>
              <input type="radio" name={`sort-${module}-${panel.id}`} checked={view.sort === sort} onChange={() => void change({ sort })} /> {t(words)}
            </label>
          ))}
        </fieldset>
        <p className="muted">{t("Same in a terminal:")} <code>kdx ui layout set --panel {module}/{panel.id} --highlight on --sort waiting_first</code></p>
        {problem ? <p className="error" role="alert">{problem}</p> : null}
      </div>
    </details>
  );
}

// On a phone the rows are cards without a header: the same choice is a list above them.
function SortPick({ columns, by, onPick }: { columns: ColumnSpec[]; by: HeaderSort | null; onPick: (by: HeaderSort | null) => void }) {
  const t = useT();
  return (
    <div className="sort-pick">
      <select aria-label={t("Sort rows")} value={by ? `${by.down ? "▾" : "▴"}${by.key}` : ""}
        onChange={(e) => onPick(e.target.value ? { key: e.target.value.slice(1), down: e.target.value[0] === "▾" } : null)}>
        <option value="">{t("Original order")}</option>
        {columns.filter((c) => c.key).flatMap((c) => ["▴", "▾"].map((arrow) => <option key={arrow + c.key} value={arrow + c.key}>{c.label} {arrow}</option>))}
      </select>
    </div>
  );
}

function RowButton({ action, disabled, onRun }: { action: ButtonSpec; disabled: boolean; onRun: () => void }) {
  const t = useT();
  const [armed, setArmed] = useState(false);
  const click = () => {
    // a button that confirms (or is dangerous) needs a second click; a form asks in its own Run
    if ((action.confirm || action.danger) && !action.form && !armed) {
      setArmed(true);
      window.setTimeout(() => setArmed(false), 5000);
      return;
    }
    setArmed(false);
    onRun();
  };
  return (
    <button type="button" className={action.danger ? "danger" : ""} disabled={disabled} onClick={click}>
      {armed ? t("Click again to run") : action.label}
    </button>
  );
}

// A password for one row, asked on the spot: it goes into the request body and nowhere else.
function AskSecret({ title, onSend, onClose }: { title: string; onSend: (value: string) => void; onClose: () => void }) {
  const t = useT();
  const [value, setValue] = useState("");
  const field = useRef<HTMLInputElement>(null);
  useEffect(() => field.current?.focus(), []);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (value) onSend(value);
  };
  return (
    <form className="row ask-secret" onSubmit={submit}>
      <label htmlFor="ask-secret">{title}</label>
      <input ref={field} id="ask-secret" type="password" autoComplete="new-password" value={value} onChange={(e) => setValue(e.target.value)} />
      <button type="submit" className="primary">{t("Save")}</button>
      <button type="button" onClick={onClose}>{t("Cancel")}</button>
    </form>
  );
}

// `nr` tells one opening from the next: the rows load again under an open form, which must stay
type Opened = { nr: number } & (
  | { is: "record"; title: string; pairs: Pairs }
  | { is: "form" | "secret"; action: ButtonSpec; row: unknown }
);
let openings = 0;

interface Rows extends PanelProps {
  data: unknown;
  error?: string;
  reload: () => void;
}

const columnsOf = (panel: PanelSpec, first: unknown): ColumnSpec[] =>
  panel.columns?.length
    ? panel.columns
    : first && typeof first === "object"
      ? Object.keys(first).map((key) => ({ key, label: key }))
      : [{ key: "", label: "value" }];

const pairsOf = (value: unknown): Pairs => (value && typeof value === "object" ? Object.entries(value) : [["value", value]]);

/** A table of rows: their state, the buttons of each row, and what a button opens under the table. */
export function RowTable({ module, panel, data, error, reload }: Rows) {
  const t = useT();
  const { prefs, commands } = useApp();
  const [opened, setOpened] = useState<Opened | null>(null);
  const [output, setOutput] = useState("");
  const [busy, setBusy] = useState(false);
  const under = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (opened) under.current?.scrollIntoView?.({ block: "nearest" });
  }, [opened]);

  const { status, detail, actions = [] } = panel;
  const all = Array.isArray(data) ? (data as unknown[]) : [];
  const [by, setBy] = useState<HeaderSort | null>(null);
  const columns = scaled(withStatus(columnsOf(panel, all[0]), status), all);
  const view = viewOf(prefs.layout, module, panel);
  const rows = sortedBy(status ? sortRows(all, status, view.sort) : all, by);
  const buttons = actions.length > 0 || detail !== undefined;
  const kinds = Object.fromEntries(columns.filter((c) => c.kind).map((c) => [c.key, c.kind!]));
  const labels = Object.fromEntries(columns.filter((c) => c.label).map((c) => [c.key, c.label]));

  const commandOf = (action: ButtonSpec) => commands.find((item) => item.path === action.command);
  const refresh = () => {
    reload();
    askCounts();
  };
  const run = async (action: ButtonSpec, row: unknown, secrets: Record<string, string> = {}) => {
    const command = commandOf(action);
    if (!command || busy) return;
    setOpened(null);
    setOutput("");
    setBusy(true);
    const result = await runCommand(command.path, argvFrom(command, rowArgs(action.args, row)), setOutput, secrets);
    setOutput(result.output);
    setBusy(false);
    refresh();
  };
  const press = (action: ButtonSpec, row: unknown) => {
    if (!action.form && !action.secret) return void run(action, row);
    setOutput("");
    setOpened({ nr: ++openings, is: action.form ? "form" : "secret", action, row });
  };
  const record = async (row: unknown) => {
    if (!detail) return;
    try {
      const answer = await api<unknown>(fillRow(detail.source, row, true));
      setOutput("");
      setOpened({ nr: ++openings, is: "record", title: rowTitle(columns, row), pairs: pairsOf(dig(answer, detail.path)) });
    } catch (reason) {
      setOutput((reason as Error).message);
    }
  };

  const rowNode = (row: unknown, index: number) => {
    const state = status && view.highlight ? rowState(status, row) : "";
    const word = state ? say(t("State: {state}"), { state: t(STATE_WORDS[state]) }) : "";
    return (
      <tr key={index} className={state ? `state-${state}` : undefined} aria-label={rowTitle(columns, row) || undefined}>
        {columns.map((column, at) => (
          <td key={column.key} data-label={column.label || undefined}>
            {state && at === 0 ? <span className="row-state" title={word}><StateIcon state={state} /><span className="sr-only">{word}. </span></span> : null}
            <Cell column={column} value={column.key ? dig(row, column.key) : row} />
          </td>
        ))}
        {buttons ? (
          <td className="row-actions">
            {detail ? <button type="button" onClick={() => void record(row)}>{t("Details")}</button> : null}
            {actions.filter((action) => appliesTo(action, row)).map((action) => {
              const command = commandOf(action);
              return <RowButton key={action.id} action={action} disabled={busy || !command?.remote || !consoleAllows(command.role)} onRun={() => press(action, row)} />;
            })}
          </td>
        ) : null}
      </tr>
    );
  };

  const place = { area: module, panel: panel.id, technical: detail?.technical, show: detail?.show };
  return (
    <>
      {error ? <p className="error">{error}</p> : null}
      {status && all.length ? <ViewMenu module={module} panel={panel} status={status} view={view} /> : null}
      {all.length ? <SortPick columns={columns} by={by} onPick={setBy} /> : null}
      {error && data === undefined ? null : (
        <table className="rows">
          <thead>
            <tr>
              {columns.map((column) => (
                <th key={column.key} aria-sort={by?.key !== column.key ? "none" : by.down ? "descending" : "ascending"}>
                  <button type="button" className="sort" onClick={() => setBy(nextSort(by, column.key))}>
                    {column.label}<span className="arrow" aria-hidden="true">{by?.key !== column.key ? "" : by.down ? "▾" : "▴"}</span>
                  </button>
                </th>
              ))}
              {buttons ? <th /> : null}
            </tr>
          </thead>
          <tbody className={view.highlight && status ? "tinted" : undefined}>
            {rows.length ? rows.map(rowNode) : (
              <tr>
                <td colSpan={columns.length + Number(buttons)} className="muted">
                  {data === undefined ? t("Loading…") : t("Nothing to show.")}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      )}
      <div ref={under} className={opened ? "row-open" : undefined}>
        {opened?.is === "record" ? (
          <>
            <h3>{opened.title}</h3>
            <FieldList place={place} pairs={opened.pairs} kinds={{ ...kinds, ...detail?.kinds }} labels={labels} />
            <button type="button" onClick={() => setOpened(null)}>{t("Close")}</button>
          </>
        ) : opened?.is === "form" ? (
          <FormPanel
            key={opened.nr} module={module}
            panel={{ id: `${panel.id}-${opened.action.id}`, type: "form", title: "", help: "", refresh: 0, command: opened.action.command, fields: opened.action.fields }}
            row={{
              plan: rowPlan(opened.action, opened.row, columns, commandOf(opened.action), t),
              confirm: opened.action.confirm || opened.action.danger, onRan: refresh, onClose: () => setOpened(null),
            }}
          />
        ) : opened ? (
          <AskSecret key={opened.nr} title={`${opened.action.label}: ${rowTitle(columns, opened.row)}`} onClose={() => setOpened(null)}
            onSend={(value) => void run(opened.action, opened.row, { [opened.action.secret!]: value })} />
        ) : null}
      </div>
      <div role="status" aria-busy={busy}><Output text={output} /></div>
    </>
  );
}
