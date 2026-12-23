import { flushPromises, mount } from "@vue/test-utils";
import type { VueWrapper } from "@vue/test-utils";
import { afterEach, expect, test, vi } from "vitest";

import App from "./App.vue";
import { fakeDaemon } from "./kdx/testing";

let page: VueWrapper | undefined;

afterEach(() => {
  page?.unmount();
  vi.unstubAllGlobals();
  document.documentElement.removeAttribute("style");
});

async function open(address: string, role = "admin") {
  const daemon = fakeDaemon(role);
  window.history.replaceState(null, "", address); // no hashchange: the page opens at this address
  const wrapper = mount(App, { attachTo: document.body });
  page = wrapper;
  const settle = async () => {
    for (let i = 0; i < 8; i += 1) await flushPromises();
  };
  await settle();
  const row = (name: string) => wrapper.get(`tbody tr[aria-label="${name}"]`);
  const press = async (within: Pick<VueWrapper, "findAll">, words: string) => {
    const button = within.findAll("button").find((node) => node.text() === words);
    if (!button) throw new Error(`no button ${words}`);
    await button.trigger("click");
    await settle();
  };
  return { daemon, wrapper, row, press, settle };
}

test("bubbles say what waits, on the area and on its screen, also in words", async () => {
  const { wrapper } = await open("#/shop/facts");
  const area = wrapper.get('[data-area="shop"]');
  expect(area.get(".bubble").classes()).toContain("state-error");
  expect(area.get(".bubble").text()).toBe("3");
  expect(area.attributes("aria-label")).toBe("Shop: Errors: 2, Waiting for you: 1");
  expect(wrapper.findAll('.side [data-panel="orders"] .bubble').map((node) => node.text())).toEqual(["2", "1"]);
  expect(wrapper.findAll('.side [data-panel="facts"] .bubble')).toEqual([]);
});

test("a table with states: drawn as declared, coloured and sorted only when asked", async () => {
  const { daemon, wrapper, row, settle } = await open("#/shop/orders");
  const names = () => wrapper.findAll("tbody tr").map((node) => node.attributes("aria-label"));
  expect(names()).toEqual(["Ann", "Bob", "Cid"]);
  expect(wrapper.get("tbody").classes()).not.toContain("tinted");
  expect(wrapper.get("tbody .chip").classes()).toContain("state-waiting"); // the chip reads the panel's own words
  await wrapper.get('.view-menu input[type="checkbox"]').setValue(true);
  await settle();
  expect(wrapper.get("tbody").classes()).toContain("tinted");
  expect(row("Ann").classes()).toContain("state-waiting");
  expect(row("Ann").text()).toContain("State: Waiting.");
  await wrapper.findAll('.view-menu input[type="radio"]')[1].trigger("change");
  await settle();
  expect(names()).toEqual(["Cid", "Ann", "Bob"]);
  expect(daemon.prefs.layout).toMatchObject({ views: { "shop/orders": { highlight: true, sort: "waiting_first" } } });
});

test("row buttons: only where they belong, a danger asks twice, a secret goes in the body only", async () => {
  const { daemon, wrapper, row, press, settle } = await open("#/shop/orders");
  expect(row("Ann").text()).not.toContain("Drop");
  await press(row("Ann"), "Ship");
  expect(wrapper.text()).toContain("it went well");
  expect(daemon.ran).toEqual([{ command: "shop ship", args: { argv: ["--order", "o1"] } }]);

  await press(row("Cid"), "Drop");
  expect(daemon.ran).toHaveLength(1);
  await press(row("Cid"), "Click again to run");
  expect(daemon.ran).toHaveLength(2);

  await press(row("Bob"), "Set a PIN");
  const field = wrapper.get("#ask-secret");
  expect(field.attributes("type")).toBe("password");
  expect(wrapper.get(".ask-secret label").text()).toBe("Set a PIN: Bob");
  await field.setValue("4711");
  await wrapper.get("form.ask-secret").trigger("submit");
  await settle();
  expect(daemon.ran[2]).toEqual({ command: "shop pin", args: { argv: ["--order", "o2"], pin: "4711" } });
  expect(wrapper.find("form.ask-secret").exists()).toBe(false);
});

