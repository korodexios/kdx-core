import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { PanelSpec, ReaderAction } from "../kdx";
import { loadState } from "../state";
import ReaderPanel from "./ReaderPanel.vue";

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
afterEach(() => vi.unstubAllGlobals());

test("the first item is open and in the address, an answer asks, runs and offers the next", async () => {
  await loadState();
  const wrapper = mount(ReaderPanel, { props: { module: "desk", panel }, attachTo: document.body });
  Object.defineProperty(wrapper.element, "clientWidth", { value: 1200 });
  const settle = async () => { for (let i = 0; i < 6; i += 1) await flushPromises(); };
  await settle();
  expect(wrapper.findAll(".reader-row").map((row) => row.get("b").text())).toEqual(["Pump", "Fuse"]);
  expect(window.location.hash).toBe("#/desk/review/a%2F1");
  expect(wrapper.get(".md strong").text()).toBe("a/1");
  expect(wrapper.get(".reader-warning").text()).toContain("Old.");
  await wrapper.get(".rd-go").trigger("click");
  expect(wrapper.get(".reader-said").text()).toBe("Sure?");
  expect(sent).toEqual([]);
  await wrapper.get(".rd-go").trigger("click");
  await settle();
  expect(sent).toEqual([{ command: "desk decide", args: { argv: ["a/1"] }, background: true }]);
  expect(wrapper.get(".reader-said").text()).toBe("It is in.");
  await vi.waitFor(() => expect(wrapper.get(".rd-go").text()).toBe("Next"));
  await wrapper.get(".rd-go").trigger("click");
  await settle();
  expect(wrapper.get("h2").text()).toBe("Fuse");
  wrapper.unmount();
});
