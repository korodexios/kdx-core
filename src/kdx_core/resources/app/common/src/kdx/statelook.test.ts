import { afterEach, expect, test, vi } from "vitest";

import { applyLook } from "./frame";
import { faintStates, stateLookChange } from "./statelook";

const root = document.documentElement;
const colour = (name: string) => root.style.getPropertyValue(`--state-${name}`);

afterEach(() => {
  root.removeAttribute("style");
  vi.unstubAllGlobals();
});

test("the person's state colours go on the page; one too faint on this theme does not", () => {
  root.style.setProperty("--kdx-panel", "#ffffff");
  applyLook({ states: { colors: { error: "#8a1c1c", waiting: "#ffee00" } } });
  expect([colour("error"), colour("waiting")]).toEqual(["#8a1c1c", ""]);
  expect(faintStates()).toEqual(["waiting"]);
  applyLook({});
  expect(colour("error")).toBe("");
  expect(faintStates()).toEqual([]);
});

test("only what this page changed is sent, over what another window saved meanwhile", async () => {
  const stored = { settings: { states: { colors: { ok: "#0a5c33" }, bubble_style: "dot" } } };
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(stored))));
  const before = { bubbles: ["error" as const] };
  expect(await stateLookChange(before, { ...before, colors: { error: "#8a1c1c" } })).toEqual({
    settings: { states: { colors: { ok: "#0a5c33", error: "#8a1c1c" }, bubble_style: "dot" } },
  });
  stored.settings.states = { bubble_style: "dot" } as typeof stored.settings.states;
  expect(await stateLookChange({ bubble_style: "dot" }, {})).toEqual({ settings: { states: null } });
  // an empty list stays: no bubbles at all
  expect(await stateLookChange({}, { bubbles: [] })).toEqual({ settings: { states: { bubbles: [], bubble_style: "dot" } } });
});
