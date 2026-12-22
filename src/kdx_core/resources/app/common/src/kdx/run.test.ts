import { afterEach, expect, test, vi } from "vitest";

import { formatted } from "./format";
import { runCommand } from "./run";

afterEach(() => vi.unstubAllGlobals());

test("a refused command and a dead connection are results a form can show", async () => {
  const refusal = { error: "needs the operator role" };
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(refusal), { status: 403 })));
  expect(await runCommand("demo", [])).toEqual({ ok: false, output: "needs the operator role" });
  vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new Error("network down"))));
  expect(await runCommand("demo", [])).toEqual({ ok: false, output: "network down" });
});

test("secrets travel in the body beside the argv", async () => {
  const fetch = vi.fn(async (_url: string, _init?: RequestInit) => new Response(JSON.stringify({ ok: false, error: "no" })));
  vi.stubGlobal("fetch", fetch);
  await runCommand("users add", ["ann"], undefined, { password: "pw" });
  const body = JSON.parse(String(fetch.mock.calls[0]?.[1]?.body)) as { args: unknown };
  expect(body.args).toEqual({ argv: ["ann"], password: "pw" });
});

test("times, sizes and durations are words, not raw numbers", () => {
  expect(formatted(1700000000, "time")).toMatch(/2023/);
  expect(formatted(0, "time")).toBe("-");
  expect(formatted(2048, "bytes")).toBe("2.0 KiB");
  expect(formatted(3700, "duration")).toBe("1 h 1 min");
  expect(formatted("x", "time")).toBeNull();
});
