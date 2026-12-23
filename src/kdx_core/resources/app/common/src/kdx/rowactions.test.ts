import { expect, test } from "vitest";

import { appliesTo, fillRow, foldsAway, missingIn, rowArgs, rowPlan } from "./rowactions";
import type { ButtonSpec, CliArgSpec, CommandSpec } from "./types";

const row = { id: "a/1", title: "Lamp", state: "new", size: 3, gone: null, token: "t0k", nested: { x: true } };
const action = (over: Partial<ButtonSpec> = {}): ButtonSpec =>
  ({ id: "reply", label: "Reply", command: "tickets reply", args: {}, confirm: false, danger: false, ...over });
const arg = (dest: string, over: Partial<CliArgSpec> = {}): CliArgSpec =>
  ({ dest, flags: [`--${dest}`], positional: false, kind: "str", action: null, nargs: null, choices: [], default: null, required: false, help: "", ...over });
const command = (...args: CliArgSpec[]): CommandSpec =>
  ({ path: "tickets reply", help: "", module: "tickets", remote: true, danger: false, role: "operator", args });

test("a button belongs to the rows whose columns hold the named values", () => {
  expect(appliesTo(action(), row)).toBe(true);
  expect(appliesTo(action({ when: { state: ["new", "old"], size: ["3"] } }), row)).toBe(true);
  expect(appliesTo(action({ when: { state: ["New"] } }), row)).toBe(false); // case matters
  expect(appliesTo(action({ when: { gone: ["null"] } }), row)).toBe(false);
  expect(appliesTo(action({ when: { nowhere: ["undefined"] } }), row)).toBe(false);
});

test("{column} is filled from the row, encoded only in an address", () => {
  expect(fillRow("/x?id={id}&n={nested.x}", row, true)).toBe("/x?id=a%2F1&n=true");
  expect(rowArgs({ ticket: "{id}", gone: "{gone}", fast: true }, row)).toEqual({ ticket: "a/1", gone: "", fast: true });
});

test("a form from a row: what the row knows is filled and folded, a secret never is", () => {
  const wanted = action({ args: { ticket: "{id}", note: "", lost: "{gone}", token: "{token}", pin: "{size}", mode: "fast" } });
  const plan = rowPlan(wanted, row, [{ key: "title", label: "Title" }], command(arg("ticket"), arg("pin", { secret: true })), (text) => text);
  expect(plan.values).toEqual({ ticket: "a/1", note: "", mode: "fast" });
  expect([...plan.filled]).toEqual(["ticket"]);
  expect(plan.title).toBe("Reply: Lamp");
  expect(rowPlan(wanted, row, [{ key: "gone", label: "" }], undefined, (text) => text).title).toBe("Reply");
});

test("what a form folds away, and the first thing still missing", () => {
  expect(foldsAway(arg("ticket"), {}, new Set(["ticket"]))).toBe(true);
  expect(foldsAway(arg("actor"), { actor: { hidden: true } })).toBe(true);
  expect(foldsAway(arg("as_json"), {})).toBe(true);
  expect(foldsAway(arg("as_json"), { as_json: { hidden: false } })).toBe(false);
  const note = arg("note", { required: true });
  expect(missingIn(command(arg("x"), note), { x: "" })).toBe(note);
  expect(missingIn(command(note), { note: " " })).toBe(note);
  expect(missingIn(command(note), { note: "why" })).toBeUndefined();
  expect(missingIn(command(arg("yes", { required: true, kind: "flag" })), {})).toBeUndefined();
});