test("a form from a row: filled and folded, nothing of it is remembered", async () => {
  const { daemon, wrapper, row, press, settle } = await open("#/shop/orders");
  await press(row("Ann"), "Add a note");
  const form = () => wrapper.get("form.row-form");
  expect(form().get("h3").text()).toBe("Add a note: Ann");
  expect(form().get("details.technical").attributes("open")).toBeUndefined();
  expect((form().get("details.technical input").element as HTMLInputElement).value).toBe("o1");
  await form().trigger("submit");
  await settle();
  expect(form().get('[role="alert"]').text()).toBe("Your note is required.");
  await form().get("textarea").setValue("Ring twice");
  await form().trigger("submit");
  await settle();
  expect(daemon.ran).toEqual([{ command: "shop note", args: { argv: ["--order", "o1", "--text", "Ring twice"] } }]);
  // the rows load again under the form; what the command said stays
  expect(vi.mocked(fetch).mock.calls.filter(([url]) => url === "/api/v1/shop/orders")).toHaveLength(2);
  expect(form().text()).toContain("it went well");
  expect(daemon.prefs.values).toEqual({});
  await press(form(), "Close");
  expect(wrapper.find("form.row-form").exists()).toBe(false);
});

test("the whole record of a row: ids and hashes sit in a closed fold", async () => {
  const { daemon, wrapper, row, press } = await open("#/shop/orders");
  await press(row("Ann"), "Details");
  const fold = () => wrapper.get(".row-open details.technical");
  expect(wrapper.get(".row-open").text()).toContain("By the door");
  expect(fold().attributes("open")).toBeUndefined();
  expect(fold().get("summary").text()).toBe("Technical details (2)");
  await press(fold(), "Show to everyone");
  expect(fold().get("summary").text()).toBe("Technical details (1)");
  expect(daemon.edits).toEqual([{ set: { "core.ui.show_fields": ["shop/orders:etag"] } }]);
});

test("a key/value screen folds too; only an admin may show a field to everyone", async () => {
  const { wrapper } = await open("#/shop/facts", "viewer");
  const fold = wrapper.get("details.technical");
  expect(fold.text()).toContain("batch_id");
  expect(fold.text()).not.toContain("shelf_id");
  expect(wrapper.text()).not.toContain("Show to everyone");
});

test("Settings: a colour the daemon refuses is not kept, and its reason shows", async () => {
  const { daemon, wrapper, press, settle } = await open("#/settings/appearance");
  const input = wrapper.get("#look-state-error");
  const pick = async (value: string) => {
    (input.element as HTMLInputElement).value = value;
    await input.trigger("change");
    await settle();
  };
  await pick("#8a1c1c");
  expect(daemon.prefs.settings.states).toEqual({ colors: { error: "#8a1c1c" } });
  expect(document.documentElement.style.getPropertyValue("--state-error")).toBe("#8a1c1c");
  daemon.refuse = "too faint";
  await pick("#ffee00");
  expect(wrapper.text()).toContain("too faint");
  expect((input.element as HTMLInputElement).value).toBe("#8a1c1c");
  daemon.refuse = "";
  await wrapper.get("#look-bubble-error").setValue(false);
  await settle();
  expect(daemon.prefs.settings.states).toMatchObject({ bubbles: ["waiting", "warning", "running"] });
  await wrapper.get("#look-bubble-style").setValue("dot");
  await settle();
  expect(wrapper.get('[data-area="shop"] .bubble').classes()).toEqual(["bubble", "state-waiting", "dot"]);
  await press(wrapper, "Reset to defaults");
  expect(daemon.prefs.settings.states).toBeUndefined();
});
