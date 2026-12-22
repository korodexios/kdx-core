import { afterEach, expect, test } from "vitest";

import { declaredAreas, readRoute } from "./frame";
import type { ModuleSpec } from "./types";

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
