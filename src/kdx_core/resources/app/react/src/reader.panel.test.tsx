import { act, cleanup, fireEvent, render } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { PanelSpec, ReaderAction } from "./kdx";
import { Panel } from "./panels";
import { AppProvider } from "./state";

const notes = [
  { id: "a/1", title: "Pump", by: "mira", state: "waiting" },
  { id: "b", title: "Fuse", by: "oto" },
];
const command = (dest: string) => ({ dest, flags: [dest], positional: true, kind: "str", choices: [], default: null, help: "" });
const panel: PanelSpec = {
  id: "review", type: "reader", title: "Review", help: "", refresh: 0, source: "/api/v1/desk/notes", path: "items",
  item: { key: "id", title: "title", note: "note", by: "by", at: "at", state: "state" },
  detail: { source: "/api/v1/desk/note?id={id}", path: "", kind: "markdown" }, empty: "Nothing waits for you",
  actions: [{ id: "yes", label: "Approve", command: "desk decide", args: { id: "{id}" }, confirm: true, danger: false, ask: "Sure?", done: "It is in." } as ReaderAction],
};
let left = [...notes];
let sent: unknown[] = [];

beforeEach(() => {
  left = [...notes];
  sent = [];
  window.location.hash = "#/desk/review";
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const path = String(url);
    let answer: unknown = {};
    if (path.startsWith("/api/v1/desk/notes")) answer = { items: left };
    else if (path.startsWith("/api/v1/desk/note")) answer = { text: `**${decodeURIComponent(path.split("=")[1])}**`, kind: "markdown", warning: "Old." };
    else if (path.startsWith("/api/v1/ui/catalog")) answer = { commands: [{ path: "desk decide", args: [command("id")] }] };
    else if (path.startsWith("/api/v1/rpc")) {
      sent.push(JSON.parse(String(init?.body)));
      left = left.slice(1);
      answer = { ok: true, job: { id: "j1" } };
    } else if (path.startsWith("/api/v1/jobs")) answer = { state: "done", output: "a/1: yes" };
    return new Response(JSON.stringify(answer), { status: 200, headers: { "Content-Type": "application/json" } });
  }));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("the first item is open and in the address, an answer asks, runs and offers the next", async () => {
  const width = vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(1200);
  const settle = () => act(async () => { for (let i = 0; i < 6; i += 1) await new Promise((resolve) => setTimeout(resolve)); });
  const { container } = render(<AppProvider><Panel module="desk" panel={panel} /></AppProvider>);
  const text = (selector: string) => container.querySelector(selector)?.textContent;
  const click = (selector: string) => fireEvent.click(container.querySelector(selector) as Element);
  await settle();
  expect([...container.querySelectorAll(".reader-row b")].map((node) => node.textContent)).toEqual(["Pump", "Fuse"]);
  expect(window.location.hash).toBe("#/desk/review/a%2F1");
  expect(text(".md strong")).toBe("a/1");
  expect(text(".reader-warning")).toContain("Old.");
  click(".rd-go");
  expect(text(".reader-said")).toBe("Sure?");
  expect(sent).toEqual([]);
  click(".rd-go");
  await settle();
  expect(sent).toEqual([{ command: "desk decide", args: { argv: ["a/1"] }, background: true }]);
  expect(text(".reader-said")).toBe("It is in.");
  expect(text(".rd-go")).toBe("Next");
  click(".rd-go");
  await settle();
  expect(text(".reader-page h2")).toBe("Fuse");
  width.mockRestore();
});
