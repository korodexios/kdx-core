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

const answers = (...list: (Response | Error)[]) =>
  vi.fn(async () => {
    const next = list.shift();
    if (!next || next instanceof Error) throw next ?? new Error("asked too often");
    return next;
  });
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status });

test("a job is followed on after a failed request, and given up when nobody knows it", async () => {
  vi.useFakeTimers();
  try {
    const started = { ok: true, job: { id: "j1" } };
    const done = { state: "done", output: "ready" };
    vi.stubGlobal("fetch", answers(json(started), new Error("network down"), json({ error: "busy" }, 503), json(done)));
    const followed = runCommand("demo", []);
    await vi.runAllTimersAsync();
    expect(await followed).toEqual({ ok: true, output: "ready", outcome: "" });
    vi.stubGlobal("fetch", answers(json(started), json({ error: "unknown job" }, 404)));
    expect(await runCommand("demo", [])).toEqual({ ok: false, output: "unknown job" });
  } finally {
    vi.useRealTimers();
  }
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
