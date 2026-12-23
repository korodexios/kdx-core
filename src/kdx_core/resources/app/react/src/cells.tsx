import { useEffect, useState } from "react";

import { chartOf, formatted, mediaKind, mediaPath, mediaSource, say, STATE_ICONS, valueState } from "./kdx";
import type { CellKind, ColumnSpec, State } from "./kdx";
import { useT } from "./state";

export const show = (value: unknown, kind?: CellKind): string =>
  formatted(value, kind) ??
  (value === null || value === undefined
    ? "-"
    : typeof value === "object"
      ? JSON.stringify(value)
      : String(value));

/** The drawing of a state, beside its word: a colour never stands alone. */
export function StateIcon({ state }: { state: State }) {
  return (
    <svg className="state-icon" viewBox="0 0 24 24" width="12" height="12" aria-hidden="true">
      <path d={STATE_ICONS[state]} />
    </svg>
  );
}

// A media cell: plays or shows a file of a static mount of this daemon (src/kdx/media.ts).
function Media({ value }: { value: unknown }) {
  const path = mediaPath(value);
  const [url, setUrl] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    let release: () => void = () => undefined;
    mediaSource(path, controller.signal)
      .then((source) => {
        release = source.release;
        setUrl(source.url);
      })
      .catch((reason: Error) => setError(reason.message));
    return () => {
      controller.abort();
      release();
    };
  }, [path]);
  if (!path) return <>{show(value)}</>;
  if (error) return <span className="error">{error}</span>;
  if (!url) return <span className="muted">…</span>;
  switch (mediaKind(path)) {
    case "audio":
      return <audio controls preload="none" src={url} />;
    case "video":
      return <video controls preload="none" src={url} className="media" />;
    case "image":
      return <img src={url} alt={path} className="media" />;
    default:
      return (
        <a href={url} target="_blank" rel="noopener noreferrer">
          {path.split("/").pop()}
        </a>
      );
  }
}

export function Cell({ column, value }: { column: ColumnSpec; value: unknown }) {
  const t = useT();
  if (column.kind === "media") return <Media value={value} />;
  if (column.kind === "code") return <pre className="block">{show(value)}</pre>;
  const chart = chartOf(column, value);
  if (chart) {
    const words = say(t("{n} runs, {low} to {high}"), { n: String(chart.runs), low: chart.low, high: chart.high });
    return (
      <span className="cell-chart">
        <span className="n">{chart.number}</span>
        {chart.dots ? (
          <span className="mini-dots" role="img" aria-label={words} title={words}>{chart.dots.map((at, index) => <i key={index} style={{ left: `${at}%` }} />)}</span>
        ) : (
          <span className="mini-bar" aria-hidden="true"><i style={{ width: `${chart.bar}%` }} /></span>
        )}
      </span>
    );
  }
  if (column.kind !== "chip") return <>{show(value, column.kind)}</>;
  // a chip is a state word: shown in the page's language, the data stays English
  const state = valueState(value, column.states);
  return (
    <span className={`chip${state ? ` state-${state}` : ""}`}>
      {state ? <StateIcon state={state} /> : null}
      {t(show(value))}
    </span>
  );
}

export function Output({ text }: { text: string }) {
  return text ? <pre className="terminal">{text}</pre> : null;
}
