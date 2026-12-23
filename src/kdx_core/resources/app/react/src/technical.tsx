import { useEffect, useRef, useState } from "react";

import { drawMarkdown, mayShowToEveryone, say, showToEveryone, splitTechnical } from "./kdx";
import type { CellKind, FieldPlace, Pairs } from "./kdx";
import { show } from "./cells";
import { useApp, useT } from "./state";

/** A text nobody has checked, drawn as DOM nodes and never as HTML (src/kdx/markdown.js). */
function Markdown({ text }: { text: string }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => box.current?.replaceChildren(drawMarkdown(text)), [text]);
  return <div ref={box} className="md" />;
}

/** The fields of one record: what people read, then a closed fold with ids, ETags and hashes. */
export function FieldList({ place, pairs, kinds = {}, labels = {} }: {
  place: FieldPlace; pairs: Pairs; kinds?: Record<string, CellKind>; labels?: Record<string, string>;
}) {
  const t = useT();
  const { prefs } = useApp();
  const [, redraw] = useState(0);
  const [problem, setProblem] = useState("");
  const { shown, folded } = splitTechnical(place, pairs, prefs.settings.technical === "shown");
  const keep = (name: string) =>
    showToEveryone(place, name)
      .then(() => redraw((n) => n + 1))
      .catch((reason: Error) => setProblem(reason.message));
  const line = ([name, value]: [string, unknown], technical: boolean) => (
    <tr key={name}>
      <th scope="row">{labels[name] ?? name}</th>
      <td>
        {technical ? <code>{show(value, kinds[name])}</code> : kinds[name] === "markdown" ? <Markdown text={show(value)} /> : show(value, kinds[name])}
        {technical && mayShowToEveryone(place, name) ? (
          <button type="button" className="small" aria-label={say(t("Show {field} to everyone"), { field: name })} onClick={() => void keep(name)}>
            {t("Show to everyone")}
          </button>
        ) : null}
      </td>
    </tr>
  );
  return (
    <>
      <table className="fields"><tbody>{shown.map((pair) => line(pair, false))}</tbody></table>
      {folded.length ? (
        <details className="technical">
          <summary>{say(t("Technical details ({count})"), { count: folded.length })}</summary>
          <table className="fields"><tbody>{folded.map((pair) => line(pair, true))}</tbody></table>
        </details>
      ) : null}
      {problem ? <p className="error" role="alert">{problem}</p> : null}
    </>
  );
}
