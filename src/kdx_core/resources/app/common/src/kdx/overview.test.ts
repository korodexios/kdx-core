import { expect, test } from "vitest";

import { declaredAreas } from "./frame";
import type { Area } from "./frame";
import { amount, barText, barWidth, needsYou, partWidth } from "./overview";
import type { OverviewBar } from "./overview";
import type { ModuleSpec, PanelSpec, Status } from "./types";

const same = (text: string) => text;
const bar = (total: number, kind: OverviewBar["kind"] = "bytes", value = total / 2): OverviewBar =>
  ({ label: "Card", total, kind, parts: [{ label: "Model", value }] });

test("a bar is as long as its size, beside the others of its kind", () => {
  const bars = [bar(24), bar(12), bar(500, "number")];
  expect(bars.map((item) => barWidth(item, bars))).toEqual([100, 50, 100]);
  expect(partWidth(bars[0].parts[0], bars[0])).toBe(50);
  expect(partWidth(bar(10, "number", 20).parts[0], bar(10, "number", 20))).toBe(100); // more than fits
  expect(barWidth(bar(0), [bar(0)])).toBe(100);
  expect(amount(2048, "bytes")).toBe("2.0 KiB");
  expect(amount(7, "number")).toBe("7");
});

test("what needs a person comes worst first and names its screen", () => {
  const card = (id: string, opens?: string) => ({ id, label: id, source: "/api/v1/x", path: "n", opens });
  const areas = [{ id: "desk", title: "Desk", cards: [card("late", "loans"), card("fine"), card("broken")] }] as unknown as Area[];
  const status = { app: { state: "running" }, modules: { total: 1, modules: [{ name: "mail", state: "failed", error: "no key" }] } } as Status;
  const values = { "desk.late": { text: "2", state: "waiting" as const }, "desk.fine": { text: "1", state: "ok" as const }, "desk.broken": { text: "3", state: "error" as const } };
  expect(needsYou(status, areas, values, same).map((need) => need.text)).toEqual(["mail: no key", "Desk · broken: 3", "Desk · late: 2"]);
  expect(needsYou(status, areas, values, same)[2]).toMatchObject({ area: "desk", panel: "loans" });
  const unread = { "desk.fine": { text: "-", unread: true } };
  expect(needsYou(status, areas, unread, same)[1]).toMatchObject({ word: "warning", text: "Desk · fine: could not be read" });
  expect(needsYou(null, areas, {}, same)).toEqual([]);
});

test("Home opens with the panel the project named", () => {
  const panel = { id: "now", type: "overview", title: "Now", help: "", refresh: 0 } as PanelSpec;
  const desk = { module: "desk", title: "Desk", icon: "", order: 1, panels: [panel, { ...panel, id: "overview" }] } as ModuleSpec;
  const home = (named?: string) => declaredAreas([desk], (text) => text, named)[0].panels;
  expect(home("desk/now").map((item) => [item.id, item.from])).toEqual([["now", "desk"], ["overview", undefined]]);
  expect(home("desk/overview").map((item) => item.id)).toEqual(["overview", "summary"]);
  expect(home("desk/gone")).toHaveLength(1);
  expect(home()).toHaveLength(1);
});

test("a bar its parts fill says its size once", () => {
  expect(barText(bar(628, "number", 628), same)).toBe("628");
  expect(barText(bar(628, "number", 14), same)).toBe("14 of 628");
});

test("Home never offers two screens of one name", () => {
  const panel = { id: "main", type: "overview", title: "Overview" } as unknown as PanelSpec;
  const modules = [{ module: "desk", title: "Desk", panels: [panel] }] as unknown as ModuleSpec[];
  const home = declaredAreas(modules, same, "desk/main").find((area) => area.id === "home");
  expect(home?.panels.map((item) => item.title)).toEqual(["Overview", "Summary"]);
});
