import { afterEach, expect, test, vi } from "vitest";

import { consoleAllows, keepConsole, looksHashed, showToEveryone, splitTechnical } from "./technical";
import type { Manifest } from "./types";

const HASH = "9f86d081884c7d659a2feaa0c55ad015";
const manifest = (show: string[] = []): Manifest =>
  ({ version: 1, locale: "en", modules: [], issues: [], technical_fields: { patterns: ["*_id", "etag"], show } });
const names = (pairs: [string, unknown][]) => pairs.map(([name]) => name);
const pairs: [string, unknown][] = [["title", "Lamp"], ["Batch_ID", 7], ["etag", "x"], ["sum", HASH], ["rack", "B"]];

afterEach(() => vi.unstubAllGlobals());

test("ids, etags and hashes fold; what the panel or an admin shows stays", () => {
  keepConsole(manifest(["shop/queue:etag"]), "viewer");
  const where = { area: "shop", panel: "queue" };
  expect(names(splitTechnical(where, pairs).folded)).toEqual(["Batch_ID", "sum"]);
  expect(names(splitTechnical({ area: "shop", panel: "other", technical: ["ra?k"], show: ["sum", "batch*"] }, pairs).folded)).toEqual(["etag", "rack"]);
  // a person may keep everything open (settings.technical = "shown")
  expect(splitTechnical(where, pairs, true)).toEqual({ shown: pairs, folded: [] });
});

test("a hash is told from words, paths and sentences", () => {
  expect([HASH, `W/"${HASH}"`, "sha256AbCdEf0123456789GhIjKl0123456789"].map(looksHashed)).toEqual([true, true, true]);
  expect(["a-long-page-name-with-words-2026-Final", "Hello there, this is a sentence of 1 line", 12, null].map(looksHashed)).toEqual([false, false, false, false]);
});

test("a role holds what the lower ones may; an unknown one is left to the daemon", () => {
  keepConsole(manifest(), "operator");
  expect([consoleAllows("viewer"), consoleAllows("operator"), consoleAllows("admin")]).toEqual([true, true, false]);
  keepConsole(manifest(), "contributor");
  expect([consoleAllows("viewer"), consoleAllows("contributor"), consoleAllows("operator")]).toEqual([true, true, false]);
  keepConsole(manifest(), undefined);
  expect(consoleAllows("admin")).toBe(true);
});

test("an admin shows a field to everyone: added to the list the daemon has now", async () => {
  keepConsole(manifest(), "admin");
  const sent: unknown[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    if (init.method === "POST") sent.push([url, JSON.parse(String(init.body))]);
    return new Response(JSON.stringify({ keys: [{ key: "core.ui.show_fields", value: ["shop/other:sum"] }] }));
  }));
  const where = { area: "shop", panel: "queue" };
  await showToEveryone(where, "sum");
  expect(sent).toEqual([["/api/v1/ui/config/edit", { set: { "core.ui.show_fields": ["shop/other:sum", "shop/queue:sum"] } }]]);
  expect(names(splitTechnical(where, pairs).folded)).toEqual(["Batch_ID", "etag"]);
});
