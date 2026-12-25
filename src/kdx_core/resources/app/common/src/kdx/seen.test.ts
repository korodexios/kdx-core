import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { count, forgetSeen, timed } from "./seen";

let sent: { events: Record<string, unknown>[] }[] = [];
let on = true;

beforeEach(() => {
  sent = [];
  on = true;
  forgetSeen();
  vi.useFakeTimers();
  vi.stubGlobal("fetch", async (_path: string, init: RequestInit) => {
    sent.push(JSON.parse(String(init.body)));
    return new Response(JSON.stringify({ counted: 1, on }));
  });
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

test("events wait a little and leave together", async () => {
  count("shelf", "export", { words: { format: "pdf" } });
  await expect(timed("shelf", "import", () => Promise.reject(new Error("no")))).rejects.toThrow("no");
  await vi.advanceTimersByTimeAsync(2100);
  expect(sent).toHaveLength(1);
  expect(sent[0].events).toMatchObject([
    { kind: "events", module: "shelf", name: "export", words: { format: "pdf" } },
    { module: "shelf", name: "import", ended: "failed" },
  ]);
});

test("a daemon that does not count is not asked again", async () => {
  on = false;
  count("shelf", "export");
  await vi.advanceTimersByTimeAsync(2100);
  count("shelf", "export");
  await vi.advanceTimersByTimeAsync(2100);
  expect(sent).toHaveLength(1);
});
