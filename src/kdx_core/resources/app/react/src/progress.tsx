import { useState } from "react";

import { STATE_WORDS, argvFrom, donePercent, formatted, moves, runArgs, runCommand } from "./kdx";
import type { PanelSpec, RunButton, RunData } from "./kdx";
import { useApp, useT } from "./state";

// Work somebody waits for: a sentence, a bar, the steps in words, the log folded. Cancelling asks
// first and says what stays; a failed step can be tried again from there.
export function Run({ data, panel }: { data: RunData; panel: PanelSpec }) {
  const t = useT();
  const { commands } = useApp();
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [output, setOutput] = useState("");
  const known = (button?: RunButton) => commands.find((item) => item.path === button?.command);
  const press = async (button: RunButton | undefined, step = "") => {
    const command = known(button);
    if (!command || !button || busy) return;
    setAsking(false);
    setBusy(true);
    setOutput((await runCommand(command.path, argvFrom(command, runArgs(button, data, step)), setOutput)).output);
    setBusy(false);
  };
  const percent = donePercent(data);
  const left = data.left === undefined ? "" : t("About {time} left").replace("{time}", formatted(data.left, "duration") ?? "");
  return (
    <div className="run-panel">
      <p className={`big-sentence state-${data.state}`} role="status">{data.sentence}</p>
      {percent === null ? null : (
        <div className="run-bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(percent)} aria-label={t("How far it is")}>
          <i className={`state-${data.state}`} style={{ width: `${percent}%` }} />
        </div>
      )}
      {left ? <p className="muted">{left}</p> : null}
      <ol className="run-steps">
        {data.steps.map((step) => (
          <li key={step.id} className={step.state ? `state-${step.state}` : "later"} data-step={step.id}>
            <div className="run-line">
              <small className="state-word">{step.state ? t(STATE_WORDS[step.state]) : t("Not yet")}</small>
              <span>{step.label}</span>
              {step.note ? <small className="muted">{step.note}</small> : null}
            </div>
            {step.reason ? <pre>{step.reason}</pre> : null}
            {step.state === "error" && known(panel.retry) ? (
              <button type="button" disabled={busy} onClick={() => void press(panel.retry, step.id)}>{t("Try again from here")}</button>
            ) : null}
          </li>
        ))}
      </ol>
      {moves(data) && known(panel.cancel) ? (
        <div className="run-ask">
          {asking ? (
            <>
              <p role="alert"><b>{t("Really cancel?")}</b> {data.keeps}</p>
              <button type="button" onClick={() => setAsking(false)}>{t("Keep it running")}</button>
              <button type="button" className="danger" onClick={() => void press(panel.cancel)}>{t("Yes, cancel")}</button>
            </>
          ) : (
            <button type="button" className="danger" disabled={busy} onClick={() => setAsking(true)}>{t("Cancel this work")}</button>
          )}
        </div>
      ) : null}
      {data.log ? <details className="fold" data-fold="log"><summary>{t("Log")}</summary><pre className="log">{data.log}</pre></details> : null}
      <div role="status" aria-busy={busy}>{output ? <pre className="terminal">{output}</pre> : null}</div>
    </div>
  );
}
