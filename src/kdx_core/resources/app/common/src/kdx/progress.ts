// The run screen without a framework: the answer of a panel of type "run" (kdx_core.kernel.ui_run)
// and the arguments of its two buttons.
import type { Scalar, State } from "./types";

export interface RunStep {
  id: string;
  label: string;
  state?: State;
  note?: string;
  reason?: string;
}

export interface RunData {
  sentence: string;
  state: State;
  steps: RunStep[];
  id?: string;
  done?: number;
  total?: number;
  left?: number;
  keeps?: string;
  log?: string;
}

export interface RunButton {
  command: string;
  args: Record<string, Scalar>;
}

/** How long it still takes, without the seconds a guess does not have. */
export const roughly = (seconds: number): string => (seconds < 90 ? `${Math.round(seconds)} s` : `${Math.round(seconds / 60)} min`);

/** Whether there is still something to cancel. */
export const moves = (data: RunData): boolean => data.state === "running" || data.state === "waiting";

export const donePercent = (data: RunData): number | null =>
  data.total ? Math.min(100, ((data.done ?? 0) / data.total) * 100) : null;

/** The arguments with the job and the step written in. */
export const runArgs = (button: RunButton, data: RunData, step = ""): Record<string, Scalar> =>
  Object.fromEntries(
    Object.entries(button.args).map(([name, value]) => [
      name,
      typeof value === "string" ? value.split("{id}").join(data.id ?? "").split("{step}").join(step) : value,
    ]),
  );
