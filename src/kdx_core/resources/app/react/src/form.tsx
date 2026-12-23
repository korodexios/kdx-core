import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

import { argvFrom, foldsAway, isSecret, missingIn, runCommand, say, splitSecrets } from "./kdx";
import type { CliArgSpec, RowPlan, Scalar } from "./kdx";
import { Output } from "./cells";
import type { PanelProps } from "./overrides";
import { useApp, useT } from "./state";

/** A form opened from a table row: its values lead, and nothing of it is remembered. */
interface FromRow {
  plan: RowPlan;
  confirm: boolean;
  onRan: () => void;
  onClose: () => void;
}

export function FormPanel(props: PanelProps & { row?: FromRow }) {
  const { ready } = useApp();
  return ready ? <FormFields {...props} /> : null;
}

function FormFields({ module, panel, row }: PanelProps & { row?: FromRow }) {
  const t = useT();
  const { commands, prefs, save } = useApp();
  const command = commands.find((item) => item.path === panel.command);
  const key = `${module}.${panel.id}`;
  const [values, setValues] = useState<Record<string, Scalar>>({
    ...(panel.args ?? {}),
    ...(row ? row.plan.values : { ...(prefs.defaults[key] ?? {}), ...(prefs.values[key] ?? {}) }),
  });
  const [output, setOutput] = useState("");
  const [busy, setBusy] = useState(false);
  const [armed, setArmed] = useState(false);
  const [problem, setProblem] = useState("");
  const [foldOpen, setFoldOpen] = useState(false);
  const form = useRef<HTMLFormElement>(null);
  useEffect(() => {
    if (!row) return;
    // the person asked for this form: bring it into view and start in the first field left to fill
    form.current?.querySelector<HTMLElement>(":scope > .field :is(input, select, textarea)")?.focus();
    form.current?.scrollIntoView?.({ block: "nearest" });
  }, []);
  if (!command) return <p className="muted">{panel.command}</p>;

  const labelOf = (arg: CliArgSpec) =>
    panel.fields?.[arg.dest]?.label ?? (arg.positional ? arg.dest : arg.flags[arg.flags.length - 1]);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (busy) return; // the second click of a double click runs nothing
    const missing = missingIn(command, values);
    setProblem(missing ? say(t("{field} is required."), { field: labelOf(missing) }) : "");
    if (missing) {
      if (foldsAway(missing, panel.fields, row?.plan.filled)) setFoldOpen(true);
      return;
    }
    if (row?.confirm && !armed) {
      setArmed(true);
      window.setTimeout(() => setArmed(false), 5000);
      return;
    }
    setArmed(false);
    setBusy(true);
    const { open, secret } = splitSecrets(command, values, panel.fields);
    // remembering the values is a comfort: when that fails the command still runs
    if (!row) await save({ values: { [key]: open } }).catch(() => undefined);
    const result = await runCommand(command.path, argvFrom(command, open), setOutput, secret);
    setOutput(result.output);
    setValues(open); // a secret leaves the page once it is sent
    setBusy(false);
    row?.onRan();
  };
  const keepDefaults = () => {
    const { open } = splitSecrets(command, values, panel.fields);
    save({ defaults: { [key]: open } }).catch((reason: Error) => setOutput(reason.message));
  };

  const field = (arg: CliArgSpec) => {
    const current = values[arg.dest];
    const set = (value: Scalar) => setValues({ ...values, [arg.dest]: value });
    const spec = panel.fields?.[arg.dest];
    const id = `field-${module}-${panel.id}-${arg.dest}`;
    const shared = { id, placeholder: arg.default != null ? `default: ${String(arg.default)}` : "", value: String(current ?? "") };
    return (
      <div key={arg.dest} className="field">
        <label htmlFor={id}>{labelOf(arg)}</label>
        {arg.kind === "flag" ? (
          <input id={id} type="checkbox" checked={current === true} onChange={(e) => set(e.target.checked)} />
        ) : arg.choices.length ? (
          <select id={id} value={String(current ?? "")} onChange={(e) => set(e.target.value)}>
            <option value="">(default)</option>
            {arg.choices.map((choice) => (
              <option key={choice}>{choice}</option>
            ))}
          </select>
        ) : spec?.kind === "textarea" ? (
          <textarea {...shared} rows={spec.rows ?? 4} onChange={(e) => set(e.target.value)} />
        ) : (
          <input
            {...shared}
            autoComplete={isSecret(arg, panel.fields) ? "new-password" : undefined}
            type={isSecret(arg, panel.fields) ? "password" : arg.kind === "int" || arg.kind === "float" ? "number" : "text"}
            onChange={(e) => set(e.target.value)}
          />
        )}
        {arg.help ? <small className="muted">{arg.help}</small> : null}
      </div>
    );
  };
  const folded = command.args.filter((arg) => foldsAway(arg, panel.fields, row?.plan.filled));

  return (
    <form ref={form} className={row ? "row-form" : undefined} onSubmit={(event) => void submit(event)}>
      {row ? <h3>{row.plan.title}</h3> : null}
      {command.args.filter((arg) => !folded.includes(arg)).map(field)}
      {folded.length ? (
        <details className="technical" open={foldOpen} onToggle={(event) => setFoldOpen(event.currentTarget.open)}>
          <summary>{say(t("Technical details ({count})"), { count: folded.length })}</summary>
          {folded.map(field)}
        </details>
      ) : null}
      {problem ? <p className="error" role="alert">{problem}</p> : null}
      <div className="row">
        <button type="submit" className="primary" disabled={busy}>
          {armed ? t("Click again to run") : t("Run")}
        </button>
        {row ? (
          <button type="button" onClick={row.onClose}>{t("Close")}</button>
        ) : (
          <>
            <button type="button" onClick={keepDefaults}>
              {t("Save as default")}
            </button>
            <button
              type="button"
              onClick={() => setValues({ ...(panel.args ?? {}), ...(prefs.defaults[key] ?? {}) })}
            >
              {t("Restore defaults")}
            </button>
          </>
        )}
      </div>
      <div role="status" aria-busy={busy}><Output text={output} /></div>
    </form>
  );
}
