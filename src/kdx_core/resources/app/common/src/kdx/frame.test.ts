import { afterEach, expect, test } from "vitest";

import { declaredAreas, menusOf, readRoute, writeRoute } from "./frame";
import type { Area } from "./frame";
import type { Frame, ModuleSpec } from "./types";

const entry = (module: string, panels: Record<string, unknown>[]): ModuleSpec =>
  ({ module, title: module, icon: "", order: 1, help: "", cards: [], panels }) as unknown as ModuleSpec;

afterEach(() => window.history.replaceState(null, "", "/"));

test("the app leaves out the panel in which the console frames the app itself", () => {
  window.history.replaceState(null, "", "/app/");
  const page = { id: "page", type: "embed", title: "Application", src: "/app/", height: "fill" };
  const other = { id: "map", type: "embed", title: "Map", src: "/map/", height: 400 };
  const areas = declaredAreas([entry("web_app", [page]), entry("maps", [page, other])], (text) => text);
  expect(areas.map((area) => area.id)).toEqual(["home", "maps", "settings"]);
  expect(areas[1].panels.map((panel) => panel.id)).toEqual(["map"]);
});

test("a cut address opens the start page instead of a blank one", () => {
  expect(readRoute("#/%")).toBeNull();
  expect(readRoute("#/demo/%E0%A4%A")).toBeNull();
});

const area = (count: number): Area =>
  ({ id: "a", title: "A", icon: "", position: "top", builtin: false, panels: Array.from({ length: count }, (_, at) => ({ id: `p${at}` })) }) as unknown as Area;
const frame = (kind: Frame["kind"], side_list: Frame["side_list"] = "auto"): Frame => ({ kind, side_list });

test("the second menu hides while it holds one item, unless somebody keeps it", () => {
  expect(menusOf(area(1), {}, undefined)).toEqual({ kind: "two", items: "" });
  expect(menusOf(area(2), {}, undefined)).toEqual({ kind: "two", items: "list" });
  expect(menusOf(area(1), { side_list: "always" }, frame("two"))).toEqual({ kind: "two", items: "list" });
  expect(menusOf(area(1), {}, frame("two", "always"))).toEqual({ kind: "two", items: "list" });
  // the person's word is the last one
  expect(menusOf(area(1), { side_list: "auto" }, frame("two", "always")).items).toBe("");
});

test("one menu or a row of areas shows a few items as chips and a long list as a list", () => {
  for (const kind of ["one", "tabs"] as const) {
    expect(menusOf(area(1), {}, frame(kind)).items).toBe("");
    expect(menusOf(area(3), {}, frame(kind)).items).toBe("chips");
    expect(menusOf(area(11), {}, frame(kind)).items).toBe("list");
  }
});

test("a wall display has no menu; on a phone it gets the row of areas back", () => {
  expect(menusOf(area(3), { side_list: "always" }, frame("none"))).toEqual({ kind: "none", items: "" });
  expect(menusOf(area(3), {}, frame("none"), true)).toEqual({ kind: "one", items: "chips" });
});

test("a screen the person opened is a step for Back, the start is none", () => {
  window.history.replaceState(null, "", "/app/?x=1");
  const before = window.history.length;
  writeRoute("home", "overview", false);
  expect(window.location.hash).toBe("#/home/overview");
  expect(window.history.length).toBe(before);
  writeRoute("demo", "one");
  writeRoute("demo", "one");
  expect(window.history.length).toBe(before + 1);
  writeRoute("demo", "two", false); // the app corrects the address by itself
  expect(window.history.length).toBe(before + 1);
  expect(window.location.search + window.location.hash).toBe("?x=1#/demo/two");
});
