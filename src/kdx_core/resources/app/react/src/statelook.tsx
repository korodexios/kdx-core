import { useEffect, useRef, useState } from "react";

import { applyLook, BUBBLE_STATES, faintStates, STATE_ORDER, STATE_WORDS, stateColour, stateLookChange } from "./kdx";
import type { State, StateChoice } from "./kdx";
import { StateIcon } from "./cells";
import { useApp, useT } from "./state";

// The colour field saves once, when the person has chosen; React's own onChange fires on every move.
function Colour({ id, value, onPick }: { id: string; value: string; onPick: (value: string) => Promise<boolean> }) {
  const field = useRef<HTMLInputElement>(null);
  useEffect(() => {
    field.current!.value = value; // only when it changes: a picker that is open keeps its colour
  }, [value]);
  useEffect(() => {
    const input = field.current!;
    const chosen = () => void onPick(input.value).then((kept) => {
      if (!kept) input.value = value; // refused: the colour stays as it was
    });
    input.addEventListener("change", chosen);
    return () => input.removeEventListener("change", chosen);
  });
  return <input ref={field} id={id} type="color" />;
}

/** Settings: the colour of each state, which states show as bubbles, a number or a dot. */
export function StateLook() {
  const t = useT();
  const { prefs, save } = useApp();
  const [problem, setProblem] = useState("");
  const [, redraw] = useState(0);
  const mine: StateChoice = prefs.settings.states ?? {};
  const bubbles = mine.bubbles ?? BUBBLE_STATES;
  // the theme and the person's colours are on the page now: read what they came to
  useEffect(() => {
    applyLook(prefs.settings);
    redraw((n) => n + 1);
  }, [prefs.settings]);

  const change = async (changes: () => Promise<Record<string, unknown>>): Promise<boolean> => {
    try {
      await save(await changes());
      setProblem("");
      return true;
    } catch (reason) {
      setProblem((reason as Error).message); // the daemon says what is wrong with a colour
      return false;
    }
  };
  const set = (next: StateChoice) => change(() => stateLookChange(mine, next));
  const toggle = (state: State, on: boolean) =>
    void set({ ...mine, bubbles: BUBBLE_STATES.filter((item) => (item === state ? on : bubbles.includes(item))) });

  return (
    <>
      <div className="setting">
        <label htmlFor="look-technical">{t("Always show technical details")}</label>
        <input id="look-technical" type="checkbox" checked={prefs.settings.technical === "shown"}
          onChange={(e) => void change(async () => ({ settings: { technical: e.target.checked ? "shown" : null } }))} />
      </div>
      <h2>{t("Status colours")}</h2>
      {STATE_ORDER.map((state) => (
        <div key={state} className="setting">
          <label htmlFor={`look-state-${state}`}>{t(STATE_WORDS[state])}</label>
          <Colour id={`look-state-${state}`} value={stateColour(state) || mine.colors?.[state] || "#808080"}
            onPick={(colour) => set({ ...mine, colors: { ...mine.colors, [state]: colour } })} />
          <span className={`chip state-${state}`}><StateIcon state={state} />{t(STATE_WORDS[state])}</span>
          {BUBBLE_STATES.includes(state) ? (
            <label className="inline">
              <input id={`look-bubble-${state}`} type="checkbox" checked={bubbles.includes(state)} onChange={(e) => toggle(state, e.target.checked)} />{" "}
              {t("Show as a bubble")}
            </label>
          ) : null}
          {faintStates().includes(state) ? <span className="muted" role="status">{t("Too faint on this theme; the default is used.")}</span> : null}
        </div>
      ))}
      {problem ? <p className="error" role="alert">{problem}</p> : null}
      <div className="setting">
        <label htmlFor="look-bubble-style">{t("Bubbles show")}</label>
        <select id="look-bubble-style" value={mine.bubble_style ?? "number"} onChange={(e) => void set({ ...mine, bubble_style: e.target.value === "dot" ? "dot" : undefined })}>
          <option value="number">{t("Number")}</option>
          <option value="dot">{t("Dot")}</option>
        </select>
        <button type="button" disabled={!Object.keys(mine).length} onClick={() => void set({})}>{t("Reset to defaults")}</button>
      </div>
      <p className="muted">{t("A colour must stand out on the theme you use (3:1). The icon of each state stays, so colour is never the only sign.")}</p>
      <p className="muted">{t("Same in a terminal:")} <code>kdx ui look --state-color waiting=#b45309 --bubbles error,waiting --bubble-style dot --states-reset</code></p>
    </>
  );
}
