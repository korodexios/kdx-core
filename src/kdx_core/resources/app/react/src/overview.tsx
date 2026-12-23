import { useEffect, useState } from "react";

import { STATE_WORDS, amount, barWidth, cardValue, formatted, needsYou, partWidth, unreadCard, urgent, used } from "./kdx";
import type { Area, CardValue, OverviewData, Status } from "./kdx";
import { useT } from "./state";

// Is everything all right: one sentence, then bars drawn to one scale, then the latest events.
export function Overview({ data }: { data: OverviewData }) {
  const t = useT();
  return (
    <div className="overview">
      <p className={`big-sentence state-${data.state}`} role="status">{data.sentence}</p>
      {data.bars.map((bar) => (
        <section key={bar.label} className="ov-bar">
          <h2>
            {bar.label}{" "}
            <small className="muted">
              {t("{used} of {total}").replace("{used}", amount(used(bar), bar.kind)).replace("{total}", amount(bar.total, bar.kind))}
            </small>
          </h2>
          <div className="ov-track" aria-hidden="true" style={{ width: `${barWidth(bar, data.bars)}%` }}>
            {bar.parts.map((part) => (
              <i key={part.label} className={part.state ? `state-${part.state}` : ""} title={part.label} style={{ width: `${partWidth(part, bar)}%` }} />
            ))}
          </div>
          <ul className="ov-parts">
            {bar.parts.map((part) => (
              <li key={part.label}>
                {part.label} <b>{amount(part.value, bar.kind)}</b>{" "}
                {part.state ? <small className="muted">{t(STATE_WORDS[part.state])}</small> : null}
              </li>
            ))}
          </ul>
          {bar.note ? <p className="muted">{bar.note}</p> : null}
        </section>
      ))}
      {data.events.length ? (
        <>
          <h2>{t("Latest")}</h2>
          <ul className="ov-events">
            {data.events.map((item, index) => (
              <li key={index}>
                <time className="muted">{formatted(item.at, "time") ?? ""}</time>
                <span>{item.text}</span>
                {item.state ? <small className="muted">{t(STATE_WORDS[item.state])}</small> : null}
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {data.at ? <p className="muted">{t("As of {time}").replace("{time}", formatted(data.at, "time") ?? "")}</p> : null}
    </div>
  );
}

// The top of Home: what needs the person, worst first, then the modules' numbers; the ones with
// nothing in them are folded.
export function HomeNow({ status, areas, go }: { status: Status | null; areas: Area[]; go: (area: string, panel: string) => void }) {
  const t = useT();
  const cards = areas.flatMap((area) => (area.cards ?? []).map((card) => ({ area, card, key: `${area.id}.${card.id}` })));
  const [values, setValues] = useState<Record<string, CardValue>>({});
  const keys = cards.map((item) => item.key).join(",");
  useEffect(() => {
    const read = () =>
      cards.forEach(({ card, key }) => {
        cardValue(card)
          .then((value) => setValues((now) => ({ ...now, [key]: value })))
          .catch((reason) => setValues((now) => ({ ...now, [key]: unreadCard(reason) })));
      });
    read();
    const timer = window.setInterval(read, 30000);
    return () => window.clearInterval(timer);
  }, [keys]); // the cards, not each new array that names them
  const needs = needsYou(status, areas, values, t);
  const known = status !== null && cards.every((item) => values[item.key]);
  const quiet = cards.filter((item) => values[item.key]?.zero && !urgent(values[item.key]?.state));
  const tiles = (list: typeof cards) => (
    <div className="tiles">
      {list.map(({ area, card, key }) => {
        const value = values[key];
        const inner = (
          <>
            <strong>{value?.text ?? "…"}</strong><span className="muted">{card.label}</span>
            {value?.state ? <small className="muted">{t(STATE_WORDS[value.state])}</small> : null}
          </>
        );
        const look = `tile${value?.state ? ` state-${value.state}` : ""}`;
        return card.opens ? (
          <button key={key} type="button" className={look} data-card={key} title={area.title} onClick={() => go(area.id, card.opens ?? "")}>{inner}</button>
        ) : (
          <div key={key} className={look} data-card={key} title={area.title}>{inner}</div>
        );
      })}
    </div>
  );
  const shown = cards.filter((item) => !quiet.includes(item));
  return (
    <>
      <p className={`big-sentence state-${needs[0]?.word ?? "ok"}`} role="status" data-home="now">
        {needs.length ? t("Needs you: {n}").replace("{n}", String(needs.length)) : known ? t("Nothing needs you") : t("Loading…")}
      </p>
      {needs.length ? (
        <ul className="needs">
          {needs.map((need) => (
            <li key={need.text}>
              <button type="button" className={`need state-${need.word}`} onClick={() => go(need.area, need.panel)}>
                <small className="muted">{t(STATE_WORDS[need.word])}</small> <span>{need.text}</span>
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      {shown.length ? (<><h2>{t("Your modules")}</h2>{tiles(shown)}</>) : null}
      {quiet.length ? (
        <details className="fold" data-fold="quiet">
          <summary>{t("Empty: {n}").replace("{n}", String(quiet.length))}</summary>
          {tiles(quiet)}
        </details>
      ) : null}
    </>
  );
}
