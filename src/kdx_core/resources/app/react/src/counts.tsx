import { useEffect, useState } from "react";

import { bubblesOf, countRoutes, pollCounts, ribbonBubble } from "./kdx";
import type { AllCounts, Area, Counts } from "./kdx";
import { StateIcon } from "./cells";
import { useApp, useT } from "./state";

/** What waits in each area and screen, asked again every 15 seconds while *on*. */
export function useCounts(areas: Area[], on: boolean): AllCounts {
  const [answers, setAnswers] = useState<AllCounts>({});
  const routes = on ? countRoutes(areas).join("\n") : "";
  useEffect(() => {
    if (!routes) return;
    const poll = pollCounts(routes.split("\n"), setAnswers);
    return () => {
      poll.stop();
      setAnswers({}); // nothing the last person saw stays
    };
  }, [routes]);
  return answers;
}

/** The counters beside a menu item; the item itself says the same in its aria-label. */
export function Bubbles({ counts, sum = false }: { counts: Counts; sum?: boolean }) {
  const t = useT();
  const { prefs } = useApp();
  const choice = prefs.settings.states ?? {};
  const one = sum ? ribbonBubble(counts, choice, t) : null;
  const bubbles = sum ? (one ? [one] : []) : bubblesOf(counts, choice, t);
  if (!bubbles.length) return null;
  return (
    <span className="bubbles" aria-hidden="true">
      {bubbles.map((bubble) => (
        <span key={bubble.state} className={`bubble state-${bubble.state}${bubble.text ? "" : " dot"}`} title={bubble.title}>
          <StateIcon state={bubble.state} />
          {bubble.text}
        </span>
      ))}
    </span>
  );
}
