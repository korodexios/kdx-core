import { expect, test } from "vitest";

import { donePercent, moves, roughly, runArgs } from "./progress";
import type { RunData } from "./progress";

const data = (more: Partial<RunData> = {}): RunData => ({ sentence: "x", state: "running", steps: [], id: "job-12", ...more });

test("a run says how far it is, when it knows", () => {
  expect(donePercent(data({ done: 6, total: 12 }))).toBe(50);
  expect(donePercent(data({ done: 0, total: 12 }))).toBe(0);
  expect(donePercent(data())).toBeNull();
  expect([roughly(45.4), roughly(300), roughly(5000)]).toEqual(["45 s", "5 min", "83 min"]);
});

test("only work that moves can be cancelled", () => {
  expect(moves(data())).toBe(true);
  expect(moves(data({ state: "done" }))).toBe(false);
});

test("the buttons name the job and the step", () => {
  const button = { command: "scans retry", args: { job: "{id}", step: "{step}", fast: true } };
  expect(runArgs(button, data(), "ocr")).toEqual({ job: "job-12", step: "ocr", fast: true });
});
