import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { areaCounts, bubblesOf, countRoutes, countWords, describeCounts, pollCounts, ribbonBubble } from "./counts";
import type { Area } from "./frame";
import type { Counts, PanelSpec } from "./types";

const same = (text: string) => text;
const panel = (id: string, counts?: string): PanelSpec => ({ id, type: "table", title: id, help: "", refresh: 0, counts });
const area = (over: Partial<Area>): Area =>
  ({ id: "shop", title: "Shop", icon: "", position: "top", builtin: false, panels: [], ...over });

const settle = () => vi.advanceTimersByTimeAsync(0);
let hidden = false;

beforeEach(() => {
  vi.useFakeTimers();
  hidden = false;
  vi.spyOn(document, "hidden", "get").mockImplementation(() => hidden);
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function daemon(answer: (url: string) => unknown) {
  const asked = vi.fn(async (url: string, _init?: RequestInit) => {
    const body = answer(url);
    return new Response(JSON.stringify(body ?? { error: "no" }), { status: body ? 200 : 500 });
  });
  vi.stubGlobal("fetch", asked);
  return asked;
}

test("an area counts what it declares, else the sum of its screens", () => {
  const panels = [panel("a", "/a"), panel("b", "/b"), panel("c")];
  const answers = { "/a": { error: 1, waiting: 2 }, "/b": { waiting: 3 }, "/own": { running: 9 } };
  expect(areaCounts(area({ panels }), answers)).toEqual({ error: 1, waiting: 5 });
  expect(areaCounts(area({ panels, counts: "/own" }), answers)).toEqual({ running: 9 });
  expect(countRoutes([area({ panels, counts: "/own" }), area({ panels: [panel("a", "/a")] })])).toEqual(["/own", "/a", "/b"]);
});

test("up to three bubbles, the most severe first; the ribbon gets one with the sum", () => {
  const counts: Counts = { running: 4, warning: 3, waiting: 120, error: 1 };
  expect(bubblesOf(counts, {}, same)).toEqual([
    { state: "error", text: "1", title: "Errors: 1" },
    { state: "waiting", text: "99+", title: "Waiting for you: 120" },
    { state: "warning", text: "3", title: "Warnings: 3" },
  ]);
  expect(ribbonBubble({ waiting: 2, running: 4 }, {}, same)).toEqual({ state: "waiting", text: "6", title: "Waiting for you: 2, Running: 4" });
  expect(ribbonBubble({}, {}, same)).toBeNull();
  expect(describeCounts("Queue", { waiting: 2 }, {}, same)).toBe("Queue: Waiting for you: 2");
  expect(describeCounts("Queue", { ok: 2 }, {}, same)).toBeUndefined();
});

test("the person says which states show, and whether as a number or a dot", () => {
  const counts: Counts = { error: 1, waiting: 2 };
  expect(bubblesOf(counts, { bubbles: ["waiting"], bubble_style: "dot" }, same)).toEqual([{ state: "waiting", text: "", title: "Waiting for you: 2" }]);
  expect(bubblesOf(counts, { bubbles: [] }, same)).toEqual([]);
  expect(countWords(counts, { bubbles: ["error"] }, same)).toBe("Errors: 1");
});

test("the routes are asked at once and every 15 seconds; only real counts are kept", async () => {
  const asked = daemon(() => ({ error: "2", waiting: 1.9, warning: -1, running: "many", ok: 5 }));
  const changed = vi.fn();
  const poll = pollCounts(["/a"], changed);
  await settle();
  expect(changed).toHaveBeenLastCalledWith({ "/a": { error: 2, waiting: 1 } });
  expect(asked.mock.calls[0][1]?.signal).toBeInstanceOf(AbortSignal); // a hung route ends as a failure
  await vi.advanceTimersByTimeAsync(15000);
  expect(asked).toHaveBeenCalledTimes(2);
  expect(changed).toHaveBeenCalledTimes(1); // the same answer draws nothing again
  poll.stop();
  await vi.advanceTimersByTimeAsync(60000);
  expect(asked).toHaveBeenCalledTimes(2);
});

test("a hidden tab asks nothing and asks at once when it is seen again", async () => {
  const asked = daemon(() => ({ waiting: 1 }));
  hidden = true;
  const poll = pollCounts(["/a"], () => undefined);
  await vi.advanceTimersByTimeAsync(60000);
  expect(asked).not.toHaveBeenCalled();
  hidden = false;
  document.dispatchEvent(new Event("visibilitychange"));
  await settle();
  expect(asked).toHaveBeenCalledTimes(1);
  poll.stop();
});

test("a route that fails shows nothing and is asked less and less often; the others go on", async () => {
  let broken = false;
  const asked = daemon((url) => (url === "/bad" && broken ? undefined : { waiting: 1 }));
  const changed = vi.fn();
  const poll = pollCounts(["/bad", "/good"], changed);
  await settle();
  broken = true;
  await vi.advanceTimersByTimeAsync(15000);
  expect(changed).toHaveBeenLastCalledWith({ "/bad": {}, "/good": { waiting: 1 } });
  const bad = () => asked.mock.calls.filter(([url]) => url === "/bad").length;
  await vi.advanceTimersByTimeAsync(15000 * 6); // rounds 3 to 8: skipped, asked, three skipped, asked
  expect(bad()).toBe(4);
  poll.stop();
});

test("an answer that comes after the stop (a sign-out) is dropped", async () => {
  let answer: (value: Response) => void = () => undefined;
  vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((resolve) => (answer = resolve))));
  const changed = vi.fn();
  const poll = pollCounts(["/a"], changed);
  poll.stop();
  answer(new Response(JSON.stringify({ waiting: 1 })));
  await settle();
  expect(changed).not.toHaveBeenCalled();
});
